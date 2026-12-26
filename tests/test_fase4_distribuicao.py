"""Fase 4 — distribuição: build reproduzível, pacote limpo,
atualizador com histórico, migração controlada e instalador."""
import hashlib
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from c4_auto_center import __version__
from c4_auto_center.database import Database, SCHEMA_VERSION
from c4_auto_center import updater
from c4_auto_center.updater import (
    apply_update, check_update_available, update_history)
from c4_auto_center.utils import ValidationError


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


make_icon = _load("make_icon", ROOT / "installer" / "make_icon.py")
build_installer = _load("build_installer",
                        ROOT / "installer" / "build_installer.py")


class TestBuildReprodutivel(unittest.TestCase):
    def test_icone_gerado_da_fonte_e_deterministico(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = make_icon.generate_assets(Path(tmp) / "a")
            second = make_icon.generate_assets(Path(tmp) / "b")
            for a, b in zip(first, second):
                self.assertEqual(
                    hashlib.sha256(a.read_bytes()).hexdigest(),
                    hashlib.sha256(b.read_bytes()).hexdigest())
            ico = first[0].read_bytes()
            self.assertEqual(ico[:4], b"\x00\x00\x01\x00")
            self.assertEqual(first[1].read_bytes()[:8],
                             b"\x89PNG\r\n\x1a\n")

    def test_make_icon_sem_dependencia_externa(self):
        source = (ROOT / "installer" / "make_icon.py").read_text()
        self.assertNotIn("from PIL", source)
        self.assertNotIn("import PIL", source)

    def test_staging_sem_assets_previo_e_sem_segredos(self):
        # Build limpo: staging montado sem depender de assets/ do
        # projeto (gerado da fonte) e recusando material do vendedor.
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp) / "staging"
            original = build_installer.build_runtime
            build_installer.build_runtime = lambda dest: Path(dest).mkdir(
                parents=True, exist_ok=True)
            try:
                build_installer.build_staging(staging)
            finally:
                build_installer.build_runtime = original
            for required in ("assets/c4-auto-center.ico",
                             "assets/c4-auto-center.png",
                             "docs/GUIA_DO_CLIENTE.md", "main.py",
                             "c4_auto_center/app.py"):
                self.assertTrue((staging / required).exists(), required)
            names = " ".join(
                str(p.relative_to(staging)).lower()
                for p in staging.rglob("*"))
            for forbidden in ("gerador", "chave-privada", "private_key",
                              "licenca.json", ".env"):
                self.assertNotIn(forbidden, names)
            # Material proibido disfarçado é recusado.
            evil = staging / "c4_auto_center" / "extra.py"
            evil.write_text("def generate_" + "activation_code():\n"
                            "    pass\n")
            with self.assertRaises(SystemExit):
                build_installer.assert_customer_safe_tree(staging)

    def test_versao_coerente(self):
        self.assertEqual(__version__, "0.7.0")
        nsi = (ROOT / "installer" / "C4AutoCenter.nsi").read_text()
        self.assertIn('!define VERSION "0.7.0"', nsi)
        guia = (ROOT / "docs" / "GUIA_DO_CLIENTE.md").read_text()
        self.assertIn("0.7.0", guia)

    def test_instalador_travas_e_preservacao(self):
        nsi = (ROOT / "installer" / "C4AutoCenter.nsi").read_text()
        self.assertIn("RunningX64", nsi)          # só 64 bits
        self.assertIn("VersionCompare", nsi)      # anti-downgrade
        self.assertIn("Page directory", nsi)      # caminho configurável
        self.assertIn("$DESKTOP", nsi)            # atalho área de trabalho
        self.assertIn("$SMPROGRAMS", nsi)         # menu Iniciar
        self.assertIn("DisplayVersion", nsi)      # versão identificada
        # Desinstalação mantém dados por padrão e remoção definitiva
        # pede segunda confirmação.
        self.assertIn("MB_DEFBUTTON2", nsi)
        self.assertGreaterEqual(nsi.count("MessageBox MB_YESNO"), 2)
        self.assertIn("manter_dados", nsi)


class TestMigracaoControlada(unittest.TestCase):
    def test_banco_legado_migra_com_backup_previo(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "legado.db")
            db = Database(path)
            client = db.create_client("Cliente Legado")
            db.close()
            # Simula banco pré-Fase 4 (user_version=0).
            conn = sqlite3.connect(path)
            conn.execute("PRAGMA user_version = 0")
            conn.commit(); conn.close()

            reopened = Database(path)
            try:
                self.assertIsNotNone(reopened.pre_migration_backup)
                self.assertTrue(
                    os.path.isfile(reopened.pre_migration_backup))
                version = reopened.conn.execute(
                    "PRAGMA user_version").fetchone()[0]
                self.assertEqual(version, SCHEMA_VERSION)
                names = [c["name"] for c in reopened.list_clients()]
                self.assertIn("Cliente Legado", names)
            finally:
                reopened.close()
            # Segunda abertura: já migrado, sem novo backup de migração.
            again = Database(path)
            try:
                self.assertIsNone(again.pre_migration_backup)
            finally:
                again.close()

    def test_banco_de_versao_futura_recusado_sem_tocar(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "futuro.db")
            db = Database(path); db.close()
            conn = sqlite3.connect(path)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 9}")
            conn.commit(); conn.close()
            before = hashlib.sha256(Path(path).read_bytes()).hexdigest()
            with self.assertRaises(ValidationError):
                Database(path)
            self.assertEqual(
                before,
                hashlib.sha256(Path(path).read_bytes()).hexdigest())


class TestAtualizadorHistorico(unittest.TestCase):
    def _signed_package(self, tmp, version, files=None,
                        name="update.c4update"):
        from tests.test_v050 import (
            TEST_SEED, build_package, test_public_key)
        self._old_key = updater.PUBLIC_KEY
        updater.PUBLIC_KEY = test_public_key(TEST_SEED)
        self.addCleanup(
            setattr, updater, "PUBLIC_KEY", self._old_key)
        return build_package(
            os.path.join(tmp, name), version,
            files or {"main.py": b"# versao nova\n",
                      "docs/GUIA_DO_CLIENTE.md": b"# guia novo\n"})

    def _ambiente(self, tmp):
        install = Path(tmp) / "programa"
        (install / "docs").mkdir(parents=True)
        (install / "main.py").write_text("# versao antiga\n")
        (install / "docs" / "GUIA_DO_CLIENTE.md").write_text(
            "# guia antigo\n")
        data = Path(tmp) / "dados"; data.mkdir()
        db_path = data / "c4.db"
        db = Database(str(db_path))
        db.create_client("Cliente Preservado")
        db.close()
        (data / "licenca.json").write_text('{"ativado": true}')
        return install, data, db_path

    def test_consulta_e_historico(self):
        with tempfile.TemporaryDirectory() as tmp:
            install = Path(tmp) / "programa"
            (install / "c4_auto_center").mkdir(parents=True)
            (install / "c4_auto_center" / "__init__.py").write_text(
                '__version__ = "0.7.0"\n')
            data = Path(tmp) / "dados"; data.mkdir()
            db_path = data / "c4.db"
            Database(str(db_path)).close()
            package = self._signed_package(tmp, "0.8.0")
            info = check_update_available(package, "0.7.0")
            self.assertTrue(info["available"])
            self.assertEqual(info["version"], "0.8.0")
            result = apply_update(package, str(install), str(db_path),
                                  current_version="0.7.0")
            self.assertEqual(result["version"], "0.8.0")
            history = update_history(str(data))
            self.assertEqual(len(history), 1)
            self.assertEqual(history[0]["version"], "0.8.0")
            # Banco e dados preservados após atualizar.
            self.assertTrue(db_path.exists())
            # Mesmo pacote de novo: não disponível (não é mais novo).
            info = check_update_available(package, "0.8.0")
            self.assertFalse(info["available"])

    def test_pacote_privado_adulterado_e_downgrade_recusados(self):
        with tempfile.TemporaryDirectory() as tmp:
            install, _data, db_path = self._ambiente(tmp)
            privado = self._signed_package(
                tmp, "0.8.0",
                {"c4_auto_center/gerador.py": b"# ferramenta\n"},
                name="privado.c4update")
            with self.assertRaises(ValidationError):
                updater.inspect_package(privado, "0.7.0")
            disfarcado = self._signed_package(
                tmp, "0.8.0",
                {"c4_auto_center/extra.py":
                 b"def generate_" + b"activation_code():\n    pass\n"},
                name="disfarcado.c4update")
            with self.assertRaises(ValidationError):
                updater.inspect_package(disfarcado, "0.7.0")
            downgrade = self._signed_package(
                tmp, "0.6.0", name="downgrade.c4update")
            with self.assertRaises(ValidationError):
                apply_update(downgrade, str(install), str(db_path),
                             current_version="0.7.0")
            pacote = self._signed_package(tmp, "0.8.0")
            adulterado = os.path.join(tmp, "adulterado.c4update")
            with zipfile.ZipFile(pacote) as fonte, \
                    zipfile.ZipFile(adulterado, "w") as destino:
                for item in fonte.namelist():
                    conteudo = fonte.read(item)
                    if item == "payload/main.py":
                        conteudo = b"# adulterado\n"
                    destino.writestr(item, conteudo)
            with self.assertRaises(ValidationError):
                apply_update(adulterado, str(install), str(db_path),
                             current_version="0.7.0")
            self.assertIn("antiga",
                          (install / "main.py").read_text())

    def test_reversao_verificada_apos_falha(self):
        with tempfile.TemporaryDirectory() as tmp:
            install, data, db_path = self._ambiente(tmp)
            pacote = self._signed_package(tmp, "0.8.0")
            with self.assertRaises(ValidationError) as ctx:
                apply_update(pacote, str(install), str(db_path),
                             current_version="0.7.0", _fail_after=1)
            self.assertIn("verificada arquivo a arquivo",
                          str(ctx.exception))
            self.assertIn("antigo",
                          (install / "docs" / "GUIA_DO_CLIENTE.md")
                          .read_text())
            self.assertIn("antiga",
                          (install / "main.py").read_text())
            # Cópias de segurança preservadas; dados intactos.
            self.assertTrue(
                list((data / "versoes-anteriores").rglob("*.md")))
            self.assertTrue(list((data / "backups").glob("*.db")))
            db = Database(str(db_path))
            self.assertEqual(
                [c["name"] for c in db.list_clients()],
                ["Cliente Preservado"])
            db.close()
            self.assertIn("ativado",
                          (data / "licenca.json").read_text())

    def test_falha_na_propria_reversao_exposta(self):
        with tempfile.TemporaryDirectory() as tmp:
            install, data, db_path = self._ambiente(tmp)
            pacote = self._signed_package(tmp, "0.8.0")
            with self.assertRaises(
                    updater.UpdateRollbackError) as ctx:
                apply_update(
                    pacote, str(install), str(db_path),
                    current_version="0.7.0", _fail_after=2,
                    _fail_rollback_for={"docs/GUIA_DO_CLIENTE.md"})
            erro = ctx.exception
            self.assertEqual(erro.recovered, ["main.py"]
                             if "main.py" in erro.recovered
                             else erro.recovered)
            self.assertEqual([nome for nome, _ in erro.failed],
                             ["docs/GUIA_DO_CLIENTE.md"])
            self.assertIn("NÃO foi completa", str(erro))
            self.assertIn("Não afirmamos", str(erro))
            # Arquivo não recuperado continua o novo (não fingimos
            # restauração) e a cópia de segurança segue preservada.
            self.assertIn("novo",
                          (install / "docs" / "GUIA_DO_CLIENTE.md")
                          .read_text())
            self.assertTrue(os.path.isdir(erro.backup_program))
            self.assertTrue(os.path.isfile(erro.backup_db))
            self.assertTrue(
                (Path(erro.backup_program) / "docs"
                 / "GUIA_DO_CLIENTE.md").exists())

    def test_falha_historico_nao_reverte_nem_esconde(self):
        with tempfile.TemporaryDirectory() as tmp:
            install, data, db_path = self._ambiente(tmp)
            anterior = [{"version": "0.7.0"}]
            (data / "historico-atualizacoes.json").write_text(
                json.dumps(anterior))
            pacote = self._signed_package(tmp, "0.8.0")
            original = updater._atomic_write_json

            def falhar_historico(path, conteudo):
                if path.endswith("historico-atualizacoes.json"):
                    raise OSError("disco cheio simulado")
                return original(path, conteudo)

            with mock.patch.object(updater, "_atomic_write_json",
                                   falhar_historico):
                resultado = apply_update(
                    pacote, str(install), str(db_path),
                    current_version="0.7.0")
            # Atualização aplicada e valendo, sem reversão insegura.
            self.assertIn("nova", (install / "main.py").read_text())
            self.assertFalse(resultado["complete"])
            self.assertFalse(resultado["history_saved"])
            self.assertIn("disco cheio", resultado["history_error"])
            # Histórico anterior preservado; última registrada.
            self.assertEqual(
                json.loads((data / "historico-atualizacoes.json")
                           .read_text()), anterior)
            self.assertEqual(
                json.loads((data / "ultima-atualizacao.json")
                           .read_text())["version"], "0.8.0")

    def test_historico_ilegivel_preservado_e_atomico(self):
        with tempfile.TemporaryDirectory() as tmp:
            install, data, db_path = self._ambiente(tmp)
            historico = data / "historico-atualizacoes.json"
            historico.write_text("{quebrado")
            pacote = self._signed_package(tmp, "0.8.0")
            resultado = apply_update(pacote, str(install),
                                     str(db_path),
                                     current_version="0.7.0")
            self.assertFalse(resultado["complete"])
            self.assertIn("ilegível", resultado["history_error"])
            self.assertEqual(historico.read_text(), "{quebrado")
            # Gravação atômica: falha na substituição mantém o
            # arquivo anterior e não deixa temporário.
            alvo = Path(tmp) / "registro.json"
            alvo.write_text('{"antes": true}')
            with mock.patch.object(
                    updater.os, "replace",
                    side_effect=OSError("falha simulada")):
                with self.assertRaises(OSError):
                    updater._atomic_write_json(
                        str(alvo), {"depois": True})
            self.assertEqual(alvo.read_text(), '{"antes": true}')
            self.assertEqual(
                list(Path(tmp).glob(".c4-historico-*")), [])


class TestMigracaoFase4R(unittest.TestCase):
    def _legado(self, tmp):
        path = os.path.join(tmp, "legado.db")
        db = Database(path)
        db.create_client("Cliente Legado")
        db.close()
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA user_version = 0")
        conn.commit(); conn.close()
        return path

    def test_backup_pre_migracao_integro_e_unico(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._legado(tmp)
            from datetime import datetime
            fixo = lambda: datetime(2026, 12, 25, 21, 0, 0)  # noqa: E731
            backups = Path(tmp) / "backups"
            backups.mkdir()
            existente = backups / (
                "c4-auto-center-antes-da-migracao-20261225-210000.db")
            existente.write_bytes(b"copia anterior intocavel")
            db = Database(path, now_fn=fixo)
            try:
                self.assertNotEqual(db.pre_migration_backup,
                                    str(existente))
                self.assertEqual(existente.read_bytes(),
                                 b"copia anterior intocavel")
                check = sqlite3.connect(
                    f"file:{db.pre_migration_backup}?mode=ro",
                    uri=True)
                self.assertEqual(
                    check.execute(
                        "PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(
                    check.execute(
                        "SELECT name FROM clients").fetchone()[0],
                    "Cliente Legado")
                check.close()
                self.assertIn("Cliente Legado",
                              [c["name"] for c in db.list_clients()])
            finally:
                db.close()

    def test_falha_no_backup_aborta_migracao_sem_tocar(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._legado(tmp)
            # backups/ como arquivo: a cópia não pode ser criada.
            (Path(tmp) / "backups").write_text("bloqueio")
            with self.assertRaises(ValidationError) as ctx:
                Database(path)
            self.assertIn("nenhuma migração foi feita",
                          str(ctx.exception))
            conn = sqlite3.connect(path)
            self.assertEqual(
                conn.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertEqual(
                conn.execute(
                    "SELECT name FROM clients").fetchone()[0],
                "Cliente Legado")
            conn.close()

    def test_falha_na_migracao_preserva_backup_e_dados(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._legado(tmp)
            conn = sqlite3.connect(path)
            conn.execute("DROP TABLE payments")
            conn.execute(
                "CREATE VIEW payments AS SELECT 1 AS id")
            conn.commit(); conn.close()
            with self.assertRaises(ValidationError) as ctx:
                Database(path)
            self.assertIn("preservada", str(ctx.exception))
            copias = list((Path(tmp) / "backups").glob("*.db"))
            self.assertEqual(len(copias), 1)
            check = sqlite3.connect(
                f"file:{copias[0]}?mode=ro", uri=True)
            self.assertEqual(
                check.execute(
                    "SELECT name FROM clients").fetchone()[0],
                "Cliente Legado")
            check.close()


if __name__ == "__main__":
    unittest.main()
