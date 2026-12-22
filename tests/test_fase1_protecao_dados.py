"""Fase 1 — proteção dos dados (auditoria pré-comercial C1 e A1).

C1: nenhum backup inválido substitui o banco atual e falha durante a
restauração recupera a base anterior.
A1: operação composta conclui integralmente ou reverte integralmente;
repetir depois da falha não duplica OS, cobrança nem movimentação.

A falha no meio da operação é simulada com gatilho do próprio SQLite
(RAISE(ABORT)) na última gravação de cada operação: é o erro que o
banco devolveria numa falha real entre gravações.
"""
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from c4_auto_center.database import Database
from c4_auto_center.utils import ValidationError


class Fase1Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "oficina.db")
        self.db = Database(self.db_path)
        self.client = self.db.create_client("Marcos Silva", "(11) 97654-3210")
        self.vehicle = self.db.create_vehicle(
            self.client, "ABC-1234", "Volkswagen", "Gol", 2018, "Branco", 91300)
        self.service = self.db.list_services()[0]
        self.part = self.db.create_part(
            "Pastilha de freio", "PF-101", 8990, 14990, 8, 2)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    # ---------- utilidades ----------
    def assert_database_healthy(self, db=None):
        db = db or self.db
        self.assertEqual(
            db.conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(
            db.conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(
            db.conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertFalse(db.conn.in_transaction)

    def count(self, table, where="", params=()):
        return self.db.conn.execute(
            f"SELECT COUNT(*) FROM {table} {where}", params).fetchone()[0]

    def fail_with_trigger(self, name, ddl):
        self.db.conn.execute(
            f"CREATE TRIGGER {name} {ddl} "
            "BEGIN SELECT RAISE(ABORT, 'falha simulada'); END")
        self.db.conn.commit()

    def drop_trigger(self, name):
        self.db.conn.execute(f"DROP TRIGGER {name}")
        self.db.conn.commit()

    def client_names(self):
        return [c["name"] for c in self.db.list_clients()]


class TestRestoreSeguro(Fase1Base):
    def make_backup(self, name="backup.db"):
        path = os.path.join(self.tmp.name, name)
        self.db.backup_to(path)
        return path

    def safety_backups(self):
        return sorted(
            f for f in os.listdir(self.tmp.name)
            if "antes-da-restauracao" in f and f.endswith(".db"))

    def test_backup_valido_restaura_e_preserva_copia_de_seguranca(self):
        backup = self.make_backup()
        self.db.create_client("Cliente Temporário")
        safety = self.db.restore_from(backup)
        self.assertEqual(self.client_names(), ["Marcos Silva"])
        self.assertTrue(os.path.isfile(safety))
        self.assertIn(safety, [os.path.join(self.tmp.name, f)
                               for f in self.safety_backups()])
        # A cópia de segurança guarda a base de antes da restauração.
        check = Database(safety)
        try:
            self.assertEqual(
                sorted(c["name"] for c in check.list_clients()),
                ["Cliente Temporário", "Marcos Silva"])
        finally:
            check.close()
        self.assert_database_healthy()

    def test_backup_corrompido_nao_toca_na_base_atual(self):
        for name, content in (
                ("lixo.db", b"isto nao e um banco sqlite" * 10),
                ("vazio.db", b"")):
            path = os.path.join(self.tmp.name, name)
            with open(path, "wb") as fh:
                fh.write(content)
            with self.assertRaises(ValidationError):
                self.db.restore_from(path)
            self.assertEqual(self.client_names(), ["Marcos Silva"])
            self.assert_database_healthy()
        # Backup truncado de um backup de verdade.
        backup = self.make_backup()
        with open(backup, "r+b") as fh:
            fh.truncate(os.path.getsize(backup) // 2)
        with self.assertRaises(ValidationError):
            self.db.restore_from(backup)
        self.assertEqual(self.client_names(), ["Marcos Silva"])
        self.assert_database_healthy()

    def test_backup_com_tabelas_ausentes_e_rejeitado(self):
        path = os.path.join(self.tmp.name, "incompleto.db")
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE clients (id INTEGER PRIMARY KEY, name TEXT)")
        conn.commit()
        conn.close()
        with self.assertRaises(ValidationError):
            self.db.restore_from(path)
        self.assertEqual(self.client_names(), ["Marcos Silva"])
        self.assert_database_healthy()

    def test_backup_com_estrutura_incompativel_e_rejeitado(self):
        # Reproduz a sondagem da auditoria: as 4 tabelas antigas existem,
        # mas com schema errado. Antes, isso destruía a base atual.
        path = os.path.join(self.tmp.name, "falso.db")
        conn = sqlite3.connect(path)
        for table in ("clients", "vehicles", "service_orders", "settings"):
            conn.execute(f"CREATE TABLE {table} (x TEXT)")
        conn.commit()
        conn.close()
        with self.assertRaises(ValidationError):
            self.db.restore_from(path)
        self.assertEqual(self.client_names(), ["Marcos Silva"])
        self.assert_database_healthy()

    def test_backup_com_registro_orfao_e_rejeitado(self):
        backup = self.make_backup()
        conn = sqlite3.connect(backup)
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute(
            "INSERT INTO vehicles (client_id, plate) VALUES (999, 'ZZZ9Z99')")
        conn.commit()
        conn.close()
        with self.assertRaises(ValidationError):
            self.db.restore_from(backup)
        self.assertEqual(self.client_names(), ["Marcos Silva"])
        self.assertEqual(len(self.db.list_vehicles()), 1)
        self.assert_database_healthy()

    def test_backup_antigo_sem_usuarios_continua_restauravel(self):
        backup = self.make_backup()
        conn = sqlite3.connect(backup)
        conn.execute("DROP TABLE users")
        conn.commit()
        conn.close()
        self.db.create_client("Cliente Temporário")
        self.db.restore_from(backup)
        self.assertEqual(self.client_names(), ["Marcos Silva"])
        self.assertFalse(self.db.has_users())
        admin = self.db.create_first_admin(
            "Elizeu", "elizeu", "senha-admin", "senha-admin")
        self.assertEqual(admin["role"], "admin")
        self.assert_database_healthy()

    def test_falha_na_troca_do_arquivo_mantem_base_atual(self):
        backup = self.make_backup()
        self.db.create_client("Cliente Temporário")
        real_replace = os.replace
        calls = {"n": 0}

        def failing_replace(src, dst):
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError("falha simulada na troca")
            return real_replace(src, dst)

        with mock.patch("c4_auto_center.database.os.replace",
                        side_effect=failing_replace):
            with self.assertRaises(ValidationError):
                self.db.restore_from(backup)
        self.assertEqual(
            sorted(self.client_names()),
            ["Cliente Temporário", "Marcos Silva"])
        self.assert_database_healthy()
        # Base continua utilizável depois da falha.
        self.db.create_client("Depois da Falha")
        self.assertIn("Depois da Falha", self.client_names())

    def test_falha_depois_da_troca_recupera_base_anterior(self):
        backup = self.make_backup()
        self.db.create_client("Cliente Temporário")
        original_init = Database._init_schema
        calls = {"n": 0}

        def failing_init(db_self):
            calls["n"] += 1
            if calls["n"] == 2:  # 1 = cópia preparada, 2 = reabertura
                raise sqlite3.DatabaseError("falha simulada ao reabrir")
            return original_init(db_self)

        with mock.patch.object(Database, "_init_schema", failing_init):
            with self.assertRaises(ValidationError):
                self.db.restore_from(backup)
        self.assertEqual(
            sorted(self.client_names()),
            ["Cliente Temporário", "Marcos Silva"])
        self.assertTrue(self.safety_backups())
        self.assert_database_healthy()

    def test_restaurar_o_proprio_banco_e_recusado(self):
        with self.assertRaises(ValidationError):
            self.db.restore_from(self.db_path)
        self.assertEqual(self.client_names(), ["Marcos Silva"])
        self.assert_database_healthy()


class TestTransacoesAtomicas(Fase1Base):
    def test_falha_na_aprovacao_do_orcamento_nao_duplica_os(self):
        quote = self.db.create_quote(self.client, self.vehicle)
        self.db.add_quote_item(quote, self.service["name"], 1,
                               self.service["price_cents"], self.service["id"])
        self.fail_with_trigger(
            "falha_aprovar",
            "BEFORE UPDATE OF status ON quotes WHEN NEW.status='aprovado'")
        with self.assertRaises(sqlite3.Error):
            self.db.approve_quote(quote)
        self.assertEqual(self.count("service_orders"), 0)
        self.assertEqual(self.count("os_items"), 0)
        self.assertIsNone(self.db.get_quote(quote)["service_order_id"])
        self.assert_database_healthy()
        self.drop_trigger("falha_aprovar")
        os_id = self.db.approve_quote(quote)
        self.assertEqual(self.db.approve_quote(quote), os_id)
        self.assertEqual(self.count("service_orders"), 1)
        self.assert_database_healthy()

    def test_falha_no_checkin_nao_duplica_os(self):
        appt = self.db.create_appointment(
            self.client, self.vehicle, self.service["id"],
            "2026-12-23", "09:00", 60, "Carlos")
        self.fail_with_trigger(
            "falha_checkin",
            "BEFORE UPDATE ON appointments WHEN NEW.status='checkin'")
        with self.assertRaises(sqlite3.Error):
            self.db.checkin_appointment(appt)
        self.assertEqual(self.count("service_orders"), 0)
        self.assertEqual(self.count("os_items"), 0)
        row = self.db._one("SELECT * FROM appointments WHERE id=?", (appt,))
        self.assertEqual(row["status"], "agendado")
        self.assertIsNone(row["service_order_id"])
        self.assert_database_healthy()
        self.drop_trigger("falha_checkin")
        os_id = self.db.checkin_appointment(appt)
        self.assertEqual(self.db.checkin_appointment(appt), os_id)
        self.assertEqual(self.count("service_orders"), 1)
        self.assert_database_healthy()

    def test_falha_na_entrega_nao_duplica_cobranca(self):
        os_id = self.db.create_service_order(self.client, self.vehicle)
        self.db.add_os_item(os_id, "servico", self.service["id"],
                            self.service["name"], 1,
                            self.service["price_cents"])
        self.db.move_service_order(os_id, "pronto")
        self.fail_with_trigger(
            "falha_entregar",
            "BEFORE UPDATE OF status ON service_orders"
            " WHEN NEW.status='entregue'")
        with self.assertRaises(sqlite3.Error):
            self.db.deliver_service_order(os_id)
        self.assertEqual(self.count("receivables"), 0)
        self.assertEqual(self.db.get_service_order(os_id)["status"], "pronto")
        self.assert_database_healthy()
        self.drop_trigger("falha_entregar")
        receivable = self.db.deliver_service_order(os_id)
        self.assertEqual(self.db.deliver_service_order(os_id), receivable)
        self.assertEqual(self.count("receivables"), 1)
        self.assert_database_healthy()

    def test_falha_na_baixa_de_peca_nao_vaza_estoque(self):
        os_id = self.db.create_service_order(self.client, self.vehicle)
        self.fail_with_trigger(
            "falha_item", "BEFORE INSERT ON os_items")
        with self.assertRaises(sqlite3.Error):
            self.db.add_os_item(os_id, "peca", self.part,
                                "Pastilha de freio", 2, 14990)
        self.assertEqual(self.db.get_part(self.part)["stock"], 8)
        self.assertEqual(self.count("os_items"), 0)
        self.assert_database_healthy()
        self.drop_trigger("falha_item")
        item = self.db.add_os_item(os_id, "peca", self.part,
                                   "Pastilha de freio", 2, 14990)
        self.assertEqual(self.db.get_part(self.part)["stock"], 6)
        # Falha ao remover: estoque não volta sem o item sair.
        self.fail_with_trigger(
            "falha_remover", "BEFORE DELETE ON os_items")
        with self.assertRaises(sqlite3.Error):
            self.db.remove_os_item(item)
        self.assertEqual(self.db.get_part(self.part)["stock"], 6)
        self.assertEqual(self.count("os_items"), 1)
        self.assert_database_healthy()
        self.drop_trigger("falha_remover")
        self.db.remove_os_item(item)
        self.assertEqual(self.db.get_part(self.part)["stock"], 8)
        self.assertEqual(self.count("os_items"), 0)
        self.assert_database_healthy()

    def test_falha_na_exclusao_de_cliente_mantem_cliente_e_veiculo(self):
        outro = self.db.create_client("Cliente Sem Movimento")
        self.db.create_vehicle(outro, "XYZ9K87", "Honda", "Civic", 2020)
        self.fail_with_trigger(
            "falha_excluir", "BEFORE DELETE ON clients")
        with self.assertRaises(sqlite3.Error):
            self.db.delete_client(outro)
        self.assertIn("Cliente Sem Movimento", self.client_names())
        self.assertEqual(len(self.db.list_vehicles(outro)), 1)
        self.assert_database_healthy()
        self.drop_trigger("falha_excluir")
        self.db.delete_client(outro)
        self.assertNotIn("Cliente Sem Movimento", self.client_names())
        self.assertEqual(self.db.list_vehicles(outro), [])
        self.assert_database_healthy()

    def test_falha_no_comecar_do_zero_mantem_base_e_fk_ligadas(self):
        os_id = self.db.create_service_order(self.client, self.vehicle)
        self.db.add_os_item(os_id, "peca", self.part,
                            "Pastilha de freio", 1, 14990)
        self.fail_with_trigger(
            "falha_zerar", "BEFORE DELETE ON clients")
        with self.assertRaises(sqlite3.Error):
            self.db.reset_data()
        # Nada foi apagado pela metade e as FK voltaram ligadas.
        self.assertEqual(self.client_names(), ["Marcos Silva"])
        self.assertEqual(len(self.db.list_vehicles()), 1)
        self.assertEqual(self.count("service_orders"), 1)
        self.assertEqual(self.count("os_items"), 1)
        self.assertEqual(self.db.get_part(self.part)["stock"], 7)
        self.assert_database_healthy()
        self.drop_trigger("falha_zerar")
        self.db.reset_data()
        self.assertEqual(self.client_names(), [])
        self.assertEqual(self.count("service_orders"), 0)
        self.assert_database_healthy()


if __name__ == "__main__":
    unittest.main()
