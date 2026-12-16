"""Testes dos PDFs de orçamento/OS e dos relatórios geráveis."""
import csv
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from c4_auto_center.database import Database  # noqa: E402
from c4_auto_center.exporter import (  # noqa: E402
    export_quote_pdf,
    export_service_order_pdf,
    suggested_quote_pdf_filename,
    suggested_service_order_pdf_filename,
)
from c4_auto_center.reports import (  # noqa: E402
    REPORT_TYPES,
    build_report,
    generate_report,
    suggested_filename,
)
from c4_auto_center.utils import ValidationError, format_brl  # noqa: E402


def pdf_text(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    return raw, raw.decode("cp1252", "replace")


class PdfReportsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(os.path.join(self.tmp.name, "teste.db"))
        self.db.save_settings({
            "workshop_name": "Oficina do Elizeu",
            "workshop_phone": "(11) 4002-8922",
            "workshop_address": "Rua das Oficinas, 123",
            "workshop_document": "CNPJ 12.345.678/0001-90",
        })
        self.client = self.db.create_client(
            "Juliana Costa", "(11) 96543-2109", "ju@email.com")
        self.vehicle = self.db.create_vehicle(
            self.client, "XYZ9K87", "Honda", "Civic", 2020, "Preto", 35600)
        self.service = self.db.list_services()[0]

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def make_quote(self, items=2, discount=1000):
        quote = self.db.create_quote(
            self.client, self.vehicle, discount_cents=discount,
            notes="Cliente pediu orçamento do freio")
        for index in range(items):
            self.db.add_quote_item(
                quote, f"{self.service['name']} {index + 1}", 1,
                self.service["price_cents"], self.service["id"])
        self.db.update_quote(quote, status="enviado")
        return quote

    def test_quote_pdf_is_real_pdf_with_client_items_and_total(self):
        quote = self.make_quote()
        path = os.path.join(self.tmp.name, suggested_quote_pdf_filename(
            self.db, quote))
        self.assertEqual(os.path.basename(path),
                         f"Orcamento-{quote:04d}-Juliana-Costa.pdf")
        export_quote_pdf(self.db, quote, path)
        raw, text = pdf_text(path)
        self.assertTrue(raw.startswith(b"%PDF"))
        for expected in ("ORÇAMENTO", "Oficina do Elizeu", "Juliana Costa",
                         "XYZ9K87", self.service["name"], "Condições",
                         format_brl(self.db.quote_total(quote))):
            self.assertIn(expected, text)
        with self.assertRaises(ValueError):
            export_quote_pdf(self.db, 999999,
                             os.path.join(self.tmp.name, "x.pdf"))

    def test_quote_pdf_paginates_many_items(self):
        quote = self.make_quote(items=45, discount=0)
        path = os.path.join(self.tmp.name, "grande.pdf")
        export_quote_pdf(self.db, quote, path)
        _raw, text = pdf_text(path)
        self.assertGreaterEqual(text.count("/Type /Page"), 2)
        self.assertIn("continuação", text)
        self.assertIn(format_brl(self.db.quote_total(quote)), text)

    def make_service_order(self, items=2, discount=500):
        os_id = self.db.create_service_order(
            self.client, self.vehicle, mechanic="Carlos",
            problem="Ruído ao frear e pedal baixo", km=35600)
        part = self.db.create_part(
            "Pastilha de freio dianteira", "PF-101", 8990, 14990, 100, 2)
        for index in range(items):
            if index % 2:
                self.db.add_os_item(
                    os_id, "peca", part, "Pastilha de freio dianteira", 1,
                    14990)
            else:
                self.db.add_os_item(
                    os_id, "servico", self.service["id"],
                    self.service["name"], 1, self.service["price_cents"])
        self.db.update_service_order(
            os_id, diagnosis="Pastilhas gastas; substituir e testar o freio.",
            discount_cents=discount)
        return os_id

    def test_service_order_pdf_is_real_pdf_with_all_details(self):
        os_id = self.make_service_order()
        path = os.path.join(
            self.tmp.name,
            suggested_service_order_pdf_filename(self.db, os_id))
        self.assertEqual(os.path.basename(path),
                         f"OS-{os_id:04d}-Juliana-Costa.pdf")
        export_service_order_pdf(self.db, os_id, path)
        raw, text = pdf_text(path)
        self.assertTrue(raw.startswith(b"%PDF"))
        for expected in (
                "ORDEM DE SERVIÇO", "Oficina do Elizeu", "Juliana Costa",
                "XYZ9K87", "Ruído ao frear e pedal baixo",
                "Pastilhas gastas", "Carlos", "Serviço", "Peça",
                self.service["name"], "Pastilha de freio dianteira",
                "Observações", "Assinatura do cliente",
                format_brl(self.db.os_total(os_id))):
            self.assertIn(expected, text)
        with self.assertRaises(ValueError):
            export_service_order_pdf(
                self.db, 999999, os.path.join(self.tmp.name, "x.pdf"))

    def test_service_order_pdf_paginates_many_items(self):
        os_id = self.make_service_order(items=45, discount=0)
        path = os.path.join(self.tmp.name, "os-grande.pdf")
        export_service_order_pdf(self.db, os_id, path)
        _raw, text = pdf_text(path)
        self.assertGreaterEqual(text.count("/Type /Page"), 2)
        self.assertIn("continuação", text)
        self.assertIn(format_brl(self.db.os_total(os_id)), text)

    def seed_operations(self):
        """OS entregue/paga, agendamento e peça em estoque baixo."""
        os_id = self.db.create_service_order(
            self.client, self.vehicle, mechanic="Carlos", problem="Ruído")
        self.db.add_os_item(os_id, "servico", self.service["id"],
                            self.service["name"], 2,
                            self.service["price_cents"])
        self.db.move_service_order(os_id, "pronto")
        receivable = self.db.deliver_service_order(os_id)
        self.db.register_payment(receivable, "Pix")
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        self.db.create_appointment(self.client, self.vehicle,
                                   self.service["id"], tomorrow, "09:00",
                                   45, "Carlos")
        self.db.create_part("Correia dentada", "CD-1", 10000, 18000, 1, 2)
        # Conta vencida em aberto (outra OS entregue sem pagamento).
        os2 = self.db.create_service_order(self.client, self.vehicle)
        self.db.add_os_item(os2, "servico", self.service["id"],
                            self.service["name"], 1,
                            self.service["price_cents"])
        self.db.move_service_order(os2, "pronto")
        self.db.deliver_service_order(os2, due_days=-5)
        return os_id

    def test_each_report_type_builds_with_real_totals(self):
        self.seed_operations()
        start = (date.today() - timedelta(days=30)).isoformat()
        end = (date.today() + timedelta(days=30)).isoformat()
        reports = {key: build_report(self.db, key, start, end)
                   for key, _t, _d, _p in REPORT_TYPES}
        paid_total = 2 * self.service["price_cents"]
        faturamento = reports["faturamento"]
        self.assertEqual(len(faturamento["rows"]), 1)
        self.assertIn(format_brl(paid_total), faturamento["summary"][0][1])
        self.assertEqual(faturamento["total_row"][-1], format_brl(paid_total))
        servicos = reports["servicos"]
        self.assertEqual(servicos["rows"][0][0], self.service["name"])
        self.assertEqual(servicos["rows"][0][1], "3")  # 2 + 1 nas duas OS
        clientes = reports["clientes"]
        self.assertEqual(clientes["rows"][0][0], "Juliana Costa")
        self.assertEqual(clientes["rows"][0][1], "2")
        ordens = reports["ordens"]
        self.assertEqual(len(ordens["rows"]), 2)
        receber = reports["receber"]
        self.assertEqual(len(receber["rows"]), 1)
        self.assertEqual(receber["rows"][0][3], "Vencida")
        estoque = reports["estoque"]
        low = [r for r in estoque["rows"] if r[4] == "Estoque baixo"]
        self.assertEqual([r[1] for r in low], ["Correia dentada"])
        agendamentos = reports["agendamentos"]
        self.assertEqual(len(agendamentos["rows"]), 1)
        self.assertEqual(agendamentos["rows"][0][2], "Juliana Costa")

    def test_report_pdf_and_csv_files_and_empty_period(self):
        self.seed_operations()
        start = (date.today() - timedelta(days=30)).isoformat()
        end = (date.today() + timedelta(days=30)).isoformat()
        pdf_path = os.path.join(self.tmp.name, "relatorio.pdf")
        report = generate_report(self.db, "faturamento", start, end,
                                 "pdf", pdf_path)
        raw, text = pdf_text(pdf_path)
        self.assertTrue(raw.startswith(b"%PDF"))
        self.assertIn("Faturamento do período", text)
        self.assertIn(format_brl(2 * self.service["price_cents"]), text)
        self.assertTrue(suggested_filename(report, "pdf").endswith(".pdf"))

        csv_path = os.path.join(self.tmp.name, "relatorio.csv")
        generate_report(self.db, "servicos", start, end, "csv", csv_path)
        with open(csv_path, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.reader(fh, delimiter=";"))
        flat = [";".join(row) for row in rows]
        self.assertTrue(any("Serviços mais vendidos" in row for row in flat))
        self.assertTrue(any(self.service["name"] in row for row in flat))

        empty_pdf = os.path.join(self.tmp.name, "vazio.pdf")
        empty = generate_report(self.db, "faturamento", "2001-01-01",
                                "2001-01-31", "pdf", empty_pdf)
        self.assertEqual(empty["rows"], [])
        _raw, text = pdf_text(empty_pdf)
        self.assertIn("Nenhum pagamento recebido neste período", text)
        empty_csv = os.path.join(self.tmp.name, "vazio.csv")
        generate_report(self.db, "agendamentos", "2001-01-01", "2001-01-31",
                        "csv", empty_csv)
        with open(empty_csv, encoding="utf-8-sig") as fh:
            self.assertIn("Nenhum agendamento neste período", fh.read())

    def test_report_validation(self):
        with self.assertRaises(ValidationError):
            build_report(self.db, "faturamento", "31/12/2026", "01/12/2026")
        with self.assertRaises(ValidationError):
            build_report(self.db, "faturamento", "data-errada", "01/12/2026")
        with self.assertRaises(ValidationError):
            build_report(self.db, "inexistente", "01/12/2026", "31/12/2026")
        with self.assertRaises(ValidationError):
            generate_report(self.db, "estoque", None, None, "docx",
                            os.path.join(self.tmp.name, "x.docx"))
        # Relatórios de situação atual não exigem período.
        self.assertTrue(build_report(self.db, "estoque")["rows"] == [])


if __name__ == "__main__":
    unittest.main()
