"""Testes da Fase 3R: correções de segurança e licenciamento.

Cobrem os achados da auditoria independente da Fase 3: checksum sem
valor criptográfico, estado protegido, trilha com âncora externa,
sessão autenticada por token e expiração de sessão.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from c4_auto_center.database import Database  # noqa: E402
from c4_auto_center.license import (  # noqa: E402
    LicenseManager, _checksum_ok, _legacy_state_mac, _seal,
    _state_checksum)
from c4_auto_center.utils import ValidationError  # noqa: E402
from tests.test_fase3_seguranca import (  # noqa: E402
    ADMIN_PASSWORD, DEVICE_A, DEVICE_B, PackageSafetyTest)
from tests.test_license import EXAMPLE_CODE, EXAMPLE_INSTALL, FakeRegistry  # noqa: E402


class FakeProtector:
    """Simula DPAPI: só abre com a mesma 'chave' de máquina/usuário."""

    def __init__(self, key):
        self.key = key

    def protect(self, data):
        return self.key + b":" + data[::-1]

    def unprotect(self, data):
        prefix = self.key + b":"
        if not data.startswith(prefix):
            raise OSError("outro computador/usuário")
        return data[len(prefix):][::-1]


class LicenseStateIntegrityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = [datetime(2026, 12, 23, 10, 0, 0)]
        self.registry = FakeRegistry()

    def manager(self, device=DEVICE_A, install_code=None, protector=None):
        return LicenseManager(
            self.tmp.name, registry=self.registry,
            now_fn=lambda: self.now[0], install_code=install_code,
            device_components=device, state_protector=protector)

    def read_state(self):
        with open(os.path.join(self.tmp.name, "licenca.json"),
                  encoding="utf-8") as handle:
            return json.load(handle)

    def write_all_mirrors(self, state):
        text = json.dumps(state)
        with open(os.path.join(self.tmp.name, "licenca.json"), "w",
                  encoding="utf-8") as handle:
            handle.write(text)
        self.registry.value = text

    def test_checksum_is_not_presented_as_mac(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        state = self.read_state()
        self.assertIn("checksum", state)
        self.assertNotIn("mac", state)
        self.assertTrue(_checksum_ok(state))
        self.assertEqual(manager.status()["state"], "teste")

    def test_tampered_trial_dates_without_checksum_lock(self):
        self.manager(install_code=EXAMPLE_INSTALL)
        self.now[0] += timedelta(days=8)
        state = self.read_state()
        state["trial_start"] = self.now[0].isoformat(timespec="seconds")
        self.write_all_mirrors(state)  # sem recalcular o checksum
        tampered = self.manager()
        self.assertEqual(tampered.status()["state"], "adulterado")
        self.assertTrue(tampered.locked)
        # Ativar com código do vendedor continua possível.
        tampered.activate(EXAMPLE_CODE)
        self.assertEqual(tampered.status()["state"], "ativado")

    def test_recomputed_checksum_does_not_forge_activation(self):
        # Recalcular o checksum (público) não cria ativação: a prova
        # é a assinatura do vendedor sobre código + oficina.
        self.manager(install_code=EXAMPLE_INSTALL)
        state = self.read_state()
        state["activated_workshop"] = "Oficina Exemplo"
        state["activated_at"] = self.now[0].isoformat(timespec="seconds")
        state["activation_code"] = EXAMPLE_CODE[:-4] + "AAAA"
        self.write_all_mirrors(_seal(state))
        forged = self.manager()
        self.assertFalse(forged.is_activated)
        self.assertNotEqual(forged.status()["state"], "ativado")

    def test_tampered_identifiers_break_signed_activation(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        manager.activate(EXAMPLE_CODE)
        for field, value in (("activated_workshop", "Outra Oficina"),
                             ("install_code", "C4-WXYZ-2345")):
            with self.subTest(field=field):
                state = self.read_state()
                original = state[field]
                state[field] = value
                self.write_all_mirrors(_seal(state))
                self.assertFalse(self.manager().is_activated)
                state[field] = original
                self.write_all_mirrors(_seal(state))
        self.assertTrue(self.manager().is_activated)

    def test_invalid_activation_code_refused_valid_accepted(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        with self.assertRaises(ValidationError):
            manager.activate(EXAMPLE_CODE[:-4] + "AAAA")
        self.assertEqual(manager.activate(EXAMPLE_CODE),
                         "Oficina Exemplo")
        self.assertEqual(manager.status()["state"], "ativado")

    def test_protected_state_copied_to_other_device_does_not_open(self):
        protector_a = FakeProtector(b"maquina-a")
        manager = self.manager(install_code=EXAMPLE_INSTALL,
                               protector=protector_a)
        manager.activate(EXAMPLE_CODE)
        # Cópia simples para outro computador/usuário: o estado
        # protegido não abre e o sistema trava sem apagar dados.
        copied = self.manager(device=DEVICE_B,
                              protector=FakeProtector(b"maquina-b"))
        self.assertTrue(copied.locked)
        self.assertFalse(copied.is_activated)
        # No original continua ativado.
        original = self.manager(protector=protector_a)
        self.assertEqual(original.status()["state"], "ativado")

    def test_copy_and_legitimate_transfer_still_work(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        manager.activate(EXAMPLE_CODE)
        copied = self.manager(device=DEVICE_B)
        self.assertEqual(copied.status()["state"], "dispositivo")
        new_code = copied.prepare_transfer()
        self.assertNotEqual(new_code, EXAMPLE_INSTALL)
        with self.assertRaises(ValidationError):
            copied.activate(EXAMPLE_CODE)  # código antigo não serve

    def test_legacy_mac_state_migrates_to_checksum(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        manager.activate(EXAMPLE_CODE)
        state = self.read_state()
        state.pop("checksum", None)
        state["v"] = 2
        state["mac"] = _legacy_state_mac(state)
        self.write_all_mirrors(state)
        migrated = self.manager()
        self.assertEqual(migrated.status()["state"], "ativado")
        # Regravado no formato novo, sem o selo público antigo.
        state = self.read_state()
        self.assertEqual(state["v"], 3)
        self.assertIn("checksum", state)
        self.assertNotIn("mac", state)
        self.assertEqual(state["checksum"], _state_checksum(state))


class AuditAnchorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "sistema.db")
        self.db = Database(self.db_path)
        self.addCleanup(self.db.close)
        self.admin = self.db.create_first_admin(
            "Admin", "admin", ADMIN_PASSWORD, ADMIN_PASSWORD)
        self.db.create_client("Cliente Um")

    def test_anchor_confirms_and_reconstruction_is_detected(self):
        result = self.db.verify_audit_log()
        self.assertTrue(result["ok"])
        self.assertTrue(result["chain_ok"])
        self.assertEqual(result["anchor_status"], "confere")
        self.assertTrue(os.path.isfile(
            self.db_path + ".audit-anchor.json"))
        # Atacante com escrita no banco reconstrói a cadeia inteira:
        # a cadeia interna fecha, mas a âncora externa diverge.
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
        self.assertTrue(result["chain_ok"])  # cadeia reconstruída fecha
        self.assertEqual(result["anchor_status"], "diverge")
        self.assertFalse(result["ok"])

    def test_truncation_is_detected_by_anchor(self):
        self.db.conn.execute(
            "DELETE FROM audit_log WHERE id ="
            " (SELECT MAX(id) FROM audit_log)")
        self.db.conn.commit()
        result = self.db.verify_audit_log()
        self.assertEqual(result["anchor_status"], "diverge")
        self.assertFalse(result["ok"])


class AuthenticatedSessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = [datetime(2026, 12, 23, 10, 0, 0)]
        self.db = Database(os.path.join(self.tmp.name, "sistema.db"),
                           now_fn=lambda: self.now[0])
        self.addCleanup(self.db.close)
        self.admin = self.db.create_first_admin(
            "Admin", "admin", ADMIN_PASSWORD, ADMIN_PASSWORD)
        self.common = self.db.create_user(
            self.admin["id"], "Maria", "maria",
            "maria-oficina-2026", "maria-oficina-2026")
        self.client = self.db.create_client("Cliente Um")

    def test_declaring_admin_id_does_not_authenticate(self):
        self.db.authenticate("maria", "maria-oficina-2026")
        # Falsificação: declarar o id do administrador não libera nada.
        self.db.set_actor(self.admin["id"])
        self.assertEqual(self.db.actor_id, self.common["id"])
        for action in (
                lambda: self.db.delete_client(self.client),
                lambda: self.db.create_user(
                    self.admin["id"], "X", "xuser",
                    "oficina-2026", "oficina-2026"),
                lambda: self.db.backup_to(
                    os.path.join(self.tmp.name, "b.db"))):
            with self.assertRaises(ValidationError):
                action()
        # Token forjado também não autentica.
        self.db.set_session("token-forjado")
        self.assertIsNone(self.db.actor_id)
        with self.assertRaises(ValidationError):
            self.db.delete_client(self.client)

    def test_token_is_stored_only_as_hash(self):
        session = self.db.authenticate("admin", ADMIN_PASSWORD)
        token = session["session_token"]
        self.assertTrue(token)
        with open(os.path.join(self.tmp.name, "sistema.db"), "rb") as fh:
            self.assertNotIn(token.encode(), fh.read())
        row = self.db.conn.execute(
            "SELECT token_hash FROM sessions").fetchall()
        self.assertTrue(row)
        self.assertNotIn(token, [r[0] for r in row])

    def test_idle_and_max_expiration(self):
        self.db.authenticate("admin", ADMIN_PASSWORD)
        self.now[0] += timedelta(minutes=59)
        self.assertIsNotNone(self.db.validate_current_session())
        # Uso renova a inatividade, mas não a duração máxima.
        for _ in range(12):
            self.now[0] += timedelta(minutes=59)
            self.db.validate_current_session()
        self.now[0] += timedelta(hours=2)
        self.assertIsNone(self.db.validate_current_session())
        with self.assertRaises(ValidationError):
            self.db.delete_client(self.client)
        # Inatividade pura também expira.
        self.db.authenticate("admin", ADMIN_PASSWORD)
        self.now[0] += timedelta(minutes=61)
        self.assertIsNone(self.db.validate_current_session())

    def test_logout_switch_and_invalidation(self):
        admin_session = self.db.authenticate("admin", ADMIN_PASSWORD)
        self.db.logout()
        self.assertIsNone(self.db.actor_id)
        # Token revogado não volta a valer.
        self.assertIsNone(
            self.db.set_session(admin_session["session_token"]))
        # Troca de usuário emite sessão nova do usuário certo.
        maria = self.db.authenticate("maria", "maria-oficina-2026")
        self.assertEqual(self.db.actor_id, self.common["id"])
        # Troca de senha pelo admin invalida a sessão da Maria.
        self.db.authenticate("admin", ADMIN_PASSWORD)
        self.db.reset_user_password(
            self.admin["id"], self.common["id"],
            "maria-nova-senha-2026", "maria-nova-senha-2026")
        self.assertIsNone(self.db.set_session(maria["session_token"]))
        # Desativação e troca de perfil também invalidam.
        maria = self.db.authenticate("maria", "maria-nova-senha-2026")
        self.db.authenticate("admin", ADMIN_PASSWORD)
        self.db.update_user(self.admin["id"], self.common["id"],
                            "Maria", "maria", "admin")
        self.assertIsNone(self.db.set_session(maria["session_token"]))
        maria = self.db.authenticate("maria", "maria-nova-senha-2026")
        self.db.authenticate("admin", ADMIN_PASSWORD)
        self.db.set_user_active(self.admin["id"], self.common["id"],
                                False)
        self.assertIsNone(self.db.set_session(maria["session_token"]))

    def test_restore_does_not_resurrect_sessions(self):
        backup = os.path.join(self.tmp.name, "backup.db")
        self.db.authenticate("admin", ADMIN_PASSWORD)
        self.db.backup_to(backup)
        session = self.db.authenticate("admin", ADMIN_PASSWORD)
        self.db.restore_from(backup)
        self.assertIsNone(self.db.actor_id)
        self.assertIsNone(self.db.set_session(session["session_token"]))
        # Entrar de novo funciona com os usuários do backup.
        self.assertTrue(self.db.authenticate("admin", ADMIN_PASSWORD))


class DistributableSafety3RTest(PackageSafetyTest):
    """Reaproveita a varredura da Fase 3 (chave/gerador fora do cliente)."""


if __name__ == "__main__":
    unittest.main()
