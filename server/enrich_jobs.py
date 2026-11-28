#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gerenciador de jobs de enriquecimento de contatos.

Dispara ``python -m maps_v2.enrich --out <dataset>`` como subprocesso e
acompanha o ciclo de vida: progresso lido do log (``[feitos/total]``),
cancelamento da árvore de processos com psutil e persistência em
``out/_enrich_jobs/`` — diretório separado dos jobs de coleta (``out/_jobs``).

Um job ativo por dataset: iniciar outro enquanto o primeiro roda levanta
:class:`JobAtivoError` (o endpoint devolve 409). Jobs que ficaram
``executando`` sem processo vivo viram ``falhou`` com ``erro``
``"processo_perdido"`` na recuperação/leitura.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

try:
    import psutil
except Exception:  # pragma: no cover
    psutil = None

BASE_DIR = Path(__file__).resolve().parent.parent
ARQUIVO_RESUMO = "_enriquecimento_resumo.json"

EXECUTANDO = "executando"
CONCLUIDO = "concluido"
FALHOU = "falhou"
CANCELADO = "cancelado"

ESTADOS_TERMINAIS = {CONCLUIDO, FALHOU, CANCELADO}

ESCOPO_TODOS = "todos"
ESCOPO_SEM_EMAIL = "sem_email"
ESCOPO_DESATUALIZADOS = "desatualizados"

ESCOPOS = {ESCOPO_TODOS, ESCOPO_SEM_EMAIL, ESCOPO_DESATUALIZADOS}

MAX_LOGS = 5

# Linha de progresso do CLI: "[feitos/total] msg" (tolera espaços internos).
_PROGRESSO_RE = re.compile(r"\[\s*(\d+)\s*/\s*(\d+)\s*\]")


class JobAtivoError(Exception):
    """Já existe um job de enriquecimento executando para o dataset."""

    def __init__(self, job: "EnrichJob"):
        self.job = job
        super().__init__(
            f"já existe enriquecimento em execução para o dataset {job.dataset_id}"
        )


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _argv_padrao(
    *,
    dataset_dir: Path,
    escopo: str,
    workers: int,
    max_sites: int,
    refazer: bool,
    ttl_dias: int = 90,
    max_paginas: int = 5,
    place_ids_arquivo: Optional[Path] = None,
) -> list[str]:
    """Comando do CLI de enriquecimento (sem shell=True).

    ``desatualizados`` não adiciona flag: o CLI já reaproveita o cache dentro
    do TTL e só busca o que venceu. ``refazer`` ignora o cache por completo.
    """
    argv = [
        sys.executable,
        "-m",
        "maps_v2.enrich",
        "--out",
        str(dataset_dir),
        "--workers",
        str(workers),
    ]
    if escopo == ESCOPO_SEM_EMAIL:
        argv.append("--somente-sem-email")
    if refazer:
        argv.append("--refazer")
    if max_sites and int(max_sites) > 0:
        argv.extend(["--max-sites", str(max_sites)])
    if int(ttl_dias) != 90:
        argv.extend(["--ttl-dias", str(int(ttl_dias))])
    if int(max_paginas) != 5:
        argv.extend(["--max-paginas", str(int(max_paginas))])
    if place_ids_arquivo is not None:
        argv.extend(["--place-ids-arquivo", str(place_ids_arquivo)])
    return argv


def _progresso_do_log(log_file: Optional[str]) -> Optional[dict]:
    """Última linha ``[feitos/total]`` do log, se houver."""
    if not log_file:
        return None
    try:
        texto = Path(log_file).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    achados = _PROGRESSO_RE.findall(texto)
    if not achados:
        return None
    feitos, total = achados[-1]
    return {"feitos": int(feitos), "total": int(total)}


def _ler_resumo(dataset_dir: Path) -> Optional[dict]:
    """Lê ``_enriquecimento_resumo.json``; ausente/inválido -> None."""
    try:
        data = json.loads(
            (Path(dataset_dir) / ARQUIVO_RESUMO).read_text(encoding="utf-8")
        )
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _podar_logs(
    diretorio: Path, manter: int = MAX_LOGS, proteger: Optional[str] = None
) -> None:
    """Remove logs antigos mantendo os ``manter`` mais recentes.

    Mesmo critério de ``server/jobs.py``: nunca apaga o log protegido (job
    atual) nem arquivos que não sejam ``*.log``.
    """
    if not diretorio.is_dir():
        return
    candidatos = []
    for caminho in diretorio.glob("*.log"):
        if not caminho.is_file() or (proteger and caminho.name == proteger):
            continue
        try:
            candidatos.append((caminho.stat().st_mtime, caminho.name, caminho))
        except OSError:
            continue
    if len(candidatos) <= manter:
        return
    candidatos.sort(reverse=True)
    for _, _, caminho in candidatos[manter:]:
        try:
            caminho.unlink()
        except OSError:
            pass


@dataclass
class EnrichJob:
    """Estado persistido de um enriquecimento."""

    id: str
    dataset_id: str
    dataset_dir: str
    escopo: str
    status: str = EXECUTANDO
    pid: Optional[int] = None
    iniciado_em: Optional[str] = None
    terminado_em: Optional[str] = None
    exit_code: Optional[int] = None
    erro: Optional[str] = None
    log_file: Optional[str] = None
    progresso: dict = field(default_factory=lambda: {"feitos": 0, "total": 0})
    resumo: Optional[dict] = None
    workers: int = 8
    max_sites: int = 0
    refazer: bool = False
    ttl_dias: int = 90
    max_paginas: int = 5
    somente_filtrados: int = 0  # quantos lugares foram escolhidos (0 = todos)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "dataset_id": self.dataset_id,
            "dataset_dir": self.dataset_dir,
            "escopo": self.escopo,
            "status": self.status,
            "pid": self.pid,
            "iniciado_em": self.iniciado_em,
            "terminado_em": self.terminado_em,
            "exit_code": self.exit_code,
            "erro": self.erro,
            "log_file": self.log_file,
            "progresso": self.progresso,
            "resumo": self.resumo,
            "workers": self.workers,
            "max_sites": self.max_sites,
            "refazer": self.refazer,
            "ttl_dias": self.ttl_dias,
            "max_paginas": self.max_paginas,
            "somente_filtrados": self.somente_filtrados,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "EnrichJob":
        job = cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
        progresso = job.progresso if isinstance(job.progresso, dict) else {}
        job.progresso = {
            "feitos": int(progresso.get("feitos") or 0),
            "total": int(progresso.get("total") or 0),
        }
        return job

    def to_api(self) -> dict:
        """Visão camelCase do wire (mesma convenção dos jobs de coleta)."""
        return {
            "id": self.id,
            "datasetId": self.dataset_id,
            "datasetDir": self.dataset_dir,
            "escopo": self.escopo,
            "status": self.status,
            "pid": self.pid,
            "iniciadoEm": self.iniciado_em,
            "terminadoEm": self.terminado_em,
            "exitCode": self.exit_code,
            "erro": self.erro,
            "logFile": self.log_file,
            "progresso": {
                "feitos": int(self.progresso.get("feitos") or 0),
                "total": int(self.progresso.get("total") or 0),
            },
            "resumo": self.resumo,
            "workers": self.workers,
            "maxSites": self.max_sites,
            "refazer": self.refazer,
            "ttl_dias": self.ttl_dias,
            "max_paginas": self.max_paginas,
            "somente_filtrados": self.somente_filtrados,
        }


class EnrichJobManager:
    """Gerencia o ciclo de vida dos jobs de enriquecimento.

    - Persiste em ``out/_enrich_jobs/jobs.json`` e logs em ``<id>.log``.
    - No máximo um job executando por dataset.
    - Cancelamento encerra a árvore do subprocesso (terminate -> kill).
    - ``argv_builder`` é injetável nos testes para nunca rodar o CLI real.
    """

    def __init__(
        self,
        out_dir: Optional[Path] = None,
        jobs_dir: Optional[Path] = None,
        argv_builder: Optional[Callable[..., list[str]]] = None,
    ):
        self.out_dir = Path(
            out_dir if out_dir is not None else os.environ.get("MAPS_OUT_DIR", BASE_DIR / "out")
        )
        self.jobs_dir = (
            Path(jobs_dir) if jobs_dir is not None else self.out_dir / "_enrich_jobs"
        )
        self.jobs_file = self.jobs_dir / "jobs.json"
        self._argv_builder = argv_builder or _argv_padrao
        self._lock = threading.Lock()
        self._jobs: dict[str, EnrichJob] = {}
        self._procs: dict[str, subprocess.Popen] = {}
        self._threads: list[threading.Thread] = []
        self._recuperar()

    # ------------------------------------------------------------------ #
    # Persistência
    # ------------------------------------------------------------------ #
    def _salvar(self) -> None:
        """Grava jobs.json de forma atômica (chamar com ``self._lock``)."""
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        payload = [job.to_dict() for job in self._jobs.values()]
        tmp = self.jobs_file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.jobs_file)

    def _carregar(self) -> list[EnrichJob]:
        if not self.jobs_file.exists():
            return []
        try:
            data = json.loads(self.jobs_file.read_text(encoding="utf-8"))
        except Exception:
            return []
        if not isinstance(data, list):
            return []
        jobs: list[EnrichJob] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            try:
                jobs.append(EnrichJob.from_dict(item))
            except Exception:
                continue  # item inválido não pode derrubar a listagem inteira
        return jobs

    # ------------------------------------------------------------------ #
    # Recuperação após restart
    # ------------------------------------------------------------------ #
    def _recuperar(self) -> None:
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        for job in self._carregar():
            self._jobs[job.id] = job
        with self._lock:
            self._recuperar_perdidos()
            self._salvar()
        # processo que sobreviveu ao restart: reata o acompanhamento
        for job in list(self._jobs.values()):
            if job.status == EXECUTANDO and self._vivo(job.pid):
                self._acompanhar_recuperado(job.id, int(job.pid))

    def _recuperar_perdidos(self) -> bool:
        """Marca ``falhou``/``processo_perdido`` jobs sem processo vivo."""
        mudou = False
        for job in self._jobs.values():
            if job.status != EXECUTANDO or job.id in self._procs:
                continue
            if self._vivo(job.pid):
                continue
            job.status = FALHOU
            job.erro = "processo_perdido"
            job.terminado_em = job.terminado_em or _utc_iso()
            mudou = True
        return mudou

    def _vivo(self, pid: Optional[int]) -> bool:
        if psutil is None or not pid:
            return False
        try:
            proc = psutil.Process(int(pid))
            return proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE
        except Exception:
            return False

    # ------------------------------------------------------------------ #
    # Validação
    # ------------------------------------------------------------------ #
    def _validar_dataset(self, dataset_dir: Path) -> Path:
        caminho = Path(dataset_dir).resolve()
        try:
            relativo = caminho.relative_to(self.out_dir.resolve())
        except ValueError:
            raise ValueError(f"dataset fora de out/: {caminho}")
        if not relativo.parts:
            raise ValueError(f"dataset inválido (raiz de out/): {caminho}")
        if not caminho.is_dir():
            raise ValueError(f"dataset inexistente: {caminho}")
        return caminho

    # ------------------------------------------------------------------ #
    # Execução
    # ------------------------------------------------------------------ #
    def iniciar(
        self,
        dataset_id: str,
        dataset_dir: Path,
        escopo: str = ESCOPO_TODOS,
        workers: int = 8,
        max_sites: int = 0,
        refazer: bool = False,
        ttl_dias: int = 90,
        max_paginas: int = 5,
        place_ids: Optional[list[str]] = None,
    ) -> EnrichJob:
        """Dispara o CLI para o dataset; devolve o job já em execução."""
        if escopo not in ESCOPOS:
            raise ValueError(f"escopo inválido: {escopo} (use {sorted(ESCOPOS)})")
        if not isinstance(workers, int) or isinstance(workers, bool) or workers < 1:
            raise ValueError("workers deve ser um inteiro >= 1")
        if not isinstance(max_sites, int) or isinstance(max_sites, bool) or max_sites < 0:
            raise ValueError("max_sites deve ser um inteiro >= 0")
        if not isinstance(ttl_dias, int) or isinstance(ttl_dias, bool) or not 1 <= ttl_dias <= 3650:
            raise ValueError("ttl_dias deve ser um inteiro entre 1 e 3650")
        if not isinstance(max_paginas, int) or isinstance(max_paginas, bool) or not 1 <= max_paginas <= 20:
            raise ValueError("max_paginas deve ser um inteiro entre 1 e 20")
        if place_ids is not None and not place_ids:
            raise ValueError("nenhum lugar escolhido para buscar e-mails")
        dataset_dir = self._validar_dataset(Path(dataset_dir))

        ids_arquivo: Optional[Path] = None
        if place_ids is not None:
            self.jobs_dir.mkdir(parents=True, exist_ok=True)
            ids_arquivo = self.jobs_dir / f"ids-{uuid.uuid4().hex[:12]}.txt"
            ids_arquivo.write_text("\n".join(sorted(set(place_ids))) + "\n", encoding="utf-8")

        argv = self._argv_builder(
            dataset_dir=dataset_dir,
            escopo=escopo,
            workers=workers,
            max_sites=max_sites,
            refazer=bool(refazer),
            ttl_dias=ttl_dias,
            max_paginas=max_paginas,
            place_ids_arquivo=ids_arquivo,
        )

        with self._lock:
            ativo = self._ativo_do_dataset(dataset_id)
            if ativo is not None:
                raise JobAtivoError(ativo)

            job = EnrichJob(
                id=uuid.uuid4().hex[:12],
                dataset_id=dataset_id,
                dataset_dir=str(dataset_dir),
                escopo=escopo,
                workers=workers,
                max_sites=max_sites,
                refazer=bool(refazer),
                ttl_dias=ttl_dias,
                max_paginas=max_paginas,
                somente_filtrados=len(set(place_ids)) if place_ids is not None else 0,
            )
            self._jobs[job.id] = job
            self.jobs_dir.mkdir(parents=True, exist_ok=True)
            _podar_logs(self.jobs_dir, proteger=f"{job.id}.log")

            log_path = self.jobs_dir / f"{job.id}.log"
            job.log_file = str(log_path)
            job.iniciado_em = _utc_iso()
            try:
                log_fh = open(log_path, "w", encoding="utf-8", buffering=1)
            except OSError as exc:
                job.status = FALHOU
                job.erro = f"falha ao abrir log: {exc}"
                job.terminado_em = _utc_iso()
                self._salvar()
                return job
            try:
                kwargs = {}
                if os.name == "nt":
                    kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
                proc = subprocess.Popen(
                    argv,
                    stdout=log_fh,
                    stderr=subprocess.STDOUT,
                    cwd=str(BASE_DIR),
                    **kwargs,
                )
            except Exception as exc:
                job.status = FALHOU
                job.erro = f"falha ao iniciar processo: {exc}"
                job.terminado_em = _utc_iso()
                self._salvar()
                return job
            finally:
                log_fh.close()  # o processo escreve no fd; lemos o arquivo depois

            job.pid = proc.pid
            job.status = EXECUTANDO
            self._procs[job.id] = proc
            try:
                self._salvar()
            except Exception:
                # Processo já iniciado: o monitor precisa rodar mesmo se a
                # persistência falhar, senão o job fica preso em "executando".
                pass

        self._iniciar_thread(lambda: self._acompanhar(job.id, proc))
        return job

    def _ativo_do_dataset(self, dataset_id: str) -> Optional[EnrichJob]:
        """Job executando para o dataset (chamar com ``self._lock``)."""
        for job in self._jobs.values():
            if job.dataset_id != dataset_id or job.status != EXECUTANDO:
                continue
            if job.id in self._procs or self._vivo(job.pid):
                return job
            job.status = FALHOU
            job.erro = "processo_perdido"
            job.terminado_em = job.terminado_em or _utc_iso()
        return None

    def _iniciar_thread(self, alvo: Callable[[], None]) -> None:
        with self._lock:
            self._threads = [t for t in self._threads if t.is_alive()]
            thread = threading.Thread(target=alvo, daemon=True)
            self._threads.append(thread)
            thread.start()

    def _acompanhar(self, job_id: str, proc: subprocess.Popen) -> None:
        try:
            exit_code = proc.wait()
        except Exception:
            exit_code = -1
        self._finalizar(job_id, exit_code)

    def _acompanhar_recuperado(self, job_id: str, pid: int) -> None:
        def _esperar() -> None:
            exit_code = -1
            try:
                exit_code = psutil.Process(pid).wait()
            except Exception:
                pass
            self._finalizar(job_id, exit_code)

        self._iniciar_thread(_esperar)

    def _finalizar(self, job_id: str, exit_code: int) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            self._procs.pop(job_id, None)
            if job is None:
                return
            job.exit_code = exit_code
            job.terminado_em = job.terminado_em or _utc_iso()
            if job.status == CANCELADO:
                self._salvar()
                return
            if exit_code == 0:
                job.status = CONCLUIDO
                job.resumo = _ler_resumo(Path(job.dataset_dir))
                self._atualizar_progresso(job)
            else:
                job.status = FALHOU
                job.erro = f"processo terminou com código {exit_code}"
                self._atualizar_progresso(job)
            self._salvar()

    def _atualizar_progresso(self, job: EnrichJob) -> None:
        """Log manda; sem linha de progresso, deriva do resumo final."""
        progresso = _progresso_do_log(job.log_file)
        if progresso:
            job.progresso = progresso
            return
        if job.resumo:
            total = int(job.resumo.get("lugares_com_site") or 0)
            if total > 0:
                job.progresso = {"feitos": total, "total": total}

    # ------------------------------------------------------------------ #
    # API pública
    # ------------------------------------------------------------------ #
    def status(self, job_id: str) -> Optional[EnrichJob]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if job.status == EXECUTANDO:
                if job.id in self._procs or self._vivo(job.pid):
                    self._atualizar_progresso(job)
                else:
                    job.status = FALHOU
                    job.erro = "processo_perdido"
                    job.terminado_em = job.terminado_em or _utc_iso()
                    self._salvar()
            else:
                if job.status == CONCLUIDO and job.resumo is None:
                    job.resumo = _ler_resumo(Path(job.dataset_dir))
                if int(job.progresso.get("total") or 0) == 0:
                    self._atualizar_progresso(job)
            return job

    def listar(self, limit: int = 20) -> list[EnrichJob]:
        with self._lock:
            if self._recuperar_perdidos():
                self._salvar()
            for job in self._jobs.values():
                if job.status == EXECUTANDO:
                    self._atualizar_progresso(job)
            jobs = sorted(
                self._jobs.values(),
                key=lambda j: (j.iniciado_em or "", j.id),
                reverse=True,
            )
            return jobs[: max(0, int(limit))]

    def logs(self, job_id: str, offset: int = 0, limit: int = 5000) -> Optional[str]:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None or not job.log_file:
            return None
        try:
            linhas = Path(job.log_file).read_text(
                encoding="utf-8", errors="replace"
            ).splitlines()
            return "\n".join(linhas[offset : offset + limit])
        except FileNotFoundError:
            return ""
        except Exception:
            return None

    def cancelar(self, job_id: str) -> bool:
        """Marca cancelado e encerra a árvore do processo (False se terminal)."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.status in ESTADOS_TERMINAIS:
                return False
            job.status = CANCELADO
            job.terminado_em = _utc_iso()
            pid = job.pid
            self._salvar()
        self._matar_arvore(pid)
        return True

    def _matar_arvore(self, pid: Optional[int]) -> None:
        if psutil is None or not pid:
            return
        try:
            raiz = psutil.Process(int(pid))
        except Exception:
            return
        try:
            filhos = raiz.children(recursive=True)
        except Exception:
            filhos = []
        processos = filhos + [raiz]
        for proc in processos:
            try:
                proc.terminate()
            except Exception:
                pass
        try:
            _, vivos = psutil.wait_procs(processos, timeout=5)
        except Exception:
            vivos = []
        for proc in vivos:
            try:
                proc.kill()
            except Exception:
                pass

    def parar(self) -> None:
        """Cancela os jobs em execução e aguarda os monitores (shutdown)."""
        with self._lock:
            ativos = [j.id for j in self._jobs.values() if j.status == EXECUTANDO]
        for job_id in ativos:
            self.cancelar(job_id)
        with self._lock:
            threads = list(self._threads)
        for thread in threads:
            if thread.is_alive():
                thread.join(timeout=5)
