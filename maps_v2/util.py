"""Utilidades do motor v2: log, escrita atomica, rate limit e formatacao."""

from __future__ import annotations

import gzip
import json
import os
import random
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Trava de seguranca: com VEX_SEM_REDE=1 nada abre o Chrome, conecta no CDP,
# dispara o scraper real nem faz HTTP de verdade. O conftest.py da raiz liga a
# variavel em toda execucao do pytest e ela e herdada pelos processos filhos,
# entao nem um job que escape de um mock chega ao Google.
SEM_REDE_ENV = "VEX_SEM_REDE"


class RedeBloqueada(RuntimeError):
    """Acesso real a rede/navegador bloqueado por VEX_SEM_REDE=1."""


def sem_rede() -> bool:
    return os.environ.get(SEM_REDE_ENV, "").strip() not in ("", "0")


def exigir_rede(acao: str) -> None:
    if sem_rede():
        raise RedeBloqueada(
            f"{SEM_REDE_ENV}=1: {acao} bloqueado (modo de teste, sem rede real)"
        )


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def read_json(path: Path):
    with path.open("r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def _tmp_path(path: Path) -> Path:
    # PID + sufixo aleatório: dois writers no mesmo processo (ex.: merges
    # concorrentes) nunca disputam o mesmo .tmp.
    return path.with_name(f"{path.name}.tmp.{os.getpid()}.{uuid.uuid4().hex[:12]}")


def atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    """Escreve em arquivo temporario e troca com os.replace (atomo no Windows)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp_path(path)
    with tmp.open("w", encoding=encoding, newline="") as fh:
        fh.write(text)
        fh.flush()
        try:
            os.fsync(fh.fileno())
        except OSError:
            pass
    os.replace(tmp, path)


def atomic_write_json(path: Path, data, indent: int | None = 2) -> None:
    atomic_write_text(
        path,
        json.dumps(data, ensure_ascii=False, indent=indent, default=str),
    )


def atomic_write_gzip_jsonl(path: Path, rows: list[dict]) -> None:
    """Escreve JSONL gzip de forma atomica (uma linha por pagina)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp_path(path)
    with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=6, newline="") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        fh.flush()
    os.replace(tmp, path)


class Log:
    """Log humano com ISO completo e espelho no console UTF-8."""

    def __init__(self, path: Path | None = None, prefix: str = ""):
        self.path = path
        self.prefix = prefix
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, msg: str) -> None:
        stamp = now_iso()
        line = f"[{stamp}]{(' ' + self.prefix) if self.prefix else ''} {msg}"
        try:
            print(line, flush=True)
        except Exception:
            pass
        if self.path is not None:
            try:
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
            except Exception:
                pass


class TokenBucket:
    """Token bucket simples para limitar requisicoes por segundo globalmente."""

    def __init__(self, rate: float, capacity: float | None = None):
        self.rate = max(0.05, float(rate))
        self.capacity = max(1.0, float(capacity if capacity is not None else max(2.0, self.rate * 2)))
        self.tokens = self.capacity
        self.updated = time.monotonic()
        self.lock = threading.Lock()
        self.total = 0

    def take(self, n: int = 1) -> float:
        """Consome n tokens, dormindo se necessario. Retorna segundos dormidos."""
        slept = 0.0
        remaining = n
        while remaining > 0:
            with self.lock:
                now = time.monotonic()
                elapsed = now - self.updated
                self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
                self.updated = now
                if self.tokens >= 1:
                    use = min(remaining, int(self.tokens))
                    self.tokens -= use
                    remaining -= use
                    self.total += use
                    if remaining <= 0:
                        return slept
                wait = max(0.01, (1 - self.tokens) / self.rate)
            time.sleep(wait)
            slept += wait
        return slept

    def set_rate(self, rate: float) -> None:
        with self.lock:
            self.rate = max(0.05, float(rate))
            self.capacity = max(1.0, max(2.0, self.rate * 2))

    def sleep_jitter(self, low_ms: int = 50, high_ms: int = 250) -> None:
        time.sleep(random.uniform(low_ms, high_ms) / 1000.0)


def fmt_eta(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, sec = divmod(rest, 60)
    if hours:
        return f"{hours}h{minutes:02d}"
    if minutes:
        return f"{minutes}min{sec:02d}"
    return f"{sec}s"


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    from math import asin, cos, radians, sin, sqrt

    r = 6371.0
    dlat = radians(lat2 - lat1)
    dlng = radians(lng2 - lng1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlng / 2) ** 2
    return 2 * r * asin(sqrt(a))


def configure_stdio() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
