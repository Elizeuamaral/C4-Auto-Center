"""Testes da Fase 3: segurança, licenciamento, login e LGPD."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from c4_auto_center import database as database_module  # noqa: E402
from c4_auto_center import license as license_module  # noqa: E402
from c4_auto_center.database import Database, hash_password  # noqa: E402
from c4_auto_center.license import LicenseManager, _seal  # noqa: E402
from c4_auto_center.updater import _path_allowed  # noqa: E402
from c4_auto_center.utils import ValidationError  # noqa: E402
from tests.test_license import EXAMPLE_CODE, EXAMPLE_INSTALL, FakeRegistry  # noqa: E402

DEVICE_A = {"machine": "maquina-a", "volume": "volume-a",
            "hostname": "pc-oficina", "user": "dono",
            "network": "aa-bb-cc"}
DEVICE_B = {"machine": "maquina-b", "volume": "volume-b",
            "hostname": "pc-outro", "user": "outra-pessoa",
            "network": "dd-ee-ff"}
ADMIN_PASSWORD = "oficina-segura-2026"


class LicenseDeviceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = [datetime(2026, 12, 23, 10, 0, 0)]
        self.registry = FakeRegistry()

    def manager(self, device=DEVICE_A, install_code=None, db=None):
        return LicenseManager(
            self.tmp.name, db=db, registry=self.registry,
            now_fn=lambda: self.now[0], install_code=install_code,
            device_components=device)

    def test_copied_activated_license_locks_on_other_device(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        manager.activate(EXAMPLE_CODE)
        self.now[0] += timedelta(days=365)
        copied = self.manager(device=DEVICE_B)
        self.assertEqual(copied.status()["state"], "dispositivo")
        self.assertTrue(copied.locked)
        self.assertFalse(copied.is_activated)
        # Recolar o código antigo não revincula a cópia.
        with self.assertRaises(ValidationError):
            copied.activate(EXAMPLE_CODE)
        # No computador original continua ativado.
        original = self.manager(device=DEVICE_A)
        self.assertEqual(original.status()["state"], "ativado")

    def test_copied_trial_locks_on_other_device(self):
        self.manager()
        copied = self.manager(device=DEVICE_B)
        self.assertEqual(copied.status()["state"], "dispositivo")
        self.assertTrue(copied.locked)

    def test_common_hardware_changes_do_not_lock(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        manager.activate(EXAMPLE_CODE)
        changed = dict(DEVICE_A, hostname="pc-novo-nome",
                       user="gerente", network="11-22-33")
        self.assertEqual(
            self.manager(device=changed).status()["state"], "ativado")
        # Um componente forte trocado (placa-mãe) também não bloqueia.
        changed = dict(changed, machine="maquina-nova")
        self.assertEqual(
            self.manager(device=changed).status()["state"], "ativado")

    def test_legitimate_transfer_gets_new_install_code_and_activates(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        manager.activate(EXAMPLE_CODE)
        self.now[0] += timedelta(days=30)
        copied = self.manager(device=DEVICE_B)
        self.assertTrue(copied.locked)
        # O vendedor emite código para o NOVO código de instalação;
        # o exemplo assinado corresponde a EXAMPLE_INSTALL.
        with mock.patch.object(license_module, "new_install_code",
                               return_value=EXAMPLE_INSTALL):
            new_code = copied.prepare_transfer()
        self.assertEqual(new_code, EXAMPLE_INSTALL)
        self.assertFalse(copied.device_mismatch)
        # Sem teste novo: o início original foi preservado (vencido).
        self.assertEqual(copied.status()["state"], "vencido")
        workshop = copied.activate(EXAMPLE_CODE)
        self.assertEqual(workshop, "Oficina Exemplo")
        reopened = self.manager(device=DEVICE_B)
        self.assertEqual(reopened.status()["state"], "ativado")
        # E a licença transferida não volta a abrir no aparelho antigo
        # pela cópia do estado novo.
        back = self.manager(device=DEVICE_A)
        self.assertEqual(back.status()["state"], "dispositivo")

    def test_legacy_state_migrates_without_locking_then_binds(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        manager.activate(EXAMPLE_CODE)
        path = os.path.join(self.tmp.name, "licenca.json")
        with open(path, encoding="utf-8") as handle:
            state = json.load(handle)
        state["v"] = 1
        state.pop("device_components", None)
        state.pop("device_bound_at", None)
        text = json.dumps(_seal(state))
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        self.registry.value = text
        migrated = self.manager(device=DEVICE_A)
        self.assertTrue(migrated.device_migrated)
        self.assertEqual(migrated.status()["state"], "ativado")
        copied = self.manager(device=DEVICE_B)
        self.assertEqual(copied.status()["state"], "dispositivo")

    def test_tampered_and_expired_states_still_lock(self):
        self.manager(install_code=EXAMPLE_INSTALL)
        self.now[0] += timedelta(days=8)
        self.assertEqual(self.manager().status()["state"], "vencido")
        path = os.path.join(self.tmp.name, "licenca.json")
        with open(path, encoding="utf-8") as handle:
            state = json.load(handle)
        state["trial_start"] = self.now[0].isoformat(timespec="seconds")
        text = json.dumps(state)  # sem refazer o selo
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        self.registry.value = text
        tampered = self.manager()
        self.assertEqual(tampered.status()["state"], "adulterado")
        self.assertTrue(tampered.locked)


class LoginSecurityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = [datetime(2026, 12, 23, 10, 0, 0)]
        self.db = Database(os.path.join(self.tmp.name, "sistema.db"),
                           now_fn=lambda: self.now[0])
        self.addCleanup(self.db.close)
        self.admin = self.db.create_first_admin(
            "Admin", "admin", ADMIN_PASSWORD, ADMIN_PASSWORD)

    def test_repeated_failures_lock_temporarily_and_persist(self):
        for _ in range(5):
            with self.assertRaises(ValidationError):
                self.db.authenticate("admin", "senha-errada-2026")
        # Nem a senha certa entra durante o bloqueio.
        with self.assertRaises(ValidationError) as ctx:
            self.db.authenticate("admin", ADMIN_PASSWORD)
        self.assertIn("Muitas tentativas", str(ctx.exception))
        # Bloqueio sobrevive a reabrir o banco.
        self.db.close()
        self.db = Database(os.path.join(self.tmp.name, "sistema.db"),
                           now_fn=lambda: self.now[0])
        self.addCleanup(self.db.close)
        with self.assertRaises(ValidationError):
            self.db.authenticate("admin", ADMIN_PASSWORD)
        self.now[0] += timedelta(minutes=16)
        self.assertEqual(
            self.db.authenticate("admin", ADMIN_PASSWORD)["id"],
            self.admin["id"])
        # Sucesso zerou: uma falha nova não bloqueia de imediato.
        with self.assertRaises(ValidationError):
            self.db.authenticate("admin", "senha-errada-2026")
        self.assertTrue(self.db.authenticate("admin", ADMIN_PASSWORD))

    def test_unknown_user_uses_dummy_hash_verification(self):
        seen = []
        real_verify = database_module.verify_password

        def spy(password, stored):
            seen.append(stored)
            return real_verify(password, stored)

        with mock.patch.object(database_module, "verify_password", spy):
            with self.assertRaises(ValidationError):
                self.db.authenticate("ninguem", "qualquer-senha-2026")
        self.assertEqual(seen, [database_module._DUMMY_PASSWORD_HASH])

    def test_new_password_policy_and_old_password_still_works(self):
        for weak in ("curta-123", "1234567890", "senha12345",
                     "aaaaaaaaaa", "admin"):
            with self.subTest(weak=weak):
                with self.assertRaises(ValidationError) as ctx:
                    self.db.create_user(
                        self.admin["id"], "Pessoa", "pessoa", weak, weak)
                self.assertEqual(ctx.exception.field, "password")
        # Usuário legado com senha fraca antiga continua entrando.
        self.db.conn.execute(
            "INSERT INTO users (name, username, username_norm,"
            " password_hash, role, active) VALUES (?, ?, ?, ?,"
            " 'usuario', 1)",
            ("Legado", "legado", "legado", hash_password("123456")))
        self.db.conn.commit()
        self.assertTrue(self.db.authenticate("legado", "123456"))

    def test_disabled_user_and_session_revalidation(self):
        user = self.db.create_user(
            self.admin["id"], "Maria", "maria",
            "maria-oficina-2026", "maria-oficina-2026")
        session = self.db.authenticate("maria", "maria-oficina-2026")
        self.assertIsNotNone(self.db.validate_session(
            session["id"], session["session_version"]))
        # Troca de senha invalida a sessão aberta (admin logado, 3R).
        self.db.authenticate("admin", ADMIN_PASSWORD)
        self.db.reset_user_password(
            self.admin["id"], user["id"],
            "maria-nova-senha-2026", "maria-nova-senha-2026")
        self.assertIsNone(self.db.validate_session(
            session["id"], session["session_version"]))
        session = self.db.authenticate("maria", "maria-nova-senha-2026")
        # Desativação invalida a sessão e barra novo login.
        self.db.authenticate("admin", ADMIN_PASSWORD)
        self.db.set_user_active(self.admin["id"], user["id"], False)
        self.assertIsNone(self.db.validate_session(
            session["id"], session["session_version"]))
        with self.assertRaises(ValidationError) as ctx:
            self.db.authenticate("maria", "maria-nova-senha-2026")
        self.assertIn("desativado", str(ctx.exception))
        # Logout/troca: ator limpo não executa operação administrativa.
        self.db.set_actor(None)
        with self.assertRaises(ValidationError):
            self.db.backup_to(os.path.join(self.tmp.name, "x.db"))


class AuditAndLgpdTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Database(os.path.join(self.tmp.name, "sistema.db"))
        self.addCleanup(self.db.close)
        self.admin = self.db.create_first_admin(
            "Admin", "admin", ADMIN_PASSWORD, ADMIN_PASSWORD)
        self.db.authenticate("admin", ADMIN_PASSWORD)
        self.client = self.db.create_client(
            "Cliente Real", phone="(11) 98765-4321",
            email="cliente@exemplo.com", document="123.456.789-09",
            address="Rua A, 100", notes="observação pessoal")
        self.vehicle = self.db.create_vehicle(
            self.client, "ABC-1234", "Fiat", "Uno", 2020, "Prata", 50000)

    def test_audit_chain_integrity_and_sanitization(self):
        self.db._audit(
            "teste_sanitizacao", "clients", self.client,
            "senha=segredo123 token abc cliente@exemplo.com "
            "(11) 98765-4321 123.456.789-09")
        self.db.conn.commit()
        self.assertTrue(self.db.verify_audit_log()["ok"])
        detail = self.db.conn.execute(
            "SELECT detail FROM audit_log ORDER BY id DESC LIMIT 1"
        ).fetchone()[0]
        for leaked in ("segredo123", "cliente@exemplo.com",
                       "98765-4321", "123.456.789-09"):
            self.assertNotIn(leaked, detail)
        # Adulterar um registro do meio quebra a cadeia.
        self.db.conn.execute(
            "UPDATE audit_log SET detail='adulterado' WHERE id=1")
        self.db.conn.commit()
        result = self.db.verify_audit_log()
        self.assertFalse(result["ok"])
        self.assertEqual(result["broken_id"], 1)

    def test_export_and_anonymize_client(self):
        order = self.db.create_service_order(
            self.client, self.vehicle, problem="barulho pessoal")
        service = self.db.list_services()[0]
        self.db.add_os_item(order, "servico", service["id"],
                            service["name"], 1, service["price_cents"])
        data = self.db.export_client_data(self.client)
        self.assertEqual(data["client"]["name"], "Cliente Real")
        self.assertEqual(data["vehicles"][0]["plate"], "ABC-1234")
        self.assertEqual(len(data["service_orders"]), 1)
        dumped = json.dumps(data)
        self.assertNotIn("password_hash", dumped)
        self.assertNotIn("activation_code", dumped)

        anonymized = self.db.anonymize_client(self.client)
        self.assertTrue(anonymized["name"].startswith(
            "Cliente anonimizado"))
        self.assertEqual(anonymized["phone"], "")
        self.assertEqual(anonymized["document"], "")
        vehicle = self.db.list_vehicles(self.client)[0]
        self.assertTrue(vehicle["plate"].startswith("ANON-"))
        # Histórico financeiro/operacional preservado.
        history = self.db.client_history(self.client)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["total_cents"],
                         service["price_cents"])
        actions = [row["action"] for row in self.db.audit_log_entries()]
        self.assertIn("exportar_dados_cliente", actions)
        self.assertIn("anonimizar_cliente", actions)
        self.assertTrue(self.db.verify_audit_log()["ok"])

    def test_common_user_cannot_export_anonymize_or_read_audit(self):
        user = self.db.create_user(
            self.admin["id"], "Maria", "maria",
            "maria-oficina-2026", "maria-oficina-2026")
        self.db.authenticate("maria", "maria-oficina-2026")
        self.assertEqual(self.db.actor_id, user["id"])
        for action in (
                lambda: self.db.export_client_data(self.client),
                lambda: self.db.anonymize_client(self.client),
                lambda: self.db.audit_log_entries()):
            with self.assertRaises(ValidationError):
                action()


class PackageSafetyTest(unittest.TestCase):
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def test_no_private_key_or_generator_in_distributable_tree(self):
        forbidden_names = ("chave-privada", "chave_privada",
                           "private-key", "private_key", "gerador",
                           "licenca.json", "registro-ativacoes")
        markers = (b"-----" b"BEGIN", b"PRIVATE" b" KEY-----",
                   b"def generate_" b"activation_code",
                   b"def load_" b"seed")
        checked = 0
        for base in ("c4_auto_center", "installer"):
            for folder, _dirs, files in os.walk(
                    os.path.join(self.ROOT, base)):
                if "__pycache__" in folder:
                    continue
                for name in files:
                    lowered = name.casefold()
                    self.assertFalse(
                        any(part in lowered for part in forbidden_names),
                        f"arquivo proibido distribuível: {name}")
                    if lowered.endswith((".py", ".md", ".txt", ".bat",
                                         ".nsi")):
                        with open(os.path.join(folder, name), "rb") as fh:
                            content = fh.read()
                        for marker in markers:
                            self.assertNotIn(
                                marker, content,
                                f"marcador proibido em {name}")
                        checked += 1
        self.assertGreater(checked, 10)

    def test_installer_staging_scan_rejects_disguised_key(self):
        sys.path.insert(0, os.path.join(self.ROOT, "installer"))
        import build_installer
        with tempfile.TemporaryDirectory() as tmp:
            disguised = os.path.join(tmp, "c4_auto_center")
            os.makedirs(disguised)
            with open(os.path.join(disguised, "dados.py"), "wb") as fh:
                fh.write(b"# -----BEGIN " + b"PRIVATE KEY-----\n")
            with self.assertRaises(SystemExit):
                build_installer.assert_customer_safe_tree(
                    build_installer.Path(tmp))

    def test_updater_rejects_generator_and_key_paths(self):
        for path in ("c4_auto_center/gerador.py",
                     "c4_auto_center/chave-privada.txt",
                     "assets/licenca.json",
                     "c4_auto_center/registro-ativacoes.py",
                     "c4_auto_center/.env.py"):
            self.assertFalse(_path_allowed(path), path)
        self.assertTrue(_path_allowed("c4_auto_center/license.py"))


if __name__ == "__main__":
    unittest.main()
