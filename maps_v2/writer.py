"""Gravacao atomica da saida por cidade."""

from __future__ import annotations

import json
from pathlib import Path

from . import parse as p
from .collector import CityResult
from .util import atomic_write_gzip_jsonl, atomic_write_json, now_iso


def _page_row(page) -> dict:
    row = {
        "offset": page.offset,
        "url": page.url,
        "status": page.status,
        "n": page.n,
        "novos": page.novos,
        "bytes": page.bytes,
        "elapsed_ms": page.elapsed_ms,
        "error": page.error,
        "consulta": page.consulta,
    }
    if page.payload is not None:
        row["payload"] = page.payload
    return row


def save_city(
    out_dir: Path,
    result: CityResult,
    template_age_s: float = 0.0,
    prefixar_uf: bool = False,
    sufixo: str | None = None,
) -> dict:
    run_dir = out_dir / p.slug_cidade(result.nome, result.uf, prefixar_uf, sufixo)
    search_dir = run_dir / "search"
    search_dir.mkdir(parents=True, exist_ok=True)

    atomic_write_gzip_jsonl(
        search_dir / "paginas.jsonl.gz", [_page_row(page) for page in result.pages]
    )
    manifest = [
        {
            "pagina": i,
            "offset": page.offset,
            "arquivo": "search/paginas.jsonl.gz",
            "url": page.url,
            "n": page.n,
            "novos": page.novos,
            "status": page.status,
        }
        for i, page in enumerate(result.pages, 1)
    ]
    atomic_write_json(search_dir / "lotes.json", manifest, indent=1)

    primeiro_url = result.pages[0].url if result.pages else ""
    index = {
        "estado": result.uf,
        "cidade": result.nome,
        "termo": result.termo,
        "consulta": result.query,
        "consultas": result.consultas or [result.query],
        "por_consulta": result.por_consulta,
        "url_busca": primeiro_url,
        "gerado_em": now_iso(),
        "engine": "endpoint",
        "paginas": result.paginas,
        "saturado": bool(result.saturado),
        "parada": result.stop_reason,
        "total_lugares": len(result.places),
        "lugares": result.places,
    }
    atomic_write_json(run_dir / "index.json", index)

    run_info = {
        "iniciado_em": result.started_at,
        "finalizado_em": result.finished_at,
        "estado": result.uf,
        "cidade": result.nome,
        "termo": result.termo,
        "engine": "endpoint",
        "query": result.query,
        "consultas": result.consultas or [result.query],
        "por_consulta": result.por_consulta,
        "paginas": result.paginas,
        "offsets": [page.offset for page in result.pages],
        "saturado": bool(result.saturado),
        "parada": result.stop_reason,
        "lugares": len(result.places),
        "unicos": len({x.get("place_id") for x in result.places if x.get("place_id")}),
        "requisicoes": result.requests,
        "bytes": result.bytes,
        "elapsed_s": round(result.elapsed_s, 3),
        "template_age_s": round(template_age_s, 1),
        "erros": result.errors,
        "avisos": result.avisos,
        "saida": str(run_dir),
    }
    atomic_write_json(run_dir / "run.json", run_info)

    return {
        "pasta": run_dir.name,
        "lugares": len(result.places),
        "unicos": run_info["unicos"],
        "paginas": result.paginas,
        "saturado": bool(result.saturado),
        "bytes": result.bytes,
        "elapsed_s": round(result.elapsed_s, 3),
    }
