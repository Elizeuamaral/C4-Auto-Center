"""Testes da Fase 3R2: correções finais de proteção.

Cobrem os dois achados da auditoria independente da Fase 3R:
1. Falha do DPAPI não pode gravar o estado da licença desprotegido
   nem em silêncio (license.py).
2. Âncora da trilha de auditoria ausente/inválida/com erro de
   gravação é falha, nunca ok (database.py).
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from c4_auto_center.database import Database  # noqa: E402
from c4_auto_center.license import (  # noqa: E402
    LicenseManager, LicenseProtectionError)
from c4_auto_center.utils import ValidationError  # noqa: E402
from tests.test_fase3_seguranca import ADMIN_PASSWORD, DEVICE_A  # noqa: E402
from tests.test_fase3r_correcao import FakeProtector  # noqa: E402
from tests.test_license import EXAMPLE_CODE, EXAMPLE_INSTALL, FakeRegistry  # noqa: E402


class FailingProtector:
    """Simula DPAPI habilitado que recusa proteger (Fase 3R2)."""

    def protect(self, data):
        raise OSError("DPAPI recusou a operação")

    def unprotect(self, data):
        raise OSError("DPAPI recusou a operação")


class DpapiFailureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = [datetime(2026, 12, 23, 10, 0, 0)]
        self.registry = FakeRegistry()
        self.file_path = os.path.join(self.tmp.name, "licenca.json")

    def manager(self, protector, install_code=None, db=None):
        return LicenseManager(
            self.tmp.name, db=db, registry=self.registry,
            now_fn=lambda: self.now[0], install_code=install_code,
            device_components=DEVICE_A, state_protector=protector)

    def read_file(self):
        with open(self.file_path, encoding="utf-8") as handle:
            return handle.read()

    def test_protect_failure_never_writes_plaintext_and_recovers(self):
        ok = FakeProtector(b"maquina-a")
        manager = self.manager(ok, install_code=EXAMPLE_INSTALL)
        manager.activate(EXAMPLE_CODE)
        protected_file = self.read_file()
        protected_registry = self.registry.value
        self.assertIn('"protected": "dpapi"', protected_file)

        # DPAPI passa a falhar: nada é regravado, erro fica visível e
        # a licença ativada continua válida em memória e nos espelhos.
        manager.state_protector = FailingProtector()
        self.assertFalse(manager._touch())
        self.assertTrue(manager.persist_error)
        self.assertTrue(manager.status()["persist_error"])
        self.assertEqual(manager.status()["state"], "ativado")
        self.assertEqual(self.read_file(), protected_file)
        self.assertEqual(self.registry.value, protected_registry)
        self.assertNotIn("activation_code", self.read_file())

        # Recuperação posterior: proteção volta, grava e limpa o erro.
        manager.state_protector = ok
        self.assertTrue(manager._touch())
        self.assertIsNone(manager.persist_error)
        reopened = self.manager(ok)
        self.assertEqual(reopened.status()["state"], "ativado")

    def test_activate_with_failing_protection_raises_and_rolls_back(self):
        ok = FakeProtector(b"maquina-a")
        manager = self.manager(ok, install_code=EXAMPLE_INSTALL)
        before_file = self.read_file()
        before_registry = self.registry.value
        manager.state_protector = FailingProtector()
        with self.assertRaises(LicenseProtectionError):
            manager.activate(EXAMPLE_CODE)
        # Não vale como ativado e nenhum espelho foi tocado.
        self.assertEqual(manager.status()["state"], "teste")
        self.assertEqual(self.read_file(), before_file)
        self.assertEqual(self.registry.value, before_registry)
        # Com a proteção de volta, ativar funciona normalmente.
        manager.state_protector = ok
        manager.activate(EXAMPLE_CODE)
        self.assertEqual(manager.status()["state"], "ativado")

    def test_transfer_with_failing_protection_raises_and_rolls_back(self):
        ok = FakeProtector(b"maquina-a")
        manager = self.manager(ok, install_code=EXAMPLE_INSTALL)
        before_file = self.read_file()
        manager.state_protector = FailingProtector()
        with self.assertRaises(LicenseProtectionError):
            manager.prepare_transfer()
        self.assertEqual(manager.install_code, EXAMPLE_INSTALL)
        self.assertEqual(self.read_file(), before_file)

    def test_write_failure_preserves_and_recovers(self):
        # licenca.json como pasta: a troca do arquivo falha.
        os.makedirs(self.file_path)
        manager = self.manager(FakeProtector(b"maquina-a"),
                               install_code=EXAMPLE_INSTALL)
        self.assertTrue(manager.persist_error)
        self.assertIsNone(self.registry.value)
        self.assertEqual(manager.status()["state"], "teste")
        self.assertFalse(os.path.exists(self.file_path + ".tmp"))
        # Removido o obstáculo, a gravação seguinte se recupera.
        os.rmdir(self.file_path)
        self.assertTrue(manager._touch())
        self.assertIsNone(manager.persist_error)
        self.assertIn('"protected": "dpapi"', self.read_file())

    def test_sync_db_mirror_failure_raises_and_keeps_old_mirror(self):
        db = Database(os.path.join(self.tmp.name, "sistema.db"))
        self.addCleanup(db.close)
        ok = FakeProtector(b"maquina-a")
        manager = self.manager(ok, install_code=EXAMPLE_INSTALL, db=db)
        old_mirror = db.get_settings()["license_state_v1"]
        self.assertIn('"protected": "dpapi"', old_mirror)
        manager.state_protector = FailingProtector()
        with self.assertRaises(LicenseProtectionError):
            manager.sync_db_mirror()
        self.assertEqual(db.get_settings()["license_state_v1"], old_mirror)

    def test_without_dpapi_plain_state_is_the_defined_format(self):
        manager = self.manager(None, install_code=EXAMPLE_INSTALL)
        self.assertIsNone(manager.persist_error)
        state = json.loads(self.read_file())
        self.assertIn("checksum", state)
        self.assertNotIn("protected", state)
        manager.activate(EXAMPLE_CODE)
        self.assertEqual(manager.status()["state"], "ativado")

    def test_legacy_plain_state_migrates_only_when_protection_works(self):
        plain = self.manager(None, install_code=EXAMPLE_INSTALL)
        plain.activate(EXAMPLE_CODE)
        legacy_file = self.read_file()
        # Instalação antiga aberta com DPAPI falhando: lê o estado
        # legado, não sobrescreve nada e avisa o erro.
        failing = self.manager(FailingProtector())
        self.assertEqual(failing.status()["state"], "ativado")
        self.assertTrue(failing.persist_error)
        self.assertEqual(self.read_file(), legacy_file)
        # Com DPAPI funcionando, migra para o estado protegido.
        migrated = self.manager(FakeProtector(b"maquina-a"))
        self.assertEqual(migrated.status()["state"], "ativado")
        self.assertIn('"protected": "dpapi"', self.read_file())


class AuditAnchorFinalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "sistema.db")
        self.anchor_path = self.db_path + ".audit-anchor.json"
        self.db = Database(self.db_path)
        self.addCleanup(lambda: self.db.close())
        self.admin = self.db.create_first_admin(
            "Admin", "admin", ADMIN_PASSWORD, ADMIN_PASSWORD)
        self.db.create_client("Cliente Um")

    def reopen(self):
        self.db.close()
        self.db = Database(self.db_path)
        return self.db

    def entries(self):
        return self.db.conn.execute(
            "SELECT COUNT(*) FROM audit_log").fetchone()[0]

    def test_1_legacy_db_without_anchor_migrates_on_first_open(self):
        before = self.entries()
        self.db.close()
        os.unlink(self.anchor_path)
        # Simula banco anterior à âncora: sem sessions e sem marcador.
        raw = sqlite3.connect(self.db_path)
        raw.execute("DROP TABLE sessions")
        raw.execute(
            "DELETE FROM settings"
            " WHERE key='audit_anchor_initialized'")
        raw.commit()
        raw.close()
        self.db = Database(self.db_path)
        result = self.db.verify_audit_log()
        self.assertTrue(result["ok"])
        self.assertEqual(result["anchor_status"], "confere")
        self.assertTrue(os.path.isfile(self.anchor_path))
        self.assertEqual(self.entries(), before)

    def test_2_valid_anchor_confirms(self):
        result = self.db.verify_audit_log()
        self.assertTrue(result["ok"])
        self.assertTrue(result["chain_ok"])
        self.assertEqual(result["anchor_status"], "confere")

    def test_3_deleted_anchor_is_failure_and_never_auto_recreated(self):
        os.unlink(self.anchor_path)
        result = self.db.verify_audit_log()
        self.assertFalse(result["ok"])
        self.assertEqual(result["anchor_status"], "ausente")
        # Commit comum (operação auditada) não recria a âncora apagada.
        self.db.save_settings({"workshop_phone": "11999990000"})
        self.assertFalse(os.path.exists(self.anchor_path))
        self.assertFalse(self.db.verify_audit_log()["ok"])
        # Reabrir também não encobre: continua divergência.
        self.reopen()
        result = self.db.verify_audit_log()
        self.assertFalse(result["ok"])
        self.assertEqual(result["anchor_status"], "ausente")
        self.assertFalse(os.path.exists(self.anchor_path))

    def test_4_modified_or_invalid_anchor_is_failure(self):
        with open(self.anchor_path, encoding="utf-8") as handle:
            anchor = json.load(handle)
        anchor["head_hash"] = "0" * 64
        with open(self.anchor_path, "w", encoding="utf-8") as handle:
            json.dump(anchor, handle)
        result = self.db.verify_audit_log()
        self.assertFalse(result["ok"])
        self.assertEqual(result["anchor_status"], "diverge")
        # Arquivo ilegível: falha e abertura não sobrescreve.
        with open(self.anchor_path, "w", encoding="utf-8") as handle:
            handle.write("{quebrado")
        result = self.db.verify_audit_log()
        self.assertFalse(result["ok"])
        self.assertEqual(result["anchor_status"], "invalida")
        self.reopen()
        with open(self.anchor_path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "{quebrado")
        self.assertFalse(self.db.verify_audit_log()["ok"])

    def test_5_anchor_write_failure_is_reported_and_retried(self):
        # Temporário da âncora como pasta: a gravação falha.
        os.makedirs(self.anchor_path + ".tmp")
        self.db.save_settings({"workshop_phone": "11999990000"})
        result = self.db.verify_audit_log()
        self.assertFalse(result["ok"])
        self.assertEqual(result["anchor_status"], "erro_gravacao")
        self.assertTrue(result["anchor_error"])
        # Removido o obstáculo, o próximo commit grava e confere.
        shutil.rmtree(self.anchor_path + ".tmp")
        self.db.save_settings({"workshop_phone": "11888880000"})
        result = self.db.verify_audit_log()
        self.assertTrue(result["ok"])
        self.assertEqual(result["anchor_status"], "confere")

    def test_6_chain_reconstruction_is_detected(self):
        rows = self.db.conn.execute(
            "SELECT id, actor_id, action, entity, entity_id, detail,"
            " created_at FROM audit_log ORDER BY id").fetchall()
        prev = ""
        for row in rows:
            detail = "reescrito" if row[0] == rows[0][0] else row[5]
            entry = Database._audit_entry_hash(
                prev, row[1], row[2], row[3], row[4], detail, row[6])
            self.db.conn.execute(
                "UPDATE audit_log SET detail=?, prev_hash=?,"
                " entry_hash=? WHERE id=?",
                (detail, prev, entry, row[0]))
            prev = entry
        self.db.conn.commit()
        result = self.db.verify_audit_log()
        self.assertTrue(result["chain_ok"])
        self.assertEqual(result["anchor_status"], "diverge")
        self.assertFalse(result["ok"])

    def test_7_legitimate_recovery_preserves_records(self):
        before = self.entries()
        os.unlink(self.anchor_path)
        self.assertFalse(self.db.verify_audit_log()["ok"])
        # Sem autenticação de administrador, não recupera.
        self.db.logout()
        with self.assertRaises(ValidationError):
            self.db.recover_audit_anchor("apagada por engano")
        self.db.authenticate("admin", ADMIN_PASSWORD)
        with self.assertRaises(ValidationError):
            self.db.recover_audit_anchor("   ")
        result = self.db.recover_audit_anchor(
            "arquivo apagado por engano na limpeza da pasta")
        self.assertTrue(result["ok"])
        self.assertEqual(result["anchor_status"], "confere")
        # Nenhum registro apagado: só entraram logout, login e o da
        # recuperação.
        self.assertEqual(self.entries(), before + 3)
        last = self.db.conn.execute(
            "SELECT action, detail FROM audit_log"
            " ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(last[0], "recuperar_ancora_auditoria")
        self.assertIn("apagado por engano", last[1])

    def test_recovery_refused_when_chain_is_broken(self):
        self.db.conn.execute(
            "UPDATE audit_log SET detail='adulterado'"
            " WHERE id=(SELECT MIN(id) FROM audit_log)")
        self.db.conn.commit()
        os.unlink(self.anchor_path)
        self.db.authenticate("admin", ADMIN_PASSWORD)
        with self.assertRaises(ValidationError):
            self.db.recover_audit_anchor("tentativa")
        self.assertFalse(os.path.exists(self.anchor_path))

    def test_memory_db_has_no_anchor_by_design(self):
        memory = Database(":memory:")
        self.addCleanup(memory.close)
        result = memory.verify_audit_log()
        self.assertEqual(result["anchor_status"], "sem_ancora")
        self.assertTrue(result["ok"])


if __name__ == "__main__":
    unittest.main()
