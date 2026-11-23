#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Entrada do adaptador de consulta: `py server/serve.py` (ou uvicorn direto)."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))


def main() -> int:
    parser = argparse.ArgumentParser(description="API do VEX Maps Extractor")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--out", default=None, help="Pasta out/ alternativa (default: <repo>/out).")
    parser.add_argument("--reload", action="store_true", help="Recarga automática (dev).")
    args = parser.parse_args()

    if args.out:
        os.environ["MAPS_OUT_DIR"] = str(Path(args.out).resolve())

    import uvicorn

    uvicorn.run(
        "server.app:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
