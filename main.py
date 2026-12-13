#!/usr/bin/env python3
"""C4 Auto Center — ponto de entrada.

Uso:
    python main.py            # uso normal (banco local do usuário)
    python main.py --demo     # carrega dados de demonstração (banco vazio)
    python main.py --db caminho\\para\\banco.db
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from c4_auto_center.app import run  # noqa: E402
from c4_auto_center.database import Database  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description="C4 Auto Center — sistema para oficinas")
    parser.add_argument("--demo", action="store_true",
                        help="carrega dados de demonstração se o banco estiver vazio")
    parser.add_argument("--db", default=None, help="caminho do banco SQLite")
    args = parser.parse_args(argv)
    db = Database(args.db)
    if args.demo:
        db.seed_demo()
    run(db)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
