#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Entrypoint do motor v2 (endpoint JSON + SQLite + concorrencia).

Exemplos:
    .venv/Scripts/python.exe run_parallel.py --uf SP --termo pizzaria --workers 1 --concurrency 4 --rate 2.5
    .venv/Scripts/python.exe run_parallel.py --uf SP --termo pizzaria --consolidar
"""

from __future__ import annotations

from maps_v2.runner import main

if __name__ == "__main__":
    raise SystemExit(main())
