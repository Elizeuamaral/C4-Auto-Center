"""Relatórios geráveis do C4 Auto Center (PDF e CSV/planilha).

Cada relatório é montado a partir dos dados reais do SQLite como uma
estrutura simples (título, resumo, colunas e linhas já formatadas), que
depois é renderizada em PDF apresentável ou em CSV para abrir no Excel.
"""
from __future__ import annotations

import csv
import os
import re
import unicodedata
from datetime import date

from . import pdf as pdfmod
from .database import OS_STATUS_LABELS, format_qty
from .utils import ValidationError, format_brl, format_date_br, parse_date, today_iso

# (chave, título, descrição para a tela de escolha, usa período?)
REPORT_TYPES = [
    ("faturamento", "Faturamento do período",
     "Recebido, em aberto, vencido e por forma de pagamento", True),
    ("servicos", "Serviços mais vendidos",
     "Quantidade e valor dos serviços nas ordens do período", True),
    ("clientes", "Clientes que mais retornam",
     "Visitas, total em ordens e valor recebido por cliente", True),
    ("ordens", "Ordens de serviço do período",
     "Ordens abertas no período, por status, com a lista resumida", True),
    ("receber", "Contas a receber e vencidas",
     "Todas as contas em aberto hoje, com as vencidas destacadas", False),
    ("estoque", "Peças em estoque e estoque baixo",
     "Estoque atual, mínimo, situação e valor parado em peças", False),
    ("agendamentos", "Agendamentos do período",
     "Agenda do período com cliente, serviço, responsável e status", True),
]
REPORT_BY_KEY = {item[0]: item for item in REPORT_TYPES}


def _qty(value) -> str:
    return f"{float(value or 0):g}".replace(".", ",")


def _validate_period(start_text, end_text):
    start = parse_date(start_text, "Data inicial", field_key="start")
    end = parse_date(end_text, "Data final", field_key="end")
    if start > end:
        raise ValidationError(
            "Período: a data inicial é maior que a data final. Lance as "
            "datas no formato dd/mm/aaaa, com a inicial antes da final, "
            "ex.: 01/12/2026 até 31/12/2026.", field="start")
    return start, end


def _base(db, key, start, end):
    _key, title, _desc, uses_period = REPORT_BY_KEY[key]
    settings = db.get_settings()
    return {
        "key": key,
        "title": title,
        "workshop_name": settings.get("workshop_name") or "Minha Oficina",
        "workshop_info": " · ".join(
            x for x in (settings.get("workshop_phone", ""),
                        settings.get("workshop_address", ""),
                        settings.get("workshop_document", "")) if x),
        "uses_period": uses_period,
        "start": start if uses_period else None,
        "end": end if uses_period else None,
        "period_label": (
            f"Período: {format_date_br(start)} a {format_date_br(end)}"
            if uses_period else
            f"Situação em {format_date_br(today_iso())}"),
        "generated_at": today_iso(),
        "summary": [],          # [(rótulo, valor)]
        "columns": [],          # [(título, peso, alinhamento)]
        "rows": [],             # [[str, ...], ...]
        "row_backgrounds": None,
        "total_row": None,
        "empty_message": "Nenhum registro encontrado.",
    }


def _orders_in_period(db, start, end):
    return [o for o in db.list_service_orders()
            if start <= (o["opened_at"] or "")[:10] <= end]


def _build_faturamento(db, report, start, end):
    summary = db.financial_summary(start, end)
    paid = [r for r in db.list_payments()
            if not r["reversed_at"]
            and start <= (r["paid_at"] or "")[:10] <= end]
    paid.sort(key=lambda r: (r["paid_at"] or "", r["id"]))
    report["summary"] = [
        ("Recebido no período",
         f"{format_brl(summary['received_cents'])} "
         f"({summary['received_count']} pagamento(s))"),
        ("Em aberto (hoje)",
         f"{format_brl(summary['open_cents'])} ({summary['open_count']} conta(s))"),
        ("Vencido (hoje)",
         f"{format_brl(summary['overdue_cents'])} "
         f"({summary['overdue_count']} conta(s))"),
    ]
    for method in summary["by_method"]:
        report["summary"].append(
            (f"Recebido via {method['payment_method'] or 'Outros'}",
             format_brl(method["total"])))
    report["columns"] = [("Pago em", 1.1, "center"), ("Descrição", 3.4, "left"),
                         ("Forma", 1.4, "left"), ("Valor", 1.2, "right")]
    report["rows"] = [[
        format_date_br(r["paid_at"]), r["description"],
        r["payment_method"] or "—", format_brl(r["amount_cents"]),
    ] for r in paid]
    if paid:
        report["total_row"] = ["", "TOTAL RECEBIDO NO PERÍODO", "",
                               format_brl(summary["received_cents"])]
    report["empty_message"] = "Nenhum pagamento recebido neste período."
    return report


def _build_servicos(db, report, start, end):
    aggregated = {}
    for order in _orders_in_period(db, start, end):
        for item in db.os_items(order["id"]):
            if item["kind"] != "servico":
                continue
            entry = aggregated.setdefault(
                item["description"],
                {"qty": 0.0, "orders": set(), "total": 0})
            entry["qty"] += float(item["qty"] or 0)
            entry["orders"].add(order["id"])
            entry["total"] += round(float(item["qty"] or 0) * item["unit_cents"])
    ranked = sorted(aggregated.items(),
                    key=lambda kv: (-kv[1]["qty"], -kv[1]["total"], kv[0]))
    total_qty = sum(e["qty"] for _n, e in ranked)
    total_cents = sum(e["total"] for _n, e in ranked)
    report["summary"] = [
        ("Serviços diferentes vendidos", str(len(ranked))),
        ("Quantidade total", _qty(total_qty)),
        ("Valor total em serviços", format_brl(total_cents)),
    ]
    report["columns"] = [("Serviço", 3.6, "left"), ("Quantidade", 1.2, "center"),
                         ("Ordens", 1.0, "center"), ("Total", 1.3, "right")]
    report["rows"] = [[name, _qty(e["qty"]), str(len(e["orders"])),
                       format_brl(e["total"])] for name, e in ranked]
    if ranked:
        report["total_row"] = ["TOTAL", _qty(total_qty), "",
                               format_brl(total_cents)]
    report["empty_message"] = "Nenhum serviço vendido neste período."
    return report


def _build_clientes(db, report, start, end):
    receivables_by_os = {}
    for rec in db.list_receivables():
        if rec["os_id"]:
            receivables_by_os.setdefault(rec["os_id"], []).append(rec)
    aggregated = {}
    for order in _orders_in_period(db, start, end):
        entry = aggregated.setdefault(
            order["client_name"],
            {"visits": 0, "total": 0, "received": 0})
        entry["visits"] += 1
        entry["total"] += int(order["total_cents"] or 0)
        for rec in receivables_by_os.get(order["id"], []):
            entry["received"] += int(rec.get("paid_cents") or 0)
    ranked = sorted(aggregated.items(),
                    key=lambda kv: (-kv[1]["visits"], -kv[1]["total"], kv[0]))
    report["summary"] = [
        ("Clientes atendidos no período", str(len(ranked))),
        ("Ordens de serviço no período",
         str(sum(e["visits"] for _n, e in ranked))),
        ("Total em ordens", format_brl(sum(e["total"] for _n, e in ranked))),
        ("Recebido desses clientes",
         format_brl(sum(e["received"] for _n, e in ranked))),
    ]
    report["columns"] = [("Cliente", 3.2, "left"), ("Visitas (OS)", 1.2, "center"),
                         ("Total em OS", 1.3, "right"), ("Recebido", 1.3, "right")]
    report["rows"] = [[name, str(e["visits"]), format_brl(e["total"]),
                       format_brl(e["received"])] for name, e in ranked]
    report["empty_message"] = "Nenhum cliente atendido neste período."
    return report


def _build_ordens(db, report, start, end):
    orders = _orders_in_period(db, start, end)
    delivered = [o for o in db.list_service_orders()
                 if o["status"] == "entregue"
                 and start <= (o["delivered_at"] or "")[:10] <= end]
    by_status = {}
    for order in orders:
        by_status[order["status"]] = by_status.get(order["status"], 0) + 1
    report["summary"] = [
        ("Ordens abertas no período", str(len(orders))),
        ("Ordens entregues no período", str(len(delivered))),
        ("Valor total das ordens abertas",
         format_brl(sum(int(o["total_cents"] or 0) for o in orders))),
    ]
    for status, count in sorted(by_status.items()):
        report["summary"].append(
            (f"Abertas — {OS_STATUS_LABELS.get(status, status)}", str(count)))
    report["columns"] = [("OS", 0.7, "center"), ("Abertura", 1.0, "center"),
                         ("Cliente", 2.4, "left"), ("Placa", 1.0, "center"),
                         ("Status", 1.5, "center"), ("Mecânico", 1.2, "left"),
                         ("Total", 1.1, "right")]
    report["rows"] = [[
        f"#{o['id']}", format_date_br(o["opened_at"]), o["client_name"],
        o["plate"] or "—", o["status_label"], o["mechanic"] or "—",
        format_brl(o["total_cents"]),
    ] for o in orders]
    if orders:
        report["total_row"] = ["", "", "TOTAL", "", "", "",
                               format_brl(sum(int(o["total_cents"] or 0)
                                              for o in orders))]
    report["empty_message"] = "Nenhuma ordem de serviço aberta neste período."
    return report


def _build_receber(db, report, _start, _end):
    today = today_iso()
    open_recs = [r for r in db.list_receivables("aberto")]
    open_recs.sort(key=lambda r: (r["due_date"] or "9999-12-31", r["id"]))
    overdue = [r for r in open_recs if r["due_date"] and r["due_date"] < today]
    report["summary"] = [
        ("Total em aberto",
         f"{format_brl(sum(r['balance_cents'] for r in open_recs))} "
         f"({len(open_recs)} conta(s))"),
        ("Total vencido",
         f"{format_brl(sum(r['balance_cents'] for r in overdue))} "
         f"({len(overdue)} conta(s))"),
    ]
    report["columns"] = [("Nº", 0.7, "center"), ("Descrição", 3.6, "left"),
                         ("Vencimento", 1.2, "center"), ("Situação", 1.2, "center"),
                         ("Valor", 1.2, "right")]
    report["rows"] = []
    report["row_backgrounds"] = []
    for rec in open_recs:
        is_overdue = bool(rec["due_date"] and rec["due_date"] < today)
        report["rows"].append([
            f"#{rec['id']}", rec["description"],
            format_date_br(rec["due_date"]) or "—",
            "Vencida" if is_overdue else (
                "Parcial" if rec["status"] == "parcial" else "Em aberto"),
            format_brl(rec["balance_cents"]),
        ])
        report["row_backgrounds"].append("#FEF2F2" if is_overdue else None)
    if open_recs:
        report["total_row"] = ["", "TOTAL EM ABERTO", "", "",
                               format_brl(sum(r["balance_cents"]
                                              for r in open_recs))]
    report["empty_message"] = "Nenhuma conta a receber em aberto. Tudo recebido!"
    return report


def _build_estoque(db, report, _start, _end):
    parts = sorted(db.list_parts(),
                   key=lambda p: (p["stock"] - p["min_stock"], p["name"]))
    low = [p for p in parts if p["stock"] <= p["min_stock"]]
    cost_value = sum(round(float(p["stock"] or 0)
                           * int(p["cost_cents"] or 0)) for p in parts)
    sale_value = sum(round(float(p["stock"] or 0)
                           * int(p["sale_cents"] or 0)) for p in parts)
    report["summary"] = [
        ("Peças cadastradas", str(len(parts))),
        ("Em estoque baixo", str(len(low))),
        ("Valor em estoque (custo)", format_brl(cost_value)),
        ("Valor potencial de venda", format_brl(sale_value)),
    ]
    report["columns"] = [("Código", 0.95, "center"), ("Peça", 2.25, "left"),
                         ("Estoque", 1.05, "center"), ("Mínimo", 0.95, "center"),
                         ("Situação", 1.25, "center"), ("Custo", 1.05, "right"),
                         ("Venda", 1.15, "right"),
                         ("Valor em estoque", 1.35, "right")]
    report["rows"] = []
    report["row_backgrounds"] = []
    for part in parts:
        is_low = part["stock"] <= part["min_stock"]
        report["rows"].append([
            part["code"] or "—", part["name"], format_qty(part["stock"]),
            format_qty(part["min_stock"]), "Estoque baixo" if is_low else "OK",
            format_brl(part["cost_cents"]), format_brl(part["sale_cents"]),
            format_brl(round(float(part["stock"] or 0)
                             * int(part["cost_cents"] or 0))),
        ])
        report["row_backgrounds"].append("#FEF2F2" if is_low else None)
    if parts:
        report["total_row"] = ["", "TOTAL", "", "", "", "", "",
                               format_brl(cost_value)]
    report["empty_message"] = "Nenhuma peça cadastrada no estoque."
    return report


def _build_agendamentos(db, report, start, end):
    appointments = db.list_appointments(start, end)
    by_status = {}
    for appt in appointments:
        by_status[appt["status_label"]] = by_status.get(appt["status_label"], 0) + 1
    report["summary"] = [("Agendamentos no período", str(len(appointments)))]
    for status, count in sorted(by_status.items()):
        report["summary"].append((status, str(count)))
    report["columns"] = [("Data", 1.3, "center"), ("Hora", 0.85, "center"),
                         ("Cliente", 2.0, "left"), ("Placa", 1.1, "center"),
                         ("Serviço", 2.2, "left"), ("Dur.", 0.95, "center"),
                         ("Resp.", 1.3, "left"), ("Status", 1.3, "center")]
    report["rows"] = [[
        format_date_br(a["date"]), a["time"], a["client_name"],
        a["plate"] or "—", a["service_name"] or "—",
        f"{a['duration_min']} min", a["responsible"] or "—", a["status_label"],
    ] for a in appointments]
    report["empty_message"] = "Nenhum agendamento neste período."
    return report


_BUILDERS = {
    "faturamento": _build_faturamento,
    "servicos": _build_servicos,
    "clientes": _build_clientes,
    "ordens": _build_ordens,
    "receber": _build_receber,
    "estoque": _build_estoque,
    "agendamentos": _build_agendamentos,
}


def build_report(db, key: str, start_text=None, end_text=None) -> dict:
    """Monta os dados do relatório (sem gerar arquivo)."""
    if key not in REPORT_BY_KEY:
        raise ValidationError("Selecione um tipo de relatório válido.")
    uses_period = REPORT_BY_KEY[key][3]
    if uses_period:
        if not start_text or not end_text:
            raise ValidationError(
                "Período: informe a data inicial e a data final no "
                "formato dd/mm/aaaa, ex.: 01/12/2026 até 31/12/2026.",
                field="start")
        start, end = _validate_period(start_text, end_text)
    else:
        start = end = None
    report = _base(db, key, start, end)
    return _BUILDERS[key](db, report, start, end)


def _slug(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return re.sub(r"[^A-Za-z0-9]+", "-", plain).strip("-").lower()


def suggested_filename(report: dict, extension: str) -> str:
    ext = extension.lstrip(".").lower()
    if report["uses_period"]:
        return (f"relatorio-{report['key']}-{report['start']}"
                f"-a-{report['end']}.{ext}")
    return f"relatorio-{report['key']}-{report['generated_at']}.{ext}"


def write_report_csv(report: dict, destination: str) -> str:
    folder = os.path.dirname(os.path.abspath(destination))
    os.makedirs(folder, exist_ok=True)
    # utf-8-sig + ponto e vírgula: abre direto no Excel em português.
    with open(destination, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow([f"C4 Auto Center — {report['title']}"])
        writer.writerow([report["workshop_name"]])
        writer.writerow([report["period_label"]])
        writer.writerow([f"Gerado em {format_date_br(report['generated_at'])}"])
        writer.writerow([])
        for label_text, value in report["summary"]:
            writer.writerow([label_text, value])
        writer.writerow([])
        writer.writerow([c[0] for c in report["columns"]])
        if report["rows"]:
            writer.writerows(report["rows"])
        else:
            writer.writerow([report["empty_message"]])
        if report["total_row"]:
            writer.writerow(report["total_row"])
    return destination


def render_report_pdf(report: dict, destination: str) -> str:
    doc = pdfmod.PdfDocument(f"{report['title']} — C4 Auto Center")
    content_width = pdfmod.PAGE_WIDTH - 2 * pdfmod.MARGIN

    def continuation(d):
        y = pdfmod.brand_header(d, report["workshop_name"],
                                report["workshop_info"], "RELATÓRIO")
        d.text(pdfmod.MARGIN, y + 8,
               f"{report['title']} (continuação)", size=12, bold=True,
               color=pdfmod.NAVY_SOFT)
        return y + 26

    y = pdfmod.brand_header(doc, report["workshop_name"],
                            report["workshop_info"], "RELATÓRIO")
    doc.text(pdfmod.MARGIN, y + 16, report["title"], size=19, bold=True,
             color=pdfmod.NAVY_SOFT)
    doc.text(pdfmod.MARGIN, y + 36,
             f"{report['period_label']}   ·   Gerado em "
             f"{format_date_br(report['generated_at'])}",
             size=10, color=pdfmod.TEXT_SECONDARY)
    y += 52

    if report["summary"]:
        box_height = 22 + len(report["summary"]) * 17
        doc.rect(pdfmod.MARGIN, y, content_width, box_height,
                 fill=pdfmod.CARD_BG, stroke=pdfmod.BORDER)
        doc.rect(pdfmod.MARGIN, y, 4, box_height, fill=pdfmod.ORANGE)
        line_y = y + 25
        for label_text, value in report["summary"]:
            doc.text(pdfmod.MARGIN + 16, line_y, label_text, size=10,
                     color=pdfmod.TEXT_SECONDARY)
            doc.text(pdfmod.PAGE_WIDTH - pdfmod.MARGIN - 16, line_y, value,
                     size=10, bold=True, color=pdfmod.TEXT, align="right")
            line_y += 17
        y += box_height + 16

    if report["rows"]:
        y = doc.table(pdfmod.MARGIN, y, content_width, report["columns"],
                      report["rows"],
                      row_backgrounds=report["row_backgrounds"],
                      total_row=report["total_row"],
                      font_size=8.4 if len(report["columns"]) >= 7 else 9,
                      header_size=7.8 if len(report["columns"]) >= 7 else 8.5,
                      on_new_page=continuation)
    else:
        doc.rect(pdfmod.MARGIN, y, content_width, 54, fill=pdfmod.CARD_BG,
                 stroke=pdfmod.BORDER)
        doc.text(pdfmod.PAGE_WIDTH / 2, y + 33, report["empty_message"],
                 size=11, color=pdfmod.TEXT_SECONDARY, align="center")
        y += 54
    doc.save(destination,
             footer=f"C4 Auto Center · {report['title']} · {report['period_label']}")
    return destination


def generate_report(db, key: str, start_text, end_text, fmt: str,
                    destination: str) -> dict:
    """Monta e grava o relatório em PDF ou CSV; devolve os dados dele."""
    report = build_report(db, key, start_text, end_text)
    fmt = (fmt or "pdf").lower().lstrip(".")
    if fmt == "pdf":
        render_report_pdf(report, destination)
    elif fmt == "csv":
        write_report_csv(report, destination)
    else:
        raise ValidationError("Formato inválido. Escolha PDF ou CSV (planilha).")
    return report
