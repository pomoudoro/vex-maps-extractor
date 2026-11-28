#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gerenciador de jobs de coleta — wrapper sobre o CLI original do scraper.

Nada aqui reescreve o scraper: apenas dispara o comando Python original
(main.py — motor v1, cidade única — ou run_parallel.py — motor v2, varredura
por UF) com argumentos validados, captura stdout/stderr e registra o estado
da execução. Um job por vez; cancelamento encerra o processo do subprocess.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import unicodedata
import uuid
try:
    import psutil
except Exception:  # pragma: no cover
    psutil = None
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
JOBS_DIR = BASE_DIR / "out" / "_jobs"
JOBS_FILE = JOBS_DIR / "jobs.json"

AGUARDANDO = "aguardando"
PREPARANDO = "preparando"
EXECUTANDO = "executando"
FINALIZANDO = "finalizando"
CONCLUIDA = "concluida"
FALHOU = "falhou"
CANCELADA = "cancelada"
INTERROMPIDA = "interrompida"
DESCONHECIDO = "desconhecido"

ESTADOS_TERMINAIS = {CONCLUIDA, FALHOU, CANCELADA, INTERROMPIDA, DESCONHECIDO}

ENGINE_V1 = "v1"
ENGINE_V2 = "v2"
ENGINES_VALIDOS = {ENGINE_V1, ENGINE_V2}

FASE_VARREDURA = "varredura"
FASE_TILING = "tiling"

SCRIPT_V1 = BASE_DIR / "main.py"
SCRIPT_V2 = BASE_DIR / "run_parallel.py"

MAX_CONCORRENTE = 1
PYTHON = sys.executable


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _registrar_falha_log(log_path: Path, origem: str, exc: Exception) -> None:
    """Anexa uma falha best effort ao log do job; nunca propaga."""
    try:
        with Path(log_path).open("a", encoding="utf-8") as fh:
            fh.write(f"[{origem}] {exc}\n")
    except OSError:
        pass


def _catalogo_estados() -> list[dict]:
    """Estados completos (sigla, nome, regiao) na ordem de estados.json."""
    try:
        dados = json.loads((BASE_DIR / "estados.json").read_text(encoding="utf-8"))
    except Exception:
        return []
    return [d for d in dados if str(d.get("sigla") or "").strip()]


def _catalogo_ufs() -> list[str]:
    """Siglas válidas na ordem de estados.json (mesmo catálogo do scraper)."""
    ufs: list[str] = []
    for item in _catalogo_estados():
        sigla = str(item.get("sigla") or "").strip().upper()
        if sigla and sigla not in ufs:
            ufs.append(sigla)
    return ufs


def _ufs_validas() -> set[str]:
    """Conjunto dos estados válidos (mesmo catálogo do scraper)."""
    return set(_catalogo_ufs())


# Regiões do IBGE aceitas como atalho: chave normalizada (sem acento/hífen/espaço).
REGIOES = {
    "n": "N", "norte": "N",
    "ne": "NE", "nordeste": "NE",
    "sudeste": "SE",
    "s": "S", "sul": "S",
    "co": "CO", "centrooeste": "CO",
}


def _sem_acento(texto: str) -> str:
    """Minúsculas e sem acento, para comparar nomes digitados."""
    decomposto = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in decomposto if not unicodedata.combining(c)).casefold().strip()


def _ufs_da_regiao(estados: list[dict], chave: str) -> list[str]:
    """Siglas das UFs da região (``sul``/``S``) na ordem de estados.json."""
    sigla_regiao = REGIOES.get(chave)
    if not sigla_regiao:
        return []
    alvo = _sem_acento(sigla_regiao)
    return [
        str(estado["sigla"]).strip().upper()
        for estado in estados
        if _sem_acento((estado.get("regiao") or {}).get("sigla")) == alvo
    ]


def _normalizar_ufs(raw: str) -> list[str]:
    """Normaliza ``SP``, ``SP,RJ``, ``sul`` ou ``all`` em siglas validadas."""
    estados = _catalogo_estados()
    catalogo = _catalogo_ufs()
    validas = set(catalogo)
    ufs: list[str] = []
    for token in str(raw or "").split(","):
        token = token.strip()
        if not token:
            continue
        chave = _sem_acento(token)
        if chave == "all":
            candidatos = catalogo
        else:
            candidatos = []
            # Sigla/nome de UF tem precedencia; "SE" continua sendo Sergipe.
            sigla = _sem_acento(token).upper()
            if len(sigla) == 2 and sigla.isalpha() and sigla in validas:
                candidatos = [sigla]
            else:
                candidatos = [
                    str(estado["sigla"]).strip().upper()
                    for estado in estados
                    if _sem_acento(estado.get("nome")) == chave
                ]
            if not candidatos:
                candidatos = _ufs_da_regiao(
                    estados, chave.replace("-", "").replace(" ", "")
                )
            if not candidatos:
                raise ValueError(f"UF inválida: {sigla}")
        for uf in candidatos:
            if uf not in ufs:
                ufs.append(uf)
    if not ufs:
        raise ValueError("UF é obrigatória")
    return ufs


MAX_TERMOS_BUSCA = 8
MAX_TERMO_CHARS = 100


def _normalizar_termos(raw: str) -> list[str]:
    """Normaliza ``pizzaria`` ou ``pizzaria, hamburgueria`` em termos validados.

    Remove espaços, descarta vazios e deduplica sem diferenciar maiúsculas,
    preservando a primeira grafia. Máximo de 8 termos, cada um com até 100 chars.
    """
    termos: list[str] = []
    vistos: set[str] = set()
    for token in str(raw or "").split(","):
        token = token.strip()
        if not token:
            continue
        chave = token.casefold()
        if chave in vistos:
            continue
        vistos.add(chave)
        termos.append(token)
    if not termos:
        raise ValueError("termo de busca é obrigatório")
    if len(termos) > MAX_TERMOS_BUSCA:
        raise ValueError(f"no máximo {MAX_TERMOS_BUSCA} termos de busca")
    for termo in termos:
        if len(termo) > MAX_TERMO_CHARS:
            raise ValueError(
                f"termo de busca muito longo (máximo {MAX_TERMO_CHARS} caracteres)"
            )
    return termos


def _rotulo_ufs(ufs: list[str]) -> str:
    """Rótulo persistido em ``Job.uf``: ``SP``, ``SP+RJ`` ou ``BR`` (27 UFs)."""
    if len(ufs) == 1:
        return ufs[0]
    if len(ufs) == 27:
        return "BR"
    return "+".join(ufs)


MENSAGENS_SAIDA = {
    42: ("o Google bloqueou ou pediu verificação (código 42). O progresso foi salvo: "
         "espere algumas horas e use Continuar, de preferência com Rate menor."),
    43: ("parou depois de várias cidades seguidas com erro (código 43): Chrome fechado, "
         "sem internet ou página do Maps mudou. O progresso foi salvo: use Continuar."),
}


def _mensagem_saida(exit_code: int) -> str:
    return MENSAGENS_SAIDA.get(exit_code, f"processo terminou com código {exit_code}")


_POPEN_REAL = subprocess.Popen


def _checar_execucao_real() -> None:
    """Com VEX_SEM_REDE=1 (pytest), recusa iniciar o scraper de verdade.

    Testes trocam ``subprocess.Popen`` por um falso; se o Popen ainda e o real
    (ex.: thread de monitor que sobreviveu ao teste depois do mock desfeito),
    o job falha em vez de abrir o Chrome e buscar no Google.
    """
    from maps_v2.util import exigir_rede

    if subprocess.Popen is _POPEN_REAL:
        exigir_rede("iniciar o scraper real")


def _ufs_do_job(job: "Job") -> list[str]:
    """UFs do job; jobs antigos só têm ``uf`` (uma sigla)."""
    return list(job.ufs) if job.ufs else _normalizar_ufs(job.uf)


# Ajustes finos da coleta (opcoes avancadas da interface) -> flags do CLI.
# chave: (flag, tipo, minimo, maximo). Tipos: int, float, bool.
AVANCADO_FLAGS: dict[str, tuple[str, type, float | None, float | None]] = {
    "tiling_min": ("--tiling-min", int, 1, 100_000),
    "tile_km": ("--tile-km", float, 0.5, 50),
    "tile_min_km": ("--tile-min-km", float, 0.2, 20),
    "tile_split": ("--tile-split", int, 20, 400),
    "tiling_max_req": ("--tiling-max-req", int, 10, 100_000),
    "tiling_reabrir": ("--tiling-reabrir", bool, None, None),
    "max_erros_seguidos": ("--max-erros-seguidos", int, 0, 1000),
    "manter_chrome": ("--manter-chrome", bool, None, None),
}
# So valem na fase de tiling (o runner as ignora sem --tiling).
AVANCADO_SO_TILING = {"tiling_min", "tile_km", "tile_min_km", "tile_split",
                      "tiling_max_req", "tiling_reabrir"}
# O caminho do navegador vira um executavel rodado pelo servidor: so nomes
# conhecidos de navegadores Chromium, e o arquivo precisa existir.
NAVEGADORES_PERMITIDOS = {"chrome.exe", "msedge.exe", "brave.exe", "chromium.exe",
                          "chrome", "msedge", "brave", "chromium", "google-chrome"}


def validar_avancado(avancado: Optional[dict]) -> dict:
    """Valida e normaliza as opcoes avancadas; levanta ValueError com mensagem clara."""
    if not avancado:
        return {}
    if not isinstance(avancado, dict):
        raise ValueError("opções avançadas inválidas")
    limpo: dict = {}
    for chave, valor in avancado.items():
        if valor is None or valor == "":
            continue
        if chave == "chrome":
            caminho = Path(str(valor)).expanduser()
            if caminho.name.lower() not in NAVEGADORES_PERMITIDOS:
                raise ValueError(
                    "navegador: use o caminho do chrome.exe, msedge.exe, brave.exe ou chromium.exe"
                )
            if not caminho.is_file():
                raise ValueError(f"navegador não encontrado: {caminho}")
            limpo["chrome"] = str(caminho)
            continue
        if chave not in AVANCADO_FLAGS:
            raise ValueError(f"opção avançada desconhecida: {chave}")
        _flag, tipo, minimo, maximo = AVANCADO_FLAGS[chave]
        if tipo is bool:
            if not isinstance(valor, bool):
                raise ValueError(f"{chave} deve ser verdadeiro ou falso")
            if valor:
                limpo[chave] = True
            continue
        if isinstance(valor, bool):
            raise ValueError(f"{chave} deve ser um número")
        try:
            numero = tipo(valor)
        except (TypeError, ValueError):
            raise ValueError(f"{chave} deve ser um número") from None
        if tipo is int and float(valor) != numero:
            raise ValueError(f"{chave} deve ser um número inteiro")
        if (minimo is not None and numero < minimo) or (maximo is not None and numero > maximo):
            raise ValueError(f"{chave} deve ficar entre {minimo:g} e {maximo:g}")
        limpo[chave] = numero
    if "tile_km" in limpo and "tile_min_km" in limpo and limpo["tile_min_km"] > limpo["tile_km"]:
        raise ValueError("o menor quadrado não pode ser maior que o quadrado inicial")
    return limpo


def _flags_avancadas(avancado: dict, fase: str) -> list[str]:
    cmd: list[str] = []
    for chave, valor in sorted((avancado or {}).items()):
        if chave == "chrome":
            cmd += ["--chrome", str(valor)]
            continue
        if chave in AVANCADO_SO_TILING and fase != FASE_TILING:
            continue
        flag, tipo, _mn, _mx = AVANCADO_FLAGS[chave]
        if tipo is bool:
            if valor:
                cmd.append(flag)
        else:
            cmd += [flag, f"{valor:g}" if isinstance(valor, float) else str(valor)]
    return cmd


# Chaves de ``params`` que espelham campos de primeira classe do ``Job``.
_PARAMS_DERIVADOS = ("refazer", "completar_tiling", "completarTiling")


def _params_do_job(params: Optional[dict]) -> dict:
    """Copia ``params`` descartando chaves que contradizem campos do ``Job``.

    ``refazer``/``completar_tiling`` são campos do próprio job; manter cópias
    em ``params`` permitiria um payload com valores contraditórios (ex.:
    ``params.refazer=True`` com ``job.refazer=False``).
    """
    limpos = dict(params or {})
    for chave in _PARAMS_DERIVADOS:
        limpos.pop(chave, None)
    return limpos


@dataclass
class Job:
    id: str
    engine: str
    uf: str
    termo: str
    status: str = AGUARDANDO
    created_at: str = ""
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    exit_code: Optional[int] = None
    error: Optional[str] = None
    log_file: Optional[str] = None
    out_dir: Optional[str] = None
    place_count: Optional[int] = None
    params: dict = field(default_factory=dict)
    cidade: Optional[str] = None
    scrolls: Optional[int] = None
    detalhes: Optional[int] = None
    sem_detalhes: bool = False
    cidades: Optional[str] = None
    limite: Optional[int] = None
    workers: Optional[int] = None
    concurrency: Optional[int] = None
    rate: Optional[float] = None
    max_minutos: Optional[float] = None
    extras: Optional[str] = None
    refazer: bool = False
    completar_tiling: bool = False
    fase: str = FASE_VARREDURA
    origem_id: Optional[str] = None
    proximo_job_id: Optional[str] = None
    pid: Optional[int] = None
    process_created_at: Optional[str] = None
    executable: Optional[str] = None
    args: Optional[list] = None
    cwd: Optional[str] = None
    out_base: Optional[str] = None
    ufs: list[str] = field(default_factory=list)
    enriquecer: bool = False
    avancado: dict = field(default_factory=dict)
    baseline: Optional[str] = None      # pasta da coleta anterior (alerta)
    baseline_id: Optional[str] = None   # id dela, para a interface
    alerta_minimo: Optional[int] = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "engine": self.engine,
            "uf": self.uf,
            "termo": self.termo,
            "status": self.status,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "exit_code": self.exit_code,
            "error": self.error,
            "log_file": self.log_file,
            "out_dir": self.out_dir,
            "place_count": self.place_count,
            "params": self.params,
            "cidade": self.cidade,
            "scrolls": self.scrolls,
            "detalhes": self.detalhes,
            "sem_detalhes": self.sem_detalhes,
            "cidades": self.cidades,
            "limite": self.limite,
            "workers": self.workers,
            "concurrency": self.concurrency,
            "rate": self.rate,
            "max_minutos": self.max_minutos,
            "extras": self.extras,
            "refazer": self.refazer,
            "completar_tiling": self.completar_tiling,
            "fase": self.fase,
            "origem_id": self.origem_id,
            "proximo_job_id": self.proximo_job_id,
            "pid": self.pid,
            "process_created_at": self.process_created_at,
            "executable": self.executable,
            "args": self.args,
            "cwd": self.cwd,
            "out_base": self.out_base,
            "ufs": self.ufs,
            "enriquecer": self.enriquecer,
            "avancado": self.avancado,
            "baseline": self.baseline,
            "baseline_id": self.baseline_id,
            "alerta_minimo": self.alerta_minimo,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Job":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


class JobManager:
    """Gerencia o ciclo de vida dos jobs de coleta.

    - Persiste estado em out/_jobs/jobs.json e logs em out/_jobs/<id>.log.
    - No máximo um job executando por vez.
    - Cancelamento encadeia terminate() -> kill() no subprocess.
    - Ao iniciar, jobs não-terminais são marcados como falhou (servidor
      reiniciou durante a execução).
    """

    def __init__(self, jobs_dir: Path = JOBS_DIR, jobs_file: Path = JOBS_FILE,
                 out_root: Path | None = None,
                 on_concluido: Optional[Callable[[Job], None]] = None,
                 iniciar_monitor: bool = True):
        self.jobs_dir = jobs_dir
        self.jobs_file = jobs_file
        self.out_root = Path(out_root) if out_root else BASE_DIR / "out"
        self.on_concluido = on_concluido
        self._lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        self._current_proc: Optional[subprocess.Popen] = None
        self._current_job_id: Optional[str] = None
        self._monitor_thread: Optional[threading.Thread] = None
        self._stop_monitor = threading.Event()
        self._recover_on_start()
        if iniciar_monitor:
            self._start_monitor()

    # ------------------------------------------------------------------ #
    # Persistência
    # ------------------------------------------------------------------ #
    def _save(self) -> None:
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        payload = [j.to_dict() for j in self._jobs.values()]
        tmp = self.jobs_file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.jobs_file)

    def _load(self) -> list[Job]:
        if not self.jobs_file.exists():
            return []
        try:
            data = json.loads(self.jobs_file.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [Job.from_dict(item) for item in data]
        except Exception:
            pass
        return []

    def _podar_logs(self, manter: int = 5) -> None:
        """Remove logs antigos, mantendo os `manter` mais recentes.

        Nunca apaga o log do job em execução (`self._current_job_id`) nem
        arquivos que não sejam `*.log` (ex.: jobs.json).
        """
        if not self.jobs_dir.is_dir():
            return
        protegido = f"{self._current_job_id}.log" if self._current_job_id else None
        candidatos = []
        for p in self.jobs_dir.glob("*.log"):
            if not p.is_file() or p.name == protegido:
                continue
            try:
                candidatos.append((p.stat().st_mtime, p.name, p))
            except OSError:
                continue
        if len(candidatos) <= manter:
            return
        candidatos.sort(reverse=True)
        for _, _, p in candidatos[manter:]:
            try:
                p.unlink()
            except OSError:
                pass

    # ------------------------------------------------------------------ #
    # Recuperação ao iniciar o servidor
    # ------------------------------------------------------------------ #
    def _recover_on_start(self) -> None:
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        jobs = self._load()
        for job in jobs:
            if job.status not in ESTADOS_TERMINAIS:
                vivo, motivo = self._processo_valido(job)
                if vivo:
                    self._jobs[job.id] = job
                    self._current_job_id = job.id
                    # reattach monitor
                    t = threading.Thread(target=self._monitor_recovered, args=(job,), daemon=True)
                    t.start()
                    continue
                job.status = INTERROMPIDA if motivo != "desconhecido" else DESCONHECIDO
                job.error = motivo
                job.finished_at = _utc_iso()
            self._jobs[job.id] = job
        self._save()

    # ------------------------------------------------------------------ #
    # Validação de identidade de processo
    # ------------------------------------------------------------------ #
    def _processo_valido(self, job: Job):
        if psutil is None or not job.pid:
            return False, "identidade do processo impossível de confirmar"
        try:
            proc = psutil.Process(job.pid)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return False, "processo inexistente"
        # creation time
        try:
            created = proc.create_time()
        except Exception:
            return False, "identidade do processo impossível de confirmar"
        if job.process_created_at:
            # compare approximate (stored iso -> timestamp not exact); skip strict
            pass
        # executable
        try:
            exe = proc.exe()
        except Exception:
            exe = None
        if job.executable and exe and exe.lower() != str(job.executable).lower() and Path(exe).name != Path(job.executable).name:
            return False, "executável incompatível"
        # cmdline
        try:
            cmd = proc.cmdline()
        except Exception:
            cmd = None
        if job.args and cmd is not None:
            if [str(x) for x in cmd] != [str(x) for x in job.args]:
                return False, "linha de comando incompatível"
        # cwd
        try:
            cwd = proc.cwd()
        except Exception:
            cwd = None
        if job.cwd and cwd and str(cwd) != str(job.cwd):
            return False, "diretório de trabalho incompatível"
        # pid reuse heuristic: if create_time differs from stored? We don't store numeric; accept if alive
        return True, "ok"

    def _monitor_recovered(self, job: Job):
        # monitor until process exits
        try:
            proc = psutil.Process(job.pid)
            proc.wait()
        except Exception:
            pass
        with self._lock:
            if job.status in ESTADOS_TERMINAIS:
                return
            job.status = INTERROMPIDA
            job.error = "processo encerrado durante recuperação"
            job.finished_at = _utc_iso()
            self._current_job_id = None
            self._save()

    def _start_monitor(self) -> None:
        self._stop_monitor.clear()
        self._monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self._monitor_thread.start()

    def _monitor_loop(self) -> None:
        while not self._stop_monitor.is_set():
            self._stop_monitor.wait(1.0)
            with self._lock:
                if self._current_proc is not None:
                    continue
                if self._current_job_id is not None:
                    # Job atual terminou: já foi processado pelo monitor de processo.
                    self._current_job_id = None
                # Próximo job na fila
                next_job = None
                for job in self._jobs.values():
                    if job.status == AGUARDANDO:
                        next_job = job
                        break
                if next_job is None:
                    continue
                self._start_job_locked(next_job)

    def _start_job_locked(self, job: Job) -> None:
        if self._current_proc is not None:
            return
        job.status = PREPARANDO
        job.started_at = _utc_iso()
        if not job.out_base:
            job.out_base = str(self.out_root / "_runs" / job.id)
        Path(job.out_base).mkdir(parents=True, exist_ok=True)
        self._save()

        try:
            cmd = self._build_command(job)
        except ValueError as exc:
            job.status = FALHOU
            job.error = str(exc)
            job.finished_at = _utc_iso()
            self._save()
            return

        self._podar_logs()

        log_path = self.jobs_dir / f"{job.id}.log"
        job.log_file = str(log_path)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        log_fh = open(log_path, "w", encoding="utf-8", buffering=1)

        try:
            _checar_execucao_real()
            proc = subprocess.Popen(
                cmd,
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                cwd=str(BASE_DIR),
            )
        except Exception as exc:
            log_fh.close()
            job.status = FALHOU
            job.error = f"falha ao iniciar processo: {exc}"
            job.finished_at = _utc_iso()
            self._save()
            return

        job.status = EXECUTANDO
        self._current_proc = proc
        self._current_job_id = job.id
        job.pid = proc.pid
        job.process_created_at = _utc_iso()
        job.executable = PYTHON
        job.args = list(cmd)
        job.cwd = str(BASE_DIR)
        log_fh.close()  # o processo escreve no fd; reabrimos para leitura nos logs
        self._save()

        # Monitora o processo em thread separada para não travar o loop
        t = threading.Thread(target=self._wait_process, args=(proc, job, log_path), daemon=True)
        t.start()

    def _wait_process(self, proc: subprocess.Popen, job: Job, log_path: Path) -> None:
        try:
            exit_code = proc.wait()
        except Exception:
            exit_code = -1

        notificar = False
        try:
            if exit_code == 0:
                with self._lock:
                    cancelada = job.status == CANCELADA
                if not cancelada:
                    # Leitura de arquivo fora do lock. _current_proc continua
                    # setado para o monitor não iniciar outro job durante a
                    # detecção. É best effort: out/ pode ter sido removido ou
                    # ficado sem permissão, e isso não pode matar esta thread
                    # nem pular a limpeza de _current_proc/_current_job_id.
                    try:
                        self._detectar_saida(job)
                    except Exception as exc:
                        _registrar_falha_log(log_path, "detectar-saida", exc)

            with self._lock:
                job.finished_at = _utc_iso()
                job.exit_code = exit_code

                if job.status == CANCELADA:
                    # Já foi cancelado externamente; apenas finaliza.
                    self._current_job_id = None
                    self._save()
                    return

                if exit_code == 130:
                    job.status = CANCELADA
                    self._current_job_id = None
                    self._save()
                    return

                if exit_code != 0:
                    job.status = FALHOU
                    job.error = _mensagem_saida(exit_code)
                    self._current_job_id = None
                    self._save()
                    return

                job.status = FINALIZANDO
                self._save()

                # O tiling é um segundo job, no mesmo out_base, criado antes de
                # liberar _current_job_id para o monitor não iniciar outro no meio.
                if job.completar_tiling and job.fase == FASE_VARREDURA:
                    try:
                        encadeado = self._criar_encadeado_locked(job)
                    except Exception as exc:
                        job.status = FALHOU
                        job.error = f"falha ao criar job de tiling: {exc}"
                        self._current_job_id = None
                        self._save()
                        return
                    job.proximo_job_id = encadeado.id
                else:
                    notificar = job.enriquecer

                job.status = CONCLUIDA
                self._current_job_id = None
                self._save()

            if notificar:
                self._notificar_enriquecimento(job)
        finally:
            # Libera o monitor em todos os caminhos (retorno antecipado,
            # detecção/encadeado com falha ou exceção inesperada na
            # finalização). Sem isso o monitor fica preso para sempre.
            with self._lock:
                self._current_proc = None
                self._current_job_id = None

    def _criar_encadeado_locked(self, job: Job) -> Job:
        """Cria o job de tiling que continua a varredura no mesmo out_base.

        Chamado com ``self._lock`` adquirido. O job entra em ``_jobs`` já como
        ``aguardando`` para o monitor iniciá-lo quando o atual for liberado.
        """
        novo = Job(
            id=uuid.uuid4().hex[:12],
            engine=ENGINE_V2,
            uf=job.uf,
            termo=job.termo,
            status=AGUARDANDO,
            created_at=_utc_iso(),
            params=_params_do_job(job.params),
            cidades=job.cidades,
            limite=job.limite,
            workers=job.workers,
            concurrency=job.concurrency,
            rate=job.rate,
            max_minutos=job.max_minutos,
            extras=job.extras,
            refazer=False,
            completar_tiling=False,
            fase=FASE_TILING,
            origem_id=job.id,
            out_base=job.out_base,
            ufs=list(job.ufs) if job.ufs else _ufs_do_job(job),
            enriquecer=job.enriquecer,
            avancado=dict(job.avancado or {}),
            baseline=job.baseline,
            baseline_id=job.baseline_id,
            alerta_minimo=job.alerta_minimo,
        )
        self._jobs[novo.id] = novo
        return novo

    def _notificar_enriquecimento(self, job: Job) -> None:
        """Avisa o callback de enriquecimento automático (best effort)."""
        if not job.enriquecer:
            return
        callback = self.on_concluido
        if callback is None:
            return
        try:
            callback(job)
        except Exception as exc:  # o enriquecimento não pode derrubar o job
            if job.log_file:
                try:
                    with Path(job.log_file).open("a", encoding="utf-8") as fh:
                        fh.write(f"[auto-enriquecimento] {exc}\n")
                except OSError:
                    pass

    def _detectar_saida(self, job: Job) -> None:
        base = Path(job.out_base) if job.out_base else self.out_root
        if not base.is_dir():
            base = self.out_root
        # Motor v2 grava o consolidado na própria raiz do run (_runs/<job_id>).
        if (base / "_resumo.json").exists() or (base / "_lugares_unicos.jsonl").exists():
            job.out_dir = str(base)
            self._contar_lugares(job)
            return
        candidatos = [
            p for p in base.iterdir()
            if p.is_dir() and not p.name.startswith("_")
        ] if base.is_dir() else []
        if candidatos:
            candidatos.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            job.out_dir = str(candidatos[0])
            self._contar_lugares(job)

    def _contar_lugares(self, job: Job) -> None:
        if not job.out_dir:
            return
        p = Path(job.out_dir)
        # Tenta consolidado primeiro
        jsonl = p / "_lugares_unicos.jsonl"
        if jsonl.exists():
            try:
                with jsonl.open("r", encoding="utf-8", errors="replace") as fh:
                    n = sum(1 for line in fh if line.strip())
                job.place_count = n
                return
            except Exception:
                pass
        # Senão conta lugares no index.json
        index = p / "index.json"
        if index.exists():
            try:
                data = json.loads(index.read_text(encoding="utf-8"))
                job.place_count = len(data.get("lugares") or [])
            except Exception:
                pass

    # ------------------------------------------------------------------ #
    # API pública
    # ------------------------------------------------------------------ #
    def listar(self) -> list[Job]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)

    def obter(self, job_id: str) -> Optional[Job]:
        with self._lock:
            return self._jobs.get(job_id)

    def criar(self, engine: str, uf: str, termo: str, params: dict,
              cidade: Optional[str] = None, scrolls: Optional[int] = None,
              detalhes: Optional[int] = None, sem_detalhes: bool = False,
              cidades: Optional[str] = None, limite: Optional[int] = None,
              workers: Optional[int] = None, concurrency: Optional[int] = None,
              rate: Optional[float] = None, max_minutos: Optional[float] = None,
              extras: Optional[str] = None, refazer: bool = False,
              completar_tiling: bool = False,
              enriquecer: bool = False,
              avancado: Optional[dict] = None,
              baseline: Optional[str] = None,
              baseline_id: Optional[str] = None,
              alerta_minimo: Optional[int] = None) -> Job:
        job_id = uuid.uuid4().hex[:12]
        ufs = _normalizar_ufs(uf)
        if engine == ENGINE_V1 and len(ufs) > 1:
            raise ValueError("motor v1 aceita uma única UF")
        termos = _normalizar_termos(termo)
        if completar_tiling:
            if engine != ENGINE_V2:
                raise ValueError("tiling só é suportado no motor v2")
            if len(termos) > 1:
                raise ValueError("tiling não suporta múltiplos termos")
        if engine == ENGINE_V1 and len(termos) > 1:
            raise ValueError("motor v1 aceita um único termo de busca")
        termo = ", ".join(termos)
        if cidade is not None and not cidade.strip():
            cidade = None
        if cidades is not None and not cidades.strip():
            cidades = None
        if extras is not None and not extras.strip():
            extras = None
        avancado = validar_avancado(avancado)
        if baseline is not None:
            if engine != ENGINE_V2:
                raise ValueError("o alerta de mudanças só existe no motor v2")
            if not Path(baseline).is_dir():
                raise ValueError("coleta anterior não encontrada")
        if alerta_minimo is not None and (
            isinstance(alerta_minimo, bool) or not isinstance(alerta_minimo, int) or alerta_minimo < 1
        ):
            raise ValueError("alerta_minimo deve ser um inteiro >= 1")

        job = Job(
            id=job_id,
            engine=engine,
            uf=_rotulo_ufs(ufs),
            termo=termo,
            status=AGUARDANDO,
            created_at=_utc_iso(),
            params=params,
            cidade=cidade,
            scrolls=scrolls,
            detalhes=detalhes,
            sem_detalhes=sem_detalhes,
            cidades=cidades,
            limite=limite,
            workers=workers,
            concurrency=concurrency,
            rate=rate,
            max_minutos=max_minutos,
            extras=extras,
            refazer=refazer,
            completar_tiling=completar_tiling,
            fase=FASE_VARREDURA,
            ufs=ufs,
            enriquecer=enriquecer,
            avancado=avancado,
            baseline=str(baseline) if baseline else None,
            baseline_id=baseline_id if baseline else None,
            alerta_minimo=alerta_minimo if baseline else None,
        )
        with self._lock:
            self._jobs[job_id] = job
            self._save()
        return job

    def continuar(self, job_id: str) -> Optional[Job]:
        """Retoma um job terminal no mesmo ``out_base``, com um novo id."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if job.engine != ENGINE_V2:
                raise ValueError("continuar só é suportado no motor v2")
            if job.status not in {FALHOU, CANCELADA, INTERROMPIDA, DESCONHECIDO}:
                raise ValueError(
                    f"job não pode ser continuado no status {job.status}"
                )
            if not job.out_base or not Path(job.out_base).is_dir():
                raise ValueError("out_base do job não existe")

            novo = Job(
                id=uuid.uuid4().hex[:12],
                engine=ENGINE_V2,
                uf=job.uf,
                termo=job.termo,
                status=AGUARDANDO,
                created_at=_utc_iso(),
                params=_params_do_job(job.params),
                cidades=job.cidades,
                limite=job.limite,
                workers=job.workers,
                concurrency=job.concurrency,
                rate=job.rate,
                max_minutos=job.max_minutos,
                extras=job.extras,
                refazer=False,
                completar_tiling=(
                    job.completar_tiling if job.fase == FASE_VARREDURA else False
                ),
                fase=job.fase,
                origem_id=job.id,
                out_base=job.out_base,
                ufs=list(job.ufs) if job.ufs else _ufs_do_job(job),
                enriquecer=job.enriquecer,
                avancado=dict(job.avancado or {}),
                baseline=job.baseline,
                baseline_id=job.baseline_id,
                alerta_minimo=job.alerta_minimo,
            )
            self._jobs[novo.id] = novo
            self._save()
            return novo

    def logs(self, job_id: str, offset: int = 0, limit: int = 5000) -> Optional[str]:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None or not job.log_file:
            return None
        try:
            lines = Path(job.log_file).read_text(encoding="utf-8", errors="replace").splitlines()
            slice_lines = lines[offset:offset + limit]
            return "\n".join(slice_lines)
        except FileNotFoundError:
            return ""
        except Exception:
            return None

    def cancelar(self, job_id: str) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return False
            if job.status in ESTADOS_TERMINAIS:
                return False
            if self._current_proc is not None and self._current_job_id == job_id:
                job.status = CANCELADA
                job.finished_at = _utc_iso()
                try:
                    self._current_proc.terminate()
                except Exception:
                    pass
                self._save()
                return True
            # Job ainda na fila: marca como cancelado para não iniciar
            if job.status == AGUARDANDO:
                job.status = CANCELADA
                job.finished_at = _utc_iso()
                self._save()
                return True
            return False

    def parar_monitor(self) -> None:
        self._stop_monitor.set()
        if self._monitor_thread:
            self._monitor_thread.join(timeout=5)
        with self._lock:
            if self._current_proc is not None:
                try:
                    self._current_proc.terminate()
                except Exception:
                    pass

    # ------------------------------------------------------------------ #
    # Construção do comando (validação rigorosa, sem shell=True)
    # ------------------------------------------------------------------ #
    def _build_command(self, job: Job) -> list[str]:
        if job.engine not in ENGINES_VALIDOS:
            raise ValueError(f"engine inválido: {job.engine}")

        ufs = _ufs_do_job(job)
        if job.engine == ENGINE_V1 and len(ufs) > 1:
            raise ValueError("motor v1 aceita uma única UF")
        termos = self._validar_termo(job.termo)
        if job.engine == ENGINE_V1 and len(termos) > 1:
            raise ValueError("motor v1 aceita um único termo de busca")

        if job.engine == ENGINE_V1:
            return self._cmd_v1(job, ufs)
        return self._cmd_v2(job, ufs)

    def _validar_uf(self, uf: str) -> None:
        if not uf or not uf.strip():
            raise ValueError("UF é obrigatória")
        uf = uf.strip().upper()
        if len(uf) != 2 or not uf.isalpha():
            raise ValueError(f"UF inválida: {uf} (deve ser sigla de 2 letras)")

    def _validar_termo(self, termo: str) -> list[str]:
        return _normalizar_termos(termo)

    def _validar_int_positivo(self, valor: Optional[int], nome: str, minimo: int = 0) -> Optional[int]:
        if valor is None:
            return None
        if not isinstance(valor, int) or isinstance(valor, bool):
            raise ValueError(f"{nome} deve ser um número inteiro")
        if valor < minimo:
            raise ValueError(f"{nome} deve ser >= {minimo}")
        return valor

    def _validar_float_positivo(self, valor: Optional[float], nome: str, minimo: float = 0.0) -> Optional[float]:
        if valor is None:
            return None
        if not isinstance(valor, (int, float)) or isinstance(valor, bool):
            raise ValueError(f"{nome} deve ser um número")
        if valor < minimo:
            raise ValueError(f"{nome} deve ser >= {minimo}")
        return float(valor)

    def _cmd_v1(self, job: Job, ufs: list[str]) -> list[str]:
        """main.py — motor v1, cidade única."""
        cmd = [PYTHON, str(SCRIPT_V1)]
        cmd += ["--uf", ufs[0]]
        if not job.cidade or not job.cidade.strip():
            raise ValueError("cidade é obrigatória para o motor v1")
        cmd += ["--cidade", job.cidade.strip()]
        cmd += ["--termo", job.termo.strip()]
        cmd += ["--out", job.out_base or str(BASE_DIR / "out")]

        if job.scrolls is not None:
            s = self._validar_int_positivo(job.scrolls, "scrolls")
            cmd += ["--scrolls", str(s)]
        if job.sem_detalhes:
            cmd += ["--sem-detalhes"]
        elif job.detalhes is not None:
            d = job.detalhes
            if not isinstance(d, int) or isinstance(d, bool):
                raise ValueError("detalhes deve ser um número inteiro")
            cmd += ["--detalhes", str(d)]
        if (job.avancado or {}).get("chrome"):
            cmd += ["--chrome", job.avancado["chrome"]]
        cmd += ["--debug"]
        return cmd

    def _cmd_v2(self, job: Job, ufs: list[str]) -> list[str]:
        """run_parallel.py — motor v2, varredura por UF(s)."""
        cmd = [PYTHON, str(SCRIPT_V2)]
        cmd += ["--uf", ",".join(ufs)]
        cmd += ["--termo", ",".join(_normalizar_termos(job.termo))]
        cmd += ["--out", job.out_base or str(BASE_DIR / "out")]

        if job.cidades:
            cidades = job.cidades.strip()
            if cidades:
                cmd += ["--cidades", cidades]
        if job.limite is not None:
            l = self._validar_int_positivo(job.limite, "limite", 1)
            cmd += ["--limite", str(l)]
        if job.workers is not None:
            w = self._validar_int_positivo(job.workers, "workers", 1)
            cmd += ["--workers", str(w)]
        if job.concurrency is not None:
            c = self._validar_int_positivo(job.concurrency, "concurrency", 1)
            cmd += ["--concurrency", str(c)]
        if job.rate is not None:
            r = self._validar_float_positivo(job.rate, "rate", 0.1)
            cmd += ["--rate", str(r)]
        if job.max_minutos is not None:
            m = self._validar_float_positivo(job.max_minutos, "max_minutos", 1.0)
            cmd += ["--max-minutos", str(m)]
        if job.extras:
            cmd += ["--extras", job.extras.strip()]
        if job.refazer:
            cmd += ["--refazer"]
        if job.fase == FASE_TILING:
            cmd += ["--tiling"]
        if job.baseline:
            cmd += ["--baseline", job.baseline]
            if job.alerta_minimo:
                cmd += ["--alerta-minimo", str(job.alerta_minimo)]
        cmd += _flags_avancadas(job.avancado, job.fase)
        cmd += ["--debug"]
        return cmd
