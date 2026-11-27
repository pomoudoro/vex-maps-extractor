"""Fila/checkpoint SQLite em WAL com claim atomico e lease por worker."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .util import atomic_write_json, now_iso
from . import parse as p


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _utc_after(seconds: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat(timespec="seconds")


SCHEMA = """
CREATE TABLE IF NOT EXISTS cidades (
  id            INTEGER PRIMARY KEY,
  uf            TEXT NOT NULL,
  nome          TEXT NOT NULL,
  slug          TEXT NOT NULL,
  lat           REAL,
  lng           REAL,
  area_km2      REAL,
  populacao     INTEGER,
  prioridade    INTEGER DEFAULT 0,
  status        TEXT NOT NULL DEFAULT 'pendente',
  engine        TEXT,
  paginas       INTEGER DEFAULT 0,
  lugares       INTEGER DEFAULT 0,
  unicos        INTEGER DEFAULT 0,
  saturado      INTEGER DEFAULT 0,
  tentativas    INTEGER DEFAULT 0,
  worker        TEXT,
  lease_until   TEXT,
  iniciado_em   TEXT,
  finalizado_em TEXT,
  erro          TEXT,
  atualizado_em TEXT
);

CREATE TABLE IF NOT EXISTS eventos (
  id        INTEGER PRIMARY KEY AUTOINCREMENT,
  ts        TEXT NOT NULL,
  worker    TEXT,
  cidade_id INTEGER,
  nivel     TEXT,
  evento    TEXT,
  detalhe   TEXT
);

CREATE INDEX IF NOT EXISTS idx_cidades_status
  ON cidades(status, prioridade DESC, id);

-- F4: tiles do quadtree por cidade (retomavel)
CREATE TABLE IF NOT EXISTS tiles (
  cidade_id     INTEGER NOT NULL,
  chave         TEXT NOT NULL,
  lat           REAL NOT NULL,
  lng           REAL NOT NULL,
  passo_km      REAL NOT NULL,
  nivel         INTEGER NOT NULL DEFAULT 0,
  status        TEXT NOT NULL DEFAULT 'pendente',
  retornados    INTEGER DEFAULT 0,
  novos         INTEGER DEFAULT 0,
  paginas       INTEGER DEFAULT 0,
  parada        TEXT,
  atualizado_em TEXT,
  PRIMARY KEY (cidade_id, chave)
);
"""


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), timeout=30.0)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA busy_timeout=30000")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass

    # -- fila ---------------------------------------------------------------

    def seed(
        self,
        cidades: list[dict],
        geo: dict | None = None,
        baseline_counts: dict | None = None,
        prefixar_uf: bool = False,
        sufixo: str | None = None,
    ) -> int:
        geo_map = (geo or {}).get("municipios") or {}
        baseline_counts = baseline_counts or {}
        inseridas = 0
        with self.conn:
            for cidade in cidades:
                entry = geo_map.get(str(cidade["id"])) or {}
                uf_cidade = entry.get("uf") or p.uf_of(cidade)
                prioridade = baseline_counts.get(str(cidade["id"]), 0)
                cur = self.conn.execute(
                    """
                    INSERT INTO cidades (id, uf, nome, slug, lat, lng, prioridade, atualizado_em)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                      uf=excluded.uf, nome=excluded.nome, slug=excluded.slug,
                      lat=excluded.lat, lng=excluded.lng,
                      prioridade=MAX(cidades.prioridade, excluded.prioridade)
                    """,
                    (
                        int(cidade["id"]),
                        entry.get("uf") or "",
                        cidade["nome"],
                        p.slug_cidade(cidade["nome"], uf_cidade, prefixar_uf, sufixo),
                        entry.get("lat"),
                        entry.get("lng"),
                        int(prioridade),
                        now_iso(),
                    ),
                )
                if cur.rowcount:
                    inseridas += 1
        return inseridas

    def claim(self, worker: str, lease_s: float = 600.0) -> dict | None:
        now = _utc_now()
        lease = _utc_after(lease_s)
        with self.conn:
            row = self.conn.execute(
                """
                UPDATE cidades
                SET status='em_andamento',
                    worker=?,
                    lease_until=?,
                    iniciado_em=COALESCE(iniciado_em, ?),
                    tentativas=tentativas+1,
                    atualizado_em=?
                WHERE id = (
                  SELECT id FROM cidades
                  WHERE status IN ('pendente', 'bloqueado')
                     OR (status='em_andamento' AND COALESCE(lease_until,'') < ?)
                     OR (status='erro' AND tentativas < 3 AND COALESCE(lease_until,'') < ?)
                  ORDER BY prioridade DESC, id
                  LIMIT 1
                )
                RETURNING *
                """,
                (worker, lease, now, now, now, now),
            ).fetchone()
        return dict(row) if row else None

    def heartbeat(self, city_id: int, worker: str, lease_s: float = 600.0) -> None:
        with self.conn:
            self.conn.execute(
                """
                UPDATE cidades SET lease_until=?, atualizado_em=?
                WHERE id=? AND worker=? AND status='em_andamento'
                """,
                (_utc_after(lease_s), now_iso(), int(city_id), worker),
            )

    def finish(
        self,
        city_id: int,
        worker: str,
        status: str,
        *,
        engine: str = "endpoint",
        paginas: int = 0,
        lugares: int = 0,
        unicos: int = 0,
        saturado: bool = False,
        erro: str | None = None,
    ) -> None:
        lease = _utc_after(60) if status == "erro" else None
        with self.conn:
            self.conn.execute(
                """
                UPDATE cidades
                SET status=?, engine=?, paginas=?, lugares=?, unicos=?, saturado=?,
                    erro=?, finalizado_em=?, lease_until=?, atualizado_em=?
                WHERE id=?
                """,
                (
                    status,
                    engine,
                    int(paginas),
                    int(lugares),
                    int(unicos),
                    1 if saturado else 0,
                    erro,
                    now_iso(),
                    lease,
                    now_iso(),
                    int(city_id),
                ),
            )

    def release_worker(self, worker: str) -> list[str]:
        """Devolve para a fila as cidades em_andamento de um worker que caiu."""
        with self.conn:
            rows = self.conn.execute(
                """
                UPDATE cidades
                SET status='pendente', worker=NULL, lease_until=NULL, atualizado_em=?
                WHERE status='em_andamento' AND worker=?
                RETURNING nome
                """,
                (now_iso(), worker),
            ).fetchall()
        return [row["nome"] for row in rows]

    # -- tiles (F4) -----------------------------------------------------------

    def add_tiles(self, cidade_id: int, tiles: list[dict]) -> int:
        with self.conn:
            cur = self.conn.executemany(
                """
                INSERT OR IGNORE INTO tiles (cidade_id, chave, lat, lng, passo_km, nivel, atualizado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (int(cidade_id), t["chave"], t["lat"], t["lng"], t["passo_km"], t["nivel"], now_iso())
                    for t in tiles
                ],
            )
        return cur.rowcount

    def tiles(self, cidade_id: int, status: str | None = None) -> list[dict]:
        sql = "SELECT * FROM tiles WHERE cidade_id=?"
        params: list = [int(cidade_id)]
        if status:
            sql += " AND status=?"
            params.append(status)
        rows = self.conn.execute(sql + " ORDER BY nivel, chave", params).fetchall()
        return [dict(row) for row in rows]

    def finish_tile(self, cidade_id: int, chave: str, status: str, *, retornados: int = 0,
                    novos: int = 0, paginas: int = 0, parada: str | None = None) -> None:
        with self.conn:
            self.conn.execute(
                """
                UPDATE tiles SET status=?, retornados=?, novos=?, paginas=?, parada=?, atualizado_em=?
                WHERE cidade_id=? AND chave=?
                """,
                (status, int(retornados), int(novos), int(paginas), parada, now_iso(),
                 int(cidade_id), chave),
            )

    def set_city_counts(self, cidade_id: int, lugares: int, paginas: int) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE cidades SET lugares=?, unicos=?, paginas=?, atualizado_em=? WHERE id=?",
                (int(lugares), int(lugares), int(paginas), now_iso(), int(cidade_id)),
            )

    def reset(self, cidade_ids: list[int] | None = None) -> int:
        params: list = []
        where = ""
        if cidade_ids:
            where = "WHERE id IN (" + ",".join("?" for _ in cidade_ids) + ")"
            params = [int(x) for x in cidade_ids]
        with self.conn:
            cur = self.conn.execute(
                f"""
                UPDATE cidades
                SET status='pendente', worker=NULL, lease_until=NULL, erro=NULL,
                    paginas=0, lugares=0, unicos=0, saturado=0, atualizado_em=?
                {where}
                """,
                [now_iso(), *params],
            )
        return cur.rowcount

    # -- leitura / export ---------------------------------------------------

    def stats(self) -> dict:
        rows = self.conn.execute(
            "SELECT status, COUNT(*) AS n, SUM(lugares) AS lugares FROM cidades GROUP BY status"
        ).fetchall()
        por_status = {row["status"]: row["n"] for row in rows}
        total = self.conn.execute("SELECT COUNT(*) FROM cidades").fetchone()[0]
        lugares = self.conn.execute("SELECT COALESCE(SUM(lugares),0) FROM cidades").fetchone()[0]
        paginas = self.conn.execute("SELECT COALESCE(SUM(paginas),0) FROM cidades").fetchone()[0]
        saturadas = self.conn.execute(
            "SELECT COUNT(*) FROM cidades WHERE saturado=1"
        ).fetchone()[0]
        return {
            "total": total,
            "por_status": por_status,
            "lugares": lugares,
            "paginas": paginas,
            "saturadas": saturadas,
        }

    def all_cities(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM cidades ORDER BY id").fetchall()
        return [dict(row) for row in rows]

    def export_progress(self, path: Path) -> dict:
        cidades = {}
        for row in self.all_cities():
            cidades[str(row["id"])] = {
                "nome": row["nome"],
                "status": row["status"],
                "lugares": row["lugares"],
                "unicos": row["unicos"],
                "paginas": row["paginas"],
                "saturado": bool(row["saturado"]),
                "engine": row["engine"],
                "detalhes": 0,
                "pasta": row["slug"],
                "erro": row["erro"] or "",
                "tentativas": row["tentativas"],
                "atualizado_em": row["atualizado_em"],
            }
        data = {
            "atualizado_em": now_iso(),
            "total": len(cidades),
            "cidades": cidades,
            "stats": self.stats(),
        }
        atomic_write_json(path, data, indent=2)
        return data

    def event(
        self, evento: str, *, worker: str | None = None, cidade_id: int | None = None,
        nivel: str = "info", detalhe: str | None = None
    ) -> None:
        try:
            with self.conn:
                self.conn.execute(
                    "INSERT INTO eventos (ts, worker, cidade_id, nivel, evento, detalhe) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (now_iso(), worker, cidade_id, nivel, evento, detalhe),
                )
        except Exception:
            pass

    def pending_count(self) -> int:
        row = self.conn.execute(
            """
            SELECT COUNT(*) FROM cidades
            WHERE status IN ('pendente', 'bloqueado')
               OR (status='em_andamento' AND COALESCE(lease_until,'') < ?)
               OR (status='erro' AND tentativas < 3 AND COALESCE(lease_until,'') < ?)
            """,
            (_utc_now(), _utc_now()),
        ).fetchone()
        return int(row[0]) if row else 0

    def tem_pendentes(self) -> bool:
        """Ha cidade para claim (mesma condicao do claim)?

        DB vazio ainda nao foi seedado: nao ha como saber, entao nao pular.
        """
        total = self.conn.execute("SELECT COUNT(*) FROM cidades").fetchone()[0]
        if not total:
            return True
        return self.pending_count() > 0
