"""Alerta de mudancas contra uma coleta baseline.

Compara o ``out_dir`` ja consolidado com o baseline e grava ``_alertas.json``
no proprio ``out_dir``. Nada da coleta e alterado alem desse arquivo.
"""

from __future__ import annotations

import json
from pathlib import Path

from .diff import comparar
from .util import atomic_write_text, now_iso


def gerar_alertas(baseline: Path, out_dir: Path, minimo: int = 1) -> dict:
    """Compara ``baseline`` com ``out_dir`` e grava ``_alertas.json``.

    ``total`` conta novos + removidos; o alerta dispara quando o total alcanca
    ``max(minimo, 1)``. Devolve o mesmo dicionario gravado no JSON.
    """
    baseline = Path(baseline)
    out_dir = Path(out_dir)
    if not baseline.is_dir():
        raise ValueError(f"baseline nao encontrado: {baseline}")

    diff = comparar(baseline, out_dir)
    resumo = diff.get("resumo") or {}
    novos = int(resumo.get("novos") or 0)
    removidos = int(resumo.get("removidos") or 0)
    alterados = int(resumo.get("alterados") or 0)
    iguais = int(resumo.get("iguais") or 0)
    total = novos + removidos

    alerta = {
        "baseline": baseline.name,
        "gerado_em": now_iso(),
        "minimo": int(minimo),
        "resumo": {
            "novos": novos,
            "removidos": removidos,
            "alterados": alterados,
            "iguais": iguais,
        },
        "total": total,
        "disparado": total >= max(int(minimo), 1),
    }
    atomic_write_text(
        out_dir / "_alertas.json",
        json.dumps(alerta, ensure_ascii=False, indent=2) + "\n",
    )
    return alerta
