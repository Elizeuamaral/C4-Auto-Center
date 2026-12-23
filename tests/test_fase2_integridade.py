"""Testes da Fase 2: integridade operacional (A2, A3, A8, financeiro,
agenda e exclusões)."""
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from c4_auto_center.database import Database, format_qty  # noqa: E402
from c4_auto_center.utils import ValidationError, parse_qty  # noqa: E402


class Fase2Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(os.path.join(self.tmp.name, "sistema.db"))
        self.client = self.db.create_client("Cliente Teste")
        self.vehicle = self.db.create_vehicle(self.client, "ABC-1234")
        self.service = self.db.list_services()[0]

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def make_os(self, total_cents=10000):
        os_id = self.db.create_service_order(self.client, self.vehicle)
        self.db.add_os_item(os_id, "servico", self.service["id"],
                            self.service["name"], 1, total_cents)
        return os_id

    def deliver(self, os_id):
        for _ in range(3):
            self.db.advance_service_order(os_id)
        return self.db.deliver_service_order(os_id)

    # ---------- A2 estoque fracionado ----------
    def test_fractional_stock_lifecycle(self):
        part = self.db.create_part("Óleo a granel", "OL-1", 1000, 2500,
                                   stock=2.5, min_stock=0.5)
        os_id = self.db.create_service_order(self.client, self.vehicle)
        item = self.db.add_os_item(os_id, "peca", part, "Óleo", 0.5, 2500)
        self.assertEqual(self.db.get_part(part)["stock"], 2.0)
        self.db.add_os_item(os_id, "peca", part, "Óleo", 1.25, 2500)
        self.assertEqual(self.db.get_part(part)["stock"], 0.75)
        with self.assertRaises(ValidationError):
            self.db.add_os_item(os_id, "peca", part, "Óleo", 1, 2500)
        self.db.remove_os_item(item)  # devolve exatamente 0,5
        self.assertEqual(self.db.get_part(part)["stock"], 1.25)
        self.db.adjust_stock(part, 3.75, "entrada")
        self.assertEqual(self.db.get_part(part)["stock"], 5.0)
        moves = self.db.stock_movements(part)
        self.assertEqual([m["delta"] for m in moves],
                         [2.5, -0.5, -1.25, 0.5, 3.75])
        self.assertEqual(moves[-1]["balance_after"], 5.0)
        self.assertEqual(format_qty(1.5), "1,5")
        self.assertEqual(format_qty(2.0), "2")

    def test_fractional_audit_probe_no_longer_leaks(self):
        part = self.db.create_part("Peça", "P-1", 100, 200, stock=1)
        os_id = self.db.create_service_order(self.client, self.vehicle)
        self.db.add_os_item(os_id, "peca", part, "Peça", 0.5, 200)
        self.db.add_os_item(os_id, "peca", part, "Peça", 0.5, 200)
        self.assertEqual(self.db.get_part(part)["stock"], 0)
        with self.assertRaises(ValidationError):
            self.db.add_os_item(os_id, "peca", part, "Peça", 0.5, 200)

    def test_invalid_quantities_and_values(self):
        os_id = self.make_os()
        for bad in (0, -1, float("inf"), float("nan"), "abc"):
            with self.assertRaises(ValidationError):
                self.db.add_os_item(os_id, "servico", None, "X", bad, 100)
        with self.assertRaises(ValidationError):
            self.db.add_os_item(os_id, "servico", None, "X", 1, -5000)
        with self.assertRaises(ValidationError):
            parse_qty("inf")
        with self.assertRaises(ValidationError):
            self.db.update_service_order(os_id, discount_cents=999999)

    # ---------- A3 documentos concluídos ----------
    def test_delivered_os_immutable_and_reopen(self):
        self.db.create_first_admin("Admin", "admin", "oficina-2026",
                                   "oficina-2026")
        os_id = self.make_os(10000)
        receivable = self.deliver(os_id)
        item = self.db.os_items(os_id)[0]
        with self.assertRaises(ValidationError):
            self.db.remove_os_item(item["id"])
        with self.assertRaises(ValidationError):
            self.db.update_service_order(os_id, discount_cents=5000)
        with self.assertRaises(ValidationError):
            self.db.add_os_item(os_id, "servico", None, "Extra", 1, 100)
        self.assertEqual(self.db.os_total(os_id), 10000)
        # Reabertura administrativa com motivo cancela a cobrança.
        self.db.reopen_service_order(os_id, "item lançado errado")
        self.assertEqual(self.db.get_service_order(os_id)["status"],
                         "pronto")
        rec = self.db.list_receivables()[0]
        self.assertEqual(rec["status"], "cancelado")
        self.db.remove_os_item(item["id"])
        self.assertEqual(self.db.os_total(os_id), 0)
        # Entregar de novo com total zero não gera conta nova.
        self.assertIsNone(self.db.deliver_service_order(os_id))
        self.assertEqual(len(self.db.list_receivables()), 1)

    def test_reopen_blocked_with_payment_until_reversed(self):
        self.db.create_first_admin("Admin", "admin", "oficina-2026",
                                   "oficina-2026")
        os_id = self.make_os(10000)
        receivable = self.deliver(os_id)
        payment = self.db.register_payment(receivable, "Pix",
                                           amount_cents=4000)
        with self.assertRaises(ValidationError):
            self.db.reopen_service_order(os_id, "correção")
        self.db.reverse_payment(payment, "lançado errado")
        self.db.reopen_service_order(os_id, "correção")
        self.assertEqual(self.db.get_service_order(os_id)["status"],
                         "pronto")

    def test_cancel_os_returns_stock(self):
        self.db.create_first_admin("Admin", "admin", "oficina-2026",
                                   "oficina-2026")
        part = self.db.create_part("Filtro", "F-1", 100, 200, stock=3)
        os_id = self.db.create_service_order(self.client, self.vehicle)
        self.db.add_os_item(os_id, "peca", part, "Filtro", 1.5, 200)
        self.assertEqual(self.db.get_part(part)["stock"], 1.5)
        self.db.cancel_service_order(os_id, "cliente desistiu")
        self.assertEqual(self.db.get_part(part)["stock"], 3)
        self.assertEqual(self.db.get_service_order(os_id)["status"],
                         "cancelada")
        self.db.cancel_service_order(os_id)  # idempotente
        self.assertEqual(self.db.get_part(part)["stock"], 3)

    def test_approved_quote_immutable(self):
        quote = self.db.create_quote(self.client, self.vehicle)
        item = self.db.add_quote_item(quote, "Serviço", 1, 10000,
                                      self.service["id"])
        os_id = self.db.approve_quote(quote)
        with self.assertRaises(ValidationError):
            self.db.add_quote_item(quote, "Extra", 1, 100)
        with self.assertRaises(ValidationError):
            self.db.remove_quote_item(item)
        with self.assertRaises(ValidationError):
            self.db.update_quote(quote, status="rascunho")
        with self.assertRaises(ValidationError):
            self.db.update_quote(quote, discount_cents=100)
        self.assertEqual(self.db.approve_quote(quote), os_id)

    def test_quote_approval_rules_and_reopen(self):
        self.db.create_first_admin("Admin", "admin", "oficina-2026",
                                   "oficina-2026")
        refused = self.db.create_quote(self.client, self.vehicle)
        self.db.add_quote_item(refused, "Serviço", 1, 10000)
        self.db.update_quote(refused, status="recusado")
        with self.assertRaises(ValidationError):
            self.db.approve_quote(refused)
        with self.assertRaises(ValidationError):
            self.db.update_quote(refused, status="aprovado")
        self.db.reopen_quote(refused, "cliente voltou")
        self.assertEqual(self.db.get_quote(refused)["status"], "rascunho")
        expired = self.db.create_quote(
            self.client, self.vehicle,
            valid_until=(date.today() - timedelta(days=1)).isoformat())
        self.db.add_quote_item(expired, "Serviço", 1, 10000)
        with self.assertRaises(ValidationError):
            self.db.approve_quote(expired)

    # ---------- financeiro ----------
    def test_partial_payment_settle_and_reverse(self):
        self.db.create_first_admin("Admin", "admin", "oficina-2026",
                                   "oficina-2026")
        os_id = self.make_os(10000)
        receivable = self.deliver(os_id)
        first = self.db.register_payment(receivable, "Pix",
                                         amount_cents=4000)
        rec = self.db.list_receivables("aberto")[0]
        self.assertEqual(rec["status"], "parcial")
        self.assertEqual(rec["paid_cents"], 4000)
        self.assertEqual(rec["balance_cents"], 6000)
        summary = self.db.financial_summary()
        self.assertEqual(summary["received_cents"], 4000)
        self.assertEqual(summary["open_cents"], 6000)
        with self.assertRaises(ValidationError):
            self.db.register_payment(receivable, "Pix",
                                     amount_cents=6001)
        with self.assertRaises(ValidationError):
            self.db.register_payment(
                receivable, "Pix",
                paid_date=(date.today() + timedelta(days=30)).isoformat(),
                amount_cents=1000)
        self.db.register_payment(receivable, "Dinheiro")  # quita saldo
        rec = self.db.list_receivables("pago")[0]
        self.assertEqual(rec["balance_cents"], 0)
        with self.assertRaises(ValidationError):
            self.db.register_payment(receivable, "Pix")
        self.db.reverse_payment(first, "duplicado")
        rec = self.db.list_receivables("aberto")[0]
        self.assertEqual(rec["status"], "parcial")
        self.assertEqual(rec["balance_cents"], 4000)
        with self.assertRaises(ValidationError):
            self.db.reverse_payment(first)  # já estornado
        self.assertEqual(
            self.db.financial_summary()["received_cents"], 6000)

    def test_zero_total_delivery_creates_no_receivable(self):
        os_id = self.db.create_service_order(self.client, self.vehicle)
        self.assertIsNone(self.deliver(os_id))
        self.assertEqual(self.db.list_receivables(), [])

    def test_legacy_paid_receivable_backfilled(self):
        path = os.path.join(self.tmp.name, "legado.db")
        old = Database(path)
        client = old.create_client("Antigo")
        os_id = old.create_service_order(client)
        old.conn.execute(
            "INSERT INTO receivables (os_id, description, amount_cents,"
            " due_date, paid_at, payment_method, status)"
            " VALUES (?, 'OS antiga', 5000, '2026-01-10', '2026-01-09',"
            " 'Pix', 'pago')", (os_id,))
        old.conn.execute("DELETE FROM payments")
        old.conn.commit()
        old.close()
        migrated = Database(path)
        try:
            rec = migrated.list_receivables("pago")[0]
            self.assertEqual(rec["paid_cents"], 5000)
            self.assertEqual(rec["balance_cents"], 0)
            self.assertEqual(len(migrated.list_payments()), 1)
        finally:
            migrated.close()

    # ---------- A8 permissões ----------
    def test_common_user_blocked_in_data_layer(self):
        admin = self.db.create_first_admin("Admin", "admin",
                                           "oficina-2026", "oficina-2026")
        common = self.db.create_user(admin["id"], "Comum", "comum",
                                     "oficina-2026", "oficina-2026")
        part = self.db.create_part("Filtro", "F-1", 100, 200, stock=3)
        self.db.authenticate("comum", "oficina-2026")
        # Dia a dia permitido.
        client2 = self.db.create_client("Outro Cliente")
        os_id = self.db.create_service_order(client2)
        self.db.add_os_item(os_id, "servico", None, "Serviço", 1, 5000)
        # Restrito recusado chamando a camada de dados direto.
        for call in (
                lambda: self.db.delete_client(client2),
                lambda: self.db.delete_vehicle(self.vehicle),
                lambda: self.db.create_part("X", "", 1, 2, 1, 0),
                lambda: self.db.update_part(part, "Filtro", "", 1, 2, 3, 0),
                lambda: self.db.delete_part(part),
                lambda: self.db.create_service("Novo", price_cents=100),
                lambda: self.db.save_settings({"workshop_name": "X"}),
                lambda: self.db.backup_to(
                    os.path.join(self.tmp.name, "b.db")),
                lambda: self.db.reset_data(),
                lambda: self.db.reverse_payment(1),
                lambda: self.db.cancel_service_order(os_id),
        ):
            with self.assertRaises(ValidationError):
                call()
        # Sem ator também é recusado havendo usuários.
        self.db.set_actor(None)
        with self.assertRaises(ValidationError):
            self.db.delete_client(client2)
        # Administrador executa.
        self.db.authenticate("admin", "oficina-2026")
        client3 = self.db.create_client("Sem Histórico")
        self.db.delete_client(client3)

    # ---------- agenda e exclusões ----------
    def test_appointment_conflict_checkin_and_cancel(self):
        today = date.today().isoformat()
        appt = self.db.create_appointment(
            self.client, self.vehicle, self.service["id"], today,
            "09:00", 60, "José")
        os_id = self.db.checkin_appointment(appt)
        self.assertEqual(self.db.checkin_appointment(appt), os_id)
        with self.assertRaises(ValidationError):
            self.db.cancel_appointment(appt)
        client2 = self.db.create_client("Segundo")
        with self.assertRaises(ValidationError):
            # Mesmo responsável (sem acento) em check-in conflita.
            self.db.create_appointment(client2, None, None, today,
                                       "09:30", 60, "jose")
        appt2 = self.db.create_appointment(client2, None, None, today,
                                           "11:00", 60, "José")
        self.db.cancel_appointment(appt2)
        self.db.cancel_appointment(appt2)  # idempotente
        # Horário liberado após cancelamento.
        self.db.create_appointment(client2, None, None, today,
                                   "11:00", 60, "José")

    def test_deletions_preserve_history(self):
        self.db.create_first_admin("Admin", "admin", "oficina-2026",
                                   "oficina-2026")
        quote = self.db.create_quote(self.client, self.vehicle)
        with self.assertRaises(ValidationError) as ctx:
            self.db.delete_vehicle(self.vehicle)
        self.assertIn("orçamentos", str(ctx.exception))
        part = self.db.create_part("Filtro", "F-1", 100, 200, stock=3)
        os_id = self.db.create_service_order(self.client, self.vehicle)
        item = self.db.add_os_item(os_id, "peca", part, "Filtro", 1, 200)
        self.db.delete_part(part)  # usada: desativa, não exclui
        self.assertEqual(self.db.list_parts(), [])
        self.assertIsNotNone(self.db.get_part(part))
        self.db.remove_os_item(item)  # devolução ainda funciona
        self.assertEqual(self.db.get_part(part)["stock"], 3)
        with self.assertRaises(ValidationError):
            self.db.delete_client(self.client)
        # Sem órfãos.
        self.assertEqual(
            self.db.conn.execute(
                "PRAGMA foreign_key_check").fetchall(), [])

    def test_old_backup_without_new_tables_restores(self):
        # Backup da Fase 1 (sem payments/stock_movements/audit_log).
        self.db.create_client("Antes")
        backup = os.path.join(self.tmp.name, "fase1.db")
        self.db.backup_to(backup)
        raw = sqlite3.connect(backup)
        for table in ("payments", "stock_movements", "audit_log"):
            raw.execute(f"DROP TABLE {table}")
        raw.execute("ALTER TABLE parts DROP COLUMN active")
        raw.commit()
        raw.close()
        self.db.create_client("Depois")
        self.db.restore_from(backup)
        names = [c["name"] for c in self.db.list_clients()]
        self.assertIn("Antes", names)
        self.assertNotIn("Depois", names)
        self.assertEqual(self.db.list_payments(), [])


if __name__ == "__main__":
    unittest.main()
