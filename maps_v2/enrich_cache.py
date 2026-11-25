"""Cache SQLite do enriquecimento de contatos.

O banco fica dentro do próprio dataset (``_enriquecimento.db``) para que uma
execução interrompida possa ser retomada sem repetir requisições. A conexão é
única e compartilhada entre as threads do orquestrador: ``check_same_thread``
é desligado e todo acesso passa por um :class:`threading.Lock`.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

from .util import now_iso

__all__ = ["NOME_BANCO", "EnrichCache", "hash_html"]

NOME_BANCO = "_enriquecimento.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sites (
  site_key TEXT PRIMARY KEY, url TEXT NOT NULL, final_url TEXT, status INTEGER,
  titulo TEXT, html_hash TEXT, fetched_at TEXT NOT NULL, erro TEXT
);
CREATE TABLE IF NOT EXISTS contatos (
  place_id TEXT PRIMARY KEY, site_key TEXT NOT NULL, emails_json TEXT NOT NULL,
  redes_json TEXT NOT NULL, fontes_json TEXT NOT NULL, telefones_json TEXT NOT NULL,
  whatsapp TEXT, email_principal TEXT, email_status TEXT, coletado_em TEXT NOT NULL
);
"""


def hash_html(html: str | bytes | None) -> str | None:
    """SHA-256 do HTML em UTF-8; ``None`` quando não há conteúdo."""
    if html is None:
        return None
    dados = html.encode("utf-8") if isinstance(html, str) else bytes(html)
    return hashlib.sha256(dados).hexdigest()


def _momento(valor: str | None) -> datetime | None:
    """Interpreta uma data ISO do cache; inválida vira ``None``."""
    if not valor:
        return None
    try:
        quando = datetime.fromisoformat(valor)
    except (TypeError, ValueError):
        return None
    if quando.tzinfo is None:
        # Dados antigos sem fuso: assume o fuso local da máquina.
        quando = quando.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return quando


def _fresco(valor: str | None, ttl_dias: float) -> bool:
    """Diz se a data ISO ainda está dentro do TTL (``ttl_dias <= 0`` expira)."""
    if ttl_dias is None or float(ttl_dias) <= 0:
        return False
    quando = _momento(valor)
    if quando is None:
        return False
    try:
        return datetime.now().astimezone() - quando <= timedelta(days=float(ttl_dias))
    except (TypeError, ValueError, OverflowError):
        return False


def _lista(valor: object) -> list:
    """Garante uma lista JSON serializável."""
    if valor is None:
        return []
    if isinstance(valor, (list, tuple)):
        return list(valor)
    return [valor]


def _json_lista(valor: object) -> str:
    return json.dumps(_lista(valor), ensure_ascii=False, default=str)


def _ler_lista(texto: str | None) -> list:
    if not texto:
        return []
    try:
        valor = json.loads(texto)
    except (TypeError, ValueError):
        return []
    if isinstance(valor, list):
        return valor
    return [valor] if valor is not None else []


class EnrichCache:
    """Cache de sites e contatos por ``site_key``/``place_id``."""

    def __init__(self, dataset_dir: Path):
        self.dataset_dir = Path(dataset_dir)
        self.dataset_dir.mkdir(parents=True, exist_ok=True)
        self.caminho = self.dataset_dir / NOME_BANCO
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = sqlite3.connect(
            self.caminho, check_same_thread=False
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    # ------------------------------------------------------------------ sites

    def site_fresco(self, site_key: str, ttl_dias: float = 90) -> dict | None:
        """Devolve o site cacheado se ainda estiver dentro do TTL."""
        with self._lock:
            if self._conn is None:
                return None
            row = self._conn.execute(
                "SELECT * FROM sites WHERE site_key = ?", (site_key,)
            ).fetchone()
        if row is None:
            return None
        dados = dict(row)
        return dados if _fresco(dados.get("fetched_at"), ttl_dias) else None

    def salvar_site(
        self,
        site_key: str,
        url: str,
        final_url: str | None,
        status: int | None,
        titulo: str | None,
        html_hash: str | None,
        erro: str | None,
    ) -> None:
        """Grava (upsert) o resultado da busca de um site."""
        with self._lock:
            if self._conn is None:
                return
            self._conn.execute(
                """
                INSERT INTO sites
                    (site_key, url, final_url, status, titulo, html_hash, fetched_at, erro)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(site_key) DO UPDATE SET
                    url = excluded.url,
                    final_url = excluded.final_url,
                    status = excluded.status,
                    titulo = excluded.titulo,
                    html_hash = excluded.html_hash,
                    fetched_at = excluded.fetched_at,
                    erro = excluded.erro
                """,
                (site_key, url, final_url, status, titulo, html_hash, now_iso(), erro),
            )
            self._conn.commit()

    # --------------------------------------------------------------- contatos

    def contato(self, place_id: str, ttl_dias: float = 90) -> dict | None:
        """Devolve o contato cacheado de um lugar se ainda estiver no TTL."""
        with self._lock:
            if self._conn is None:
                return None
            row = self._conn.execute(
                "SELECT * FROM contatos WHERE place_id = ?", (place_id,)
            ).fetchone()
        if row is None:
            return None
        dados = dict(row)
        if not _fresco(dados.get("coletado_em"), ttl_dias):
            return None
        return {
            "place_id": dados.get("place_id"),
            "site_key": dados.get("site_key"),
            "emails": _ler_lista(dados.get("emails_json")),
            "redes": _ler_lista(dados.get("redes_json")),
            "fontes": _ler_lista(dados.get("fontes_json")),
            "telefones": _ler_lista(dados.get("telefones_json")),
            "whatsapp": dados.get("whatsapp"),
            "email_principal": dados.get("email_principal"),
            "email_status": dados.get("email_status"),
            "coletado_em": dados.get("coletado_em"),
        }

    def salvar_contato(self, place_id: str, site_key: str, dados: dict) -> None:
        """Grava (upsert) os contatos extraídos de um lugar."""
        dados = dados or {}
        coletado_em = dados.get("coletado_em") or now_iso()
        with self._lock:
            if self._conn is None:
                return
            self._conn.execute(
                """
                INSERT INTO contatos
                    (place_id, site_key, emails_json, redes_json, fontes_json,
                     telefones_json, whatsapp, email_principal, email_status, coletado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(place_id) DO UPDATE SET
                    site_key = excluded.site_key,
                    emails_json = excluded.emails_json,
                    redes_json = excluded.redes_json,
                    fontes_json = excluded.fontes_json,
                    telefones_json = excluded.telefones_json,
                    whatsapp = excluded.whatsapp,
                    email_principal = excluded.email_principal,
                    email_status = excluded.email_status,
                    coletado_em = excluded.coletado_em
                """,
                (
                    place_id,
                    site_key,
                    _json_lista(dados.get("emails")),
                    _json_lista(dados.get("redes")),
                    _json_lista(dados.get("fontes")),
                    _json_lista(dados.get("telefones")),
                    dados.get("whatsapp"),
                    dados.get("email_principal"),
                    dados.get("email_status"),
                    coletado_em,
                ),
            )
            self._conn.commit()

    # --------------------------------------------------------------- ciclo

    def fechar(self) -> None:
        """Fecha a conexão; chamadas repetidas são ignoradas."""
        with self._lock:
            if self._conn is None:
                return
            try:
                self._conn.close()
            except sqlite3.Error:
                pass
            finally:
                self._conn = None

    def __enter__(self) -> "EnrichCache":
        return self

    def __exit__(self, *exc) -> None:
        self.fechar()
