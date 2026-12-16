"""Testes dos fluxos principais da camada de dados (unittest, stdlib)."""
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from c4_auto_center.database import Database  # noqa: E402
from c4_auto_center.exporter import export_quote_html, export_service_order_html  # noqa: E402
from c4_auto_center.utils import (  # noqa: E402
    ValidationError,
    format_brl,
    normalize_plate,
    parse_money,
)


class CoreFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "teste.db")
        self.db = Database(self.db_path)
        self.client = self.db.create_client("Marcos Silva", "(11) 97654-3210")
        self.vehicle = self.db.create_vehicle(
            self.client, "abc1234", "Volkswagen", "Gol", 2018, "Branco", 91300)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_utils_money_and_plate(self):
        self.assertEqual(parse_money("1.234,56"), 123456)
        self.assertEqual(parse_money("R$ 80"), 8000)
        self.assertEqual(format_brl(123456), "R$ 1.234,56")
        self.assertEqual(normalize_plate("abc1234"), "ABC-1234")
        self.assertEqual(normalize_plate("bra2e19"), "BRA2E19")
        with self.assertRaises(ValidationError):
            normalize_plate("12345")

    def test_default_catalog_seeded_and_service_crud(self):
        services = self.db.list_services()
        self.assertGreaterEqual(len(services), 10)
        service_id = self.db.create_service("Polimento", "Estética", 29900, 180)
        self.db.update_service(service_id, "Polimento completo", "Estética", 34900, 240)
        self.assertEqual(self.db.get_service(service_id)["price_cents"], 34900)
        self.db.delete_service(service_id)
        self.assertNotIn(service_id, [s["id"] for s in self.db.list_services()])

    def test_client_vehicle_search_and_history(self):
        found = self.db.list_clients("ABC-1234")
        self.assertEqual([c["id"] for c in found], [self.client])
        with self.assertRaises(ValidationError):
            self.db.create_vehicle(self.client, "ABC-1234")
        os_id = self.db.create_service_order(self.client, self.vehicle, mechanic="Carlos")
        service = self.db.list_services()[0]
        self.db.add_os_item(os_id, "servico", service["id"], service["name"], 1,
                            service["price_cents"])
        history = self.db.client_history(self.client)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["id"], os_id)
        self.assertEqual(history[0]["total_cents"], service["price_cents"])
        self.assertIn(service["name"], history[0]["services"])

    def test_appointment_conflict_and_checkin_generates_os(self):
        service = self.db.list_services()[0]
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        appt = self.db.create_appointment(
            self.client, self.vehicle, service["id"], tomorrow, "09:00", 60, "Carlos")
        with self.assertRaises(ValidationError):
            self.db.create_appointment(
                self.client, self.vehicle, service["id"], tomorrow, "09:30", 60, "Carlos")
        # Outro responsável no mesmo horário é permitido.
        other_client = self.db.create_client("Ana Souza")
        self.db.create_appointment(other_client, None, service["id"], tomorrow,
                                   "09:30", 60, "Rafael")
        os_id = self.db.checkin_appointment(appt)
        order = self.db.get_service_order(os_id)
        self.assertEqual(order["status"], "aguardando")
        self.assertEqual(len(self.db.os_items(os_id)), 1)
        # Check-in repetido não duplica a OS.
        self.assertEqual(self.db.checkin_appointment(appt), os_id)

    def test_kanban_advance_back_and_move(self):
        os_id = self.db.create_service_order(self.client, self.vehicle)
        with self.assertRaises(ValidationError):
            self.db.advance_service_order(os_id, -1)
        self.assertEqual(self.db.advance_service_order(os_id), "em_execucao")
        self.assertEqual(self.db.advance_service_order(os_id), "aguardando_pecas")
        self.assertEqual(self.db.advance_service_order(os_id, -1), "em_execucao")
        self.assertEqual(self.db.move_service_order(os_id, "pronto"), "pronto")
        with self.assertRaises(ValidationError):
            self.db.advance_service_order(os_id)

    def test_service_duration_fills_appointment_duration(self):
        # A duração do novo agendamento vem do tempo estimado do serviço.
        service_id = self.db.create_service("Alinhamento 3D", "Suspensão",
                                            14900, 90)
        self.assertEqual(self.db.service_duration(service_id), 90)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        appt = self.db.create_appointment(
            self.client, self.vehicle, service_id, tomorrow, "09:00",
            self.db.service_duration(service_id), "Carlos")
        saved = self.db.list_appointments(tomorrow, tomorrow)
        self.assertEqual([a["duration_min"] for a in saved
                          if a["id"] == appt], [90])
        # O conflito usa a duração exibida: 10:00 ainda está dentro dos 90 min.
        with self.assertRaises(ValidationError):
            self.db.create_appointment(
                self.client, self.vehicle, service_id, tomorrow, "10:00",
                60, "Carlos")
        # Sem serviço / serviço inexistente / tempo inválido: padrão sensato.
        self.assertEqual(self.db.service_duration(None), 60)
        self.assertEqual(self.db.service_duration(999999), 60)
        zero_id = self.db.create_service("Serviço sem tempo", "Geral", 1000, 0)
        self.assertEqual(self.db.service_duration(zero_id), 60)
        # Catálogo padrão: todo serviço tem tempo estimado positivo.
        for service in self.db.list_services():
            self.assertGreater(self.db.service_duration(service["id"]), 0)

    def test_quote_approval_generates_os_with_items_and_discount(self):
        service = self.db.list_services()[0]
        quote = self.db.create_quote(self.client, self.vehicle, discount_cents=1000)
        self.db.add_quote_item(quote, service["name"], 2, service["price_cents"],
                               service["id"])
        self.assertEqual(self.db.quote_total(quote), 2 * service["price_cents"] - 1000)
        os_id = self.db.approve_quote(quote)
        order = self.db.get_service_order(os_id)
        self.assertEqual(order["status"], "aguardando")
        self.assertEqual(order["total_cents"], 2 * service["price_cents"] - 1000)
        self.assertEqual(self.db.get_quote(quote)["status"], "aprovado")
        self.assertEqual(self.db.approve_quote(quote), os_id)  # idempotente

    def test_delivery_generates_receivable_and_payment(self):
        service = self.db.list_services()[0]
        os_id = self.db.create_service_order(self.client, self.vehicle)
        self.db.add_os_item(os_id, "servico", service["id"], service["name"], 1,
                            service["price_cents"])
        with self.assertRaises(ValidationError):
            self.db.deliver_service_order(os_id)  # ainda não está "pronto"
        self.db.move_service_order(os_id, "pronto")
        receivable_id = self.db.deliver_service_order(os_id)
        self.assertEqual(self.db.get_service_order(os_id)["status"], "entregue")
        receivables = self.db.list_receivables("aberto")
        self.assertEqual(len(receivables), 1)
        self.assertEqual(receivables[0]["amount_cents"], service["price_cents"])
        # Finalizar de novo não duplica a cobrança (idempotente).
        self.assertEqual(self.db.deliver_service_order(os_id), receivable_id)
        self.assertEqual(len(self.db.list_receivables()), 1)
        self.db.register_payment(receivable_id, "Pix")
        summary = self.db.financial_summary()
        self.assertEqual(summary["received_cents"], service["price_cents"])
        with self.assertRaises(ValidationError):
            self.db.register_payment(receivable_id, "Pix")

    def test_part_stock_decrement_and_restore(self):
        part = self.db.create_part("Pastilha de freio", "PF-1", 8990, 14990, 3, 1)
        os_id = self.db.create_service_order(self.client, self.vehicle)
        item = self.db.add_os_item(os_id, "peca", part, "Pastilha de freio", 2, 14990)
        self.assertEqual(self.db.get_part(part)["stock"], 1)
        with self.assertRaises(ValidationError):
            self.db.add_os_item(os_id, "peca", part, "Pastilha de freio", 5, 14990)
        self.db.remove_os_item(item)
        self.assertEqual(self.db.get_part(part)["stock"], 3)

    def test_dashboard_reports_and_global_search(self):
        self.assertTrue(self.db.seed_demo() is False)  # já há cliente: não polui
        service = self.db.list_services()[0]
        os_id = self.db.create_service_order(self.client, self.vehicle)
        self.db.add_os_item(os_id, "servico", service["id"], service["name"], 1,
                            service["price_cents"])
        self.db.move_service_order(os_id, "pronto")
        receivable = self.db.deliver_service_order(os_id)
        self.db.register_payment(receivable, "Pix")
        dashboard = self.db.dashboard()
        self.assertEqual(dashboard["revenue_month_cents"], service["price_cents"])
        report = self.db.reports("2000-01-01", "2100-01-01")
        self.assertEqual(report["revenue_cents"], service["price_cents"])
        self.assertEqual(report["top_clients"][0]["name"], "Marcos Silva")
        results = self.db.global_search("ABC-1234")
        self.assertTrue(any(r["kind"] == "Veículo" for r in results))
        results = self.db.global_search(str(os_id))
        self.assertTrue(any(r["kind"] == "OS" and r["id"] == os_id for r in results))

    def test_backup_and_restore(self):
        backup_path = os.path.join(self.tmp.name, "backup.db")
        self.db.backup_to(backup_path)
        self.db.create_client("Cliente Temporário")
        self.assertEqual(len(self.db.list_clients()), 2)
        self.db.restore_from(backup_path)
        names = [c["name"] for c in self.db.list_clients()]
        self.assertEqual(names, ["Marcos Silva"])
        with self.assertRaises(ValidationError):
            self.db.restore_from(os.path.join(self.tmp.name, "inexistente.db"))

    def test_demo_seed_on_empty_database(self):
        demo_db = Database(os.path.join(self.tmp.name, "demo.db"))
        try:
            self.assertTrue(demo_db.seed_demo())
            self.assertFalse(demo_db.seed_demo())
            self.assertGreaterEqual(len(demo_db.list_clients()), 3)
            self.assertGreaterEqual(len(demo_db.list_service_orders()), 2)
        finally:
            demo_db.close()

    def test_export_html(self):
        service = self.db.list_services()[0]
        quote = self.db.create_quote(self.client, self.vehicle)
        self.db.add_quote_item(quote, service["name"], 1, service["price_cents"],
                               service["id"])
        os_id = self.db.approve_quote(quote)
        quote_html = os.path.join(self.tmp.name, "orcamento.html")
        os_html = os.path.join(self.tmp.name, "os.html")
        export_quote_html(self.db, quote, quote_html)
        export_service_order_html(self.db, os_id, os_html)
        with open(os_html, encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn("Marcos Silva", content)
        self.assertIn("Ordem de Serviço", content)


if __name__ == "__main__":
    unittest.main()


class VehicleBelongsToClientTest(unittest.TestCase):
    """v0.4.1: veículo só pode ser do cliente selecionado."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(os.path.join(self.tmp.name, "teste.db"))
        self.ana = self.db.create_client("Ana Souza")
        self.ana_car = self.db.create_vehicle(self.ana, "AAA1A11", "Fiat", "Uno")
        self.bruno = self.db.create_client("Bruno Lima")
        self.bruno_car = self.db.create_vehicle(self.bruno, "BBB2B22", "Ford", "Ka")
        self.sem_carro = self.db.create_client("Carla Sem Carro")
        self.day = (date.today() + timedelta(days=2)).isoformat()

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_appointment_rejects_other_client_vehicle(self):
        with self.assertRaises(ValidationError):
            self.db.create_appointment(self.ana, self.bruno_car, None,
                                       self.day, "09:00", 60, "Carlos",
                                       "barulho na suspensão")
        # Veículo do próprio cliente e sem veículo (opcional) são aceitos.
        appt = self.db.create_appointment(self.ana, self.ana_car, None,
                                          self.day, "09:00", 60, "Carlos",
                                          "barulho na suspensão")
        rows = self.db.list_appointments(self.day, self.day)
        self.assertEqual(rows[0]["id"], appt)
        self.assertEqual(rows[0]["notes"], "barulho na suspensão")
        self.db.create_appointment(self.sem_carro, None, None,
                                   self.day, "11:00", 60, "Rafael")

    def test_service_order_and_quote_reject_other_client_vehicle(self):
        with self.assertRaises(ValidationError):
            self.db.create_service_order(self.ana, self.bruno_car)
        with self.assertRaises(ValidationError):
            self.db.create_quote(self.bruno, self.ana_car)
        self.assertTrue(self.db.create_service_order(self.ana, self.ana_car))
        self.assertTrue(self.db.create_quote(self.bruno, self.bruno_car))
        self.assertTrue(self.db.create_quote(self.sem_carro, None))
