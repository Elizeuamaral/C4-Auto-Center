#!/usr/bin/env python3
"""C4 Auto Center — ponto de entrada.

Uso:
    python main.py            # sistema real (teste de 7 dias / ativação)
    python main.py --demo     # demonstração (banco separado, dados fictícios)
    python main.py --db caminho\\para\\banco.db
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from c4_auto_center.app import run  # noqa: E402
from c4_auto_center.database import Database, demo_db_path  # noqa: E402
from c4_auto_center.license import LicenseManager  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description="C4 Auto Center — sistema para oficinas")
    parser.add_argument("--demo", action="store_true",
                        help="abre a demonstração (banco separado, com dados "
                             "fictícios; não usa nem altera o banco real)")
    parser.add_argument("--db", default=None, help="caminho do banco SQLite")
    args = parser.parse_args(argv)
    if args.demo:
        # Demonstração é vitrine: banco próprio e sem trava de teste.
        db = Database(args.db or demo_db_path())
        db.seed_demo()
        run(db, demo=True)
        return 0
    db = Database(args.db)
    state_dir = os.path.dirname(os.path.abspath(db.path))
    license_manager = LicenseManager(state_dir, db=db)
    run(db, license_manager=license_manager)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
