"""Testes da Fase 3R3: correções finais de integridade.

1. Restauração não é dada como concluída com trilha/âncora inválidas:
   falha ao registrar, confirmar ou gravar a âncora preserva dados
   restaurados e cópia de segurança, sinaliza pendência persistente e
   a próxima abertura não apresenta a trilha como íntegra.
2. Nenhuma falha de espelho da licença é silenciosa: arquivo,
   Registro do Windows e SQLite registram o erro, expõem no status e
   a divergência parcial se realinha na gravação seguinte.
"""
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from c4_auto_center.database import (  # noqa: E402
    Database, RestoreAuditPendingError)
from c4_auto_center.license import (  # noqa: E402
    LicenseManager, LicenseMirrorError, LicenseProtectionError)
from c4_auto_center.utils import ValidationError  # noqa: E402
from tests.test_fase3_seguranca import ADMIN_PASSWORD, DEVICE_A  # noqa: E402
from tests.test_fase3r_correcao import FakeProtector  # noqa: E402
from tests.test_fase3r2_protecao import FailingProtector  # noqa: E402
from tests.test_license import EXAMPLE_CODE, EXAMPLE_INSTALL, FakeRegistry  # noqa: E402


class RestoreAnchorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "sistema.db")
        self.db = Database(self.db_path)
        self.addCleanup(lambda: self.db.close())
        self.db.create_first_admin(
            "Admin", "admin", ADMIN_PASSWORD, ADMIN_PASSWORD)
        self.db.create_client("Cliente Atual")
        self.backup = self.make_backup()
        self.db.authenticate("admin", ADMIN_PASSWORD)

    def make_backup(self, trigger_sql=None):
        self._backup_counter = getattr(self, "_backup_counter", 0) + 1
        source_path = os.path.join(
            self.tmp.name, f"origem-{self._backup_counter}.db")
        source = Database(source_path)
        try:
            source.create_first_admin(
                "Admin", "admin", ADMIN_PASSWORD, ADMIN_PASSWORD)
            source.create_client("Cliente do Backup")
            if trigger_sql:
                source.conn.execute(trigger_sql)
                source.conn.commit()
            backup = os.path.join(self.tmp.name, "backup.db")
            source.backup_to(backup)
            return backup
        finally:
            source.close()

    def client_names(self, db=None):
        return [c["name"] for c in (db or self.db).list_clients()]

    def safety_backups(self):
        return sorted(
            os.path.join(self.tmp.name, name)
            for name in os.listdir(self.tmp.name)
            if "antes-da-restauracao" in name and name.endswith(".db"))

    def reopen(self):
        self.db.close()
        self.db = Database(self.db_path)
        return self.db

    def test_restore_normal_confirms_trail_and_anchor(self):
        safety = self.db.restore_from(self.backup)
        self.assertTrue(os.path.isfile(safety))
        self.assertEqual(self.client_names(), ["Cliente do Backup"])
        result = self.db.verify_audit_log()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["anchor_status"], "confere")
        self.assertEqual(result["anchor_pending"], "")
        actions = [row[0] for row in self.db.conn.execute(
            "SELECT action FROM audit_log")]
        self.assertIn("restaurar_backup", actions)
        # Sessões do backup não ressuscitam.
        self.assertEqual(self.db.conn.execute(
            "SELECT COUNT(*) FROM sessions").fetchone()[0], 0)

    def test_anchor_write_failure_signals_pending_and_preserves(self):
        original = self.db._write_audit_anchor

        def fail_anchor(force=False, raise_on_error=False):
            if force:
                raise ValidationError("falha simulada da âncora")
            return original(force=force, raise_on_error=raise_on_error)

        with mock.patch.object(self.db, "_write_audit_anchor",
                               side_effect=fail_anchor):
            with self.assertRaises(RestoreAuditPendingError) as caught:
                self.db.restore_from(self.backup)
        safety = caught.exception.safety_path
        # Dados restaurados preservados, sem declarar integridade.
        self.assertEqual(self.client_names(), ["Cliente do Backup"])
        result = self.db.verify_audit_log()
        self.assertFalse(result["ok"])
        self.assertEqual(result["anchor_status"], "pendente")
        self.assertEqual(result["anchor_pending"], "restauracao")
        # Cópia de segurança preservada com a base anterior.
        self.assertTrue(os.path.isfile(safety))
        safety_db = Database(safety)
        try:
            self.assertEqual(self.client_names(safety_db),
                             ["Cliente Atual"])
        finally:
            safety_db.close()
        # Reabertura identifica a pendência, sem apresentar íntegra e
        # sem regravar a âncora automaticamente.
        anchor_path = self.db_path + ".audit-anchor.json"
        with open(anchor_path, encoding="utf-8") as handle:
            anchor_before = handle.read()
        self.reopen()
        result = self.db.verify_audit_log()
        self.assertFalse(result["ok"])
        self.assertEqual(result["anchor_status"], "pendente")
        with open(anchor_path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), anchor_before)
        # Commit comum não encobre a pendência.
        self.db.authenticate("admin", ADMIN_PASSWORD)
        self.db.create_client("Cliente Depois")
        self.assertFalse(self.db.verify_audit_log()["ok"])
        # Recuperação administrativa autorizada resolve e a trilha
        # verifica íntegra, sem apagar registros.
        entries_before = self.db.conn.execute(
            "SELECT COUNT(*) FROM audit_log").fetchone()[0]
        result = self.db.recover_audit_anchor(
            "falha operacional simulada na restauração")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["anchor_status"], "confere")
        self.assertGreaterEqual(self.db.conn.execute(
            "SELECT COUNT(*) FROM audit_log").fetchone()[0],
            entries_before)

    def test_audit_register_failure_signals_pending(self):
        # Gatilho no backup: registrar 'restaurar_backup' falha no
        # banco restaurado, como numa falha real de gravação.
        backup = self.make_backup(trigger_sql=(
            "CREATE TRIGGER falha_registro_restauracao"
            " BEFORE INSERT ON audit_log"
            " WHEN NEW.action='restaurar_backup'"
            " BEGIN SELECT RAISE(ABORT, 'falha simulada'); END"))
        self.db.authenticate("admin", ADMIN_PASSWORD)
        with self.assertRaises(RestoreAuditPendingError):
            self.db.restore_from(backup)
        self.assertEqual(self.client_names(), ["Cliente do Backup"])
        result = self.db.verify_audit_log()
        self.assertFalse(result["ok"])
        self.assertEqual(result["anchor_pending"], "restauracao")
        self.assertTrue(self.safety_backups())
        # Reabertura mantém a pendência visível.
        self.reopen()
        self.assertFalse(self.db.verify_audit_log()["ok"])
        self.assertEqual(
            self.db.verify_audit_log()["anchor_status"], "pendente")


class FailingRegistry(FakeRegistry):
    def __init__(self):
        super().__init__()
        self.fail_write = False

    def write(self, text):
        if self.fail_write:
            raise OSError("Registro recusou a gravação")
        super().write(text)


class LicenseMirrorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = [datetime(2026, 12, 23, 10, 0, 0)]
        self.registry = FailingRegistry()
        self.file_path = os.path.join(self.tmp.name, "licenca.json")
        self.db = Database(os.path.join(self.tmp.name, "sistema.db"))
        self.addCleanup(self.db.close)

    def manager(self, protector="auto", install_code=None):
        if protector == "auto":
            protector = FakeProtector(b"maquina-a")
        return LicenseManager(
            self.tmp.name, db=self.db, registry=self.registry,
            now_fn=lambda: self.now[0], install_code=install_code,
            device_components=DEVICE_A, state_protector=protector)

    def read_file(self):
        with open(self.file_path, encoding="utf-8") as handle:
            return handle.read()

    def test_registry_failure_is_not_silent_and_recovers(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        self.registry.fail_write = True
        with self.assertRaises(LicenseMirrorError) as caught:
            manager.activate(EXAMPLE_CODE)
        # Atualização parcial declarada; operação não é "concluída",
        # erro exposto no status e espelho do Registro preservado.
        self.assertEqual(caught.exception.failed_mirrors, ("registro",))
        self.assertIn("arquivo", caught.exception.updated_mirrors)
        self.assertIn("banco", caught.exception.updated_mirrors)
        self.assertTrue(manager.status()["persist_error"])
        self.assertIn("registro", manager.status()["mirror_errors"])
        self.assertNotIn("activation_code", self.registry.value or "")
        # Restabelecida a gravação, a próxima realinha todos.
        self.registry.fail_write = False
        self.assertTrue(manager._touch())
        self.assertIsNone(manager.persist_error)
        self.assertEqual(manager.mirror_errors, {})
        reopened = self.manager()
        self.assertEqual(reopened.status()["state"], "ativado")

    def test_db_mirror_failure_is_not_silent_and_recovers(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        old_mirror = self.db.get_settings()["license_state_v1"]
        real_save = self.db.save_settings

        def fail_save(values):
            raise sqlite3.OperationalError("banco ocupado (simulado)")

        self.db.save_settings = fail_save
        try:
            with self.assertRaises(LicenseMirrorError) as caught:
                manager.activate(EXAMPLE_CODE)
        finally:
            self.db.save_settings = real_save
        self.assertEqual(caught.exception.failed_mirrors, ("banco",))
        self.assertIn("banco", manager.status()["mirror_errors"])
        # Espelho do banco manteve o estado anterior.
        self.assertEqual(
            self.db.get_settings()["license_state_v1"], old_mirror)
        self.assertTrue(manager._touch())
        self.assertIsNone(manager.persist_error)
        self.assertNotEqual(
            self.db.get_settings()["license_state_v1"], old_mirror)

    def test_file_failure_preserves_previous_and_touches_nothing(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        manager.activate(EXAMPLE_CODE)
        before_registry = self.registry.value
        before_db = self.db.get_settings()["license_state_v1"]
        os.unlink(self.file_path)
        os.makedirs(self.file_path)
        with self.assertRaises(LicenseMirrorError) as caught:
            manager._persist()
        self.assertEqual(caught.exception.updated_mirrors, ())
        self.assertEqual(caught.exception.failed_mirrors, ("arquivo",))
        self.assertTrue(manager.status()["persist_error"])
        self.assertEqual(self.registry.value, before_registry)
        self.assertEqual(
            self.db.get_settings()["license_state_v1"], before_db)
        os.rmdir(self.file_path)
        self.assertTrue(manager._touch())
        self.assertIsNone(manager.persist_error)

    def test_sync_db_mirror_failure_registers_error(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        old_mirror = self.db.get_settings()["license_state_v1"]
        real_save = self.db.save_settings
        self.db.save_settings = lambda values: (_ for _ in ()).throw(
            sqlite3.OperationalError("falha simulada"))
        try:
            with self.assertRaises(LicenseMirrorError):
                manager.sync_db_mirror()
        finally:
            self.db.save_settings = real_save
        self.assertIn("banco", manager.status()["mirror_errors"])
        self.assertEqual(
            self.db.get_settings()["license_state_v1"], old_mirror)
        manager.sync_db_mirror()
        self.assertIsNone(manager.persist_error)

    def test_no_plaintext_fallback_with_dpapi_enabled(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        manager.activate(EXAMPLE_CODE)
        protected = self.read_file()
        manager.state_protector = FailingProtector()
        with self.assertRaises(LicenseProtectionError):
            manager._persist()
        self.assertEqual(self.read_file(), protected)
        self.assertIn('"protected": "dpapi"', self.read_file())
        self.assertNotIn("activation_code", self.read_file())
        self.assertTrue(manager.status()["persist_error"])


if __name__ == "__main__":
    unittest.main()
