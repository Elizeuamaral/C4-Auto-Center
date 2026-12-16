"""Testes da trava de venda (v0.4.0): teste de 7 dias e ativação.

O código de ativação de exemplo abaixo foi gerado pelo gerador do vendedor
para uma instalação fictícia (C4-TEST-EX24 / "Oficina Exemplo"); ele só
funciona para esse código de instalação e serve para provar, sem a chave
privada, que o sistema aceita códigos assinados de verdade.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from c4_auto_center.database import Database, default_db_path, demo_db_path
from c4_auto_center.license import LicenseManager, verify_activation_code
from c4_auto_center.utils import ValidationError

EXAMPLE_INSTALL = "C4-TEST-EX24"
EXAMPLE_CODE = (
    "C4AT-IM2E-CMMJ-EEJF-OGSP-MZUW-G2LO-MEQE-K6DF-NVYG-Y33M-CCDK-JE2T-"
    "MNQ3-2HSD-2U6X-SVLF-DKVA-6PKM-SV77-VHPB-QXDW-P4BP-2DIM-D3OG-Y36R-"
    "3HGA-X22M-FIFG-V6I7-IZMA-6X5P-MQBQ-MXGF-JAL4-BTZQ-W")


class FakeRegistry:
    def __init__(self):
        self.value = None

    def read(self):
        return self.value

    def write(self, text):
        self.value = text


class LicenseTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = [datetime(2026, 12, 15, 10, 0, 0)]
        self.registry = FakeRegistry()

    def manager(self, db=None, install_code=None):
        return LicenseManager(
            self.tmp.name, db=db, registry=self.registry,
            now_fn=lambda: self.now[0], install_code=install_code)

    def advance(self, days):
        self.now[0] += timedelta(days=days)


class TestActivationCode(unittest.TestCase):
    def test_example_code_is_accepted(self):
        self.assertEqual(
            verify_activation_code(EXAMPLE_CODE, EXAMPLE_INSTALL),
            "Oficina Exemplo")

    def test_accepts_lowercase_spaces_and_no_hyphens(self):
        messy = EXAMPLE_CODE.lower().replace("-", " ")
        self.assertEqual(
            verify_activation_code(messy, "c4 test ex24"), "Oficina Exemplo")

    def test_code_for_other_installation_is_refused(self):
        with self.assertRaises(ValidationError) as ctx:
            verify_activation_code(EXAMPLE_CODE, "C4-ABCD-EFGH")
        self.assertIn("outra instalação", str(ctx.exception))

    def test_tampered_code_is_refused(self):
        tampered = EXAMPLE_CODE[:-4] + "AAAA"
        with self.assertRaises(ValidationError):
            verify_activation_code(tampered, EXAMPLE_INSTALL)
        with self.assertRaises(ValidationError):
            verify_activation_code("C4AT-XXXX", EXAMPLE_INSTALL)
        with self.assertRaises(ValidationError):
            verify_activation_code("", EXAMPLE_INSTALL)


class TestTrial(LicenseTestCase):
    def test_trial_starts_on_first_open_with_7_days(self):
        manager = self.manager()
        status = manager.status()
        self.assertTrue(manager.first_run)
        self.assertEqual(status["state"], "teste")
        self.assertEqual(status["days_remaining"], 7)
        self.assertTrue(status["install_code"].startswith("C4-"))
        self.assertFalse(manager.locked)

    def test_days_remaining_and_expiry_on_day_8(self):
        self.manager()
        self.advance(3)
        self.assertEqual(self.manager().status()["days_remaining"], 4)
        self.advance(3)
        self.assertEqual(self.manager().status()["days_remaining"], 1)
        self.advance(1)  # completou 7 dias
        manager = self.manager()
        self.assertEqual(manager.status()["state"], "vencido")
        self.assertTrue(manager.locked)
        self.advance(5)
        self.assertTrue(self.manager().locked)

    def test_activate_on_day_1_never_locks(self):
        manager = self.manager(install_code=EXAMPLE_INSTALL)
        workshop = manager.activate(EXAMPLE_CODE)
        self.assertEqual(workshop, "Oficina Exemplo")
        self.advance(365)
        reopened = self.manager()
        self.assertEqual(reopened.status()["state"], "ativado")
        self.assertEqual(reopened.status()["workshop"], "Oficina Exemplo")
        self.assertFalse(reopened.locked)

    def test_activate_after_expiry_unlocks_and_keeps_install(self):
        self.manager(install_code=EXAMPLE_INSTALL)
        self.advance(10)
        manager = self.manager()
        self.assertTrue(manager.locked)
        manager.activate(EXAMPLE_CODE)
        self.assertFalse(manager.locked)
        self.assertEqual(manager.install_code, EXAMPLE_INSTALL)

    def test_wrong_code_does_not_activate(self):
        manager = self.manager()  # instalação aleatória, diferente do exemplo
        with self.assertRaises(ValidationError):
            manager.activate(EXAMPLE_CODE)
        self.assertEqual(manager.status()["state"], "teste")

    def test_clock_moved_back_locks_until_fixed(self):
        self.manager()
        self.advance(3)
        self.manager()  # registra last_seen no dia 3
        self.advance(-2)  # relógio voltou para trás
        manager = self.manager()
        self.assertEqual(manager.status()["state"], "relogio")
        self.assertTrue(manager.locked)
        self.advance(2)  # relógio corrigido
        manager = self.manager()
        self.assertEqual(manager.status()["state"], "teste")
        self.assertFalse(manager.locked)

    def test_clock_back_after_expiry_does_not_unlock(self):
        self.manager()
        self.advance(9)
        self.assertTrue(self.manager().locked)
        self.advance(-8)  # tenta voltar para dentro do teste
        self.assertTrue(self.manager().locked)


class TestMirrors(LicenseTestCase):
    def make_db(self):
        return Database(os.path.join(self.tmp.name, "c4_auto_center.db"))

    def test_deleting_database_does_not_restart_trial(self):
        db = self.make_db()
        first = self.manager(db=db)
        install = first.install_code
        db.close()
        os.remove(os.path.join(self.tmp.name, "c4_auto_center.db"))
        self.advance(2)
        db2 = self.make_db()
        manager = self.manager(db=db2)
        self.assertEqual(manager.install_code, install)
        self.assertEqual(manager.status()["days_remaining"], 5)
        db2.close()

    def test_deleting_license_file_restores_from_database_mirror(self):
        db = self.make_db()
        first = self.manager(db=db, install_code=EXAMPLE_INSTALL)
        first.activate(EXAMPLE_CODE)
        os.remove(os.path.join(self.tmp.name, "licenca.json"))
        self.registry.value = None
        manager = self.manager(db=db)
        self.assertEqual(manager.status()["state"], "ativado")
        db.close()

    def test_deleting_file_and_database_restores_from_registry(self):
        db = self.make_db()
        first = self.manager(db=db)
        install = first.install_code
        db.close()
        os.remove(os.path.join(self.tmp.name, "licenca.json"))
        os.remove(os.path.join(self.tmp.name, "c4_auto_center.db"))
        self.advance(6)
        manager = self.manager()
        self.assertEqual(manager.install_code, install)
        self.assertEqual(manager.status()["days_remaining"], 1)

    def test_manual_edit_of_all_mirrors_locks_until_activation(self):
        db = self.make_db()
        self.manager(db=db, install_code=EXAMPLE_INSTALL)
        # Edita a data de início em todos os espelhos (tentativa de burla).
        path = os.path.join(self.tmp.name, "licenca.json")
        with open(path, encoding="utf-8") as handle:
            state = json.load(handle)
        state["trial_start"] = "2030-01-01T00:00:00"
        text = json.dumps(state)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        self.registry.value = text
        db.save_settings({"license_state_v1": text})
        manager = self.manager(db=db)
        self.assertEqual(manager.status()["state"], "adulterado")
        self.assertTrue(manager.locked)
        manager.activate(EXAMPLE_CODE)  # ativar continua possível
        self.assertFalse(manager.locked)
        db.close()


class TestResetAndDemo(LicenseTestCase):
    def test_reset_erases_data_and_keeps_license_and_workshop(self):
        db = Database(os.path.join(self.tmp.name, "c4_auto_center.db"))
        manager = self.manager(db=db, install_code=EXAMPLE_INSTALL)
        manager.activate(EXAMPLE_CODE)
        db.save_settings({"workshop_name": "Oficina Exemplo"})
        client = db.create_client("Cliente Teste")
        db.create_vehicle(client, "ABC-1234")
        db.create_part("Filtro", "FO-1", 1000, 2000, 5, 1)
        db.reset_data()
        self.assertEqual(db.list_clients(), [])
        self.assertEqual(db.list_parts(), [])
        self.assertEqual(len(db.list_services()), 10)  # catálogo padrão
        self.assertEqual(db.get_settings()["workshop_name"], "Oficina Exemplo")
        reopened = self.manager(db=db)
        self.assertEqual(reopened.status()["state"], "ativado")
        db.close()

    def test_reset_during_trial_does_not_restart_trial(self):
        db = Database(os.path.join(self.tmp.name, "c4_auto_center.db"))
        self.manager(db=db)
        self.advance(5)
        db.create_client("Cliente Teste")
        db.reset_data()
        manager = self.manager(db=db)
        self.assertEqual(manager.status()["days_remaining"], 2)
        db.close()

    def test_demo_database_is_separate_from_real(self):
        env = {"HOME": self.tmp.name, "USERPROFILE": self.tmp.name,
               "APPDATA": self.tmp.name}
        with mock.patch.dict(os.environ, env):
            self.assertNotEqual(default_db_path(), demo_db_path())
            demo = Database(demo_db_path())
            self.assertTrue(demo.seed_demo())
            self.assertGreater(len(demo.list_clients()), 0)
            real = Database(default_db_path())
            self.assertEqual(real.list_clients(), [])
            demo.close()
            real.close()


@unittest.skipUnless(os.environ.get("C4_GERADOR_DIR"),
                     "gerador do vendedor não está neste pacote")
class TestGeneratorCrossCheck(unittest.TestCase):
    def test_generator_code_is_accepted_by_app(self):
        gerador_dir = os.environ["C4_GERADOR_DIR"]
        sys.path.insert(0, gerador_dir)
        import gerador
        seed = gerador.load_seed(os.path.join(gerador_dir, "chave-privada.txt"))
        code = gerador.generate_activation_code(
            seed, "C4-WXYZ-2345", "Oficina do Teste Cruzado")
        self.assertEqual(
            verify_activation_code(code, "C4-WXYZ-2345"),
            "Oficina do Teste Cruzado")


if __name__ == "__main__":
    unittest.main()
