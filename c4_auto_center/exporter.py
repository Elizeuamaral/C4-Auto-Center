"""Exportação de OS e orçamento como HTML local (pronto para imprimir)."""
from __future__ import annotations

import html
import os

from .utils import format_brl, format_date_br

_TEMPLATE = """<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>{title}</title>
<style>
body {{ font-family: Arial, sans-serif; margin: 40px; color: #1c2733; }}
h1 {{ font-size: 20px; margin-bottom: 4px; }}
.muted {{ color: #5b6b7a; font-size: 13px; }}
table {{ width: 100%; border-collapse: collapse; margin: 18px 0; }}
th, td {{ border-bottom: 1px solid #d7dee5; padding: 8px; text-align: left; }}
th {{ background: #eef3f7; }}
td.num, th.num {{ text-align: right; }}
.total {{ font-size: 17px; font-weight: bold; text-align: right; }}
@media print {{ body {{ margin: 16px; }} }}
</style></head><body>
<h1>{workshop}</h1>
<div class="muted">{workshop_info}</div>
<h2>{title}</h2>
<p><strong>Cliente:</strong> {client}<br>
<strong>Veículo:</strong> {vehicle}<br>
<strong>Data:</strong> {date} &nbsp; <strong>Status:</strong> {status}</p>
{extra}
<table><thead><tr><th>Descrição</th><th class="num">Qtd.</th>
<th class="num">Unitário</th><th class="num">Subtotal</th></tr></thead>
<tbody>{rows}</tbody></table>
<p class="total">Desconto: {discount}<br>Total: {total}</p>
<p class="muted">Documento gerado pelo C4 Auto Center.</p>
</body></html>
"""


def _rows(items):
    out = []
    for item in items:
        qty = item["qty"]
        qty_text = f"{qty:g}".replace(".", ",")
        out.append(
            "<tr><td>{}</td><td class='num'>{}</td><td class='num'>{}</td>"
            "<td class='num'>{}</td></tr>".format(
                html.escape(item["description"]), qty_text,
                format_brl(item["unit_cents"]),
                format_brl(round(qty * item["unit_cents"])),
            )
        )
    return "\n".join(out) or "<tr><td colspan='4'>Sem itens.</td></tr>"


def _vehicle_text(record):
    parts = [record.get("brand") or "", record.get("model") or "",
             record.get("plate") or ""]
    return html.escape(" ".join(p for p in parts if p) or "—")


def _render(db, title, record, items, date_iso, status, extra=""):
    settings = db.get_settings()
    workshop_info = " · ".join(
        x for x in [settings.get("workshop_phone", ""),
                    settings.get("workshop_address", ""),
                    settings.get("workshop_document", "")] if x
    )
    return _TEMPLATE.format(
        title=html.escape(title),
        workshop=html.escape(settings.get("workshop_name") or "Oficina"),
        workshop_info=html.escape(workshop_info),
        client=html.escape(record["client_name"]),
        vehicle=_vehicle_text(record),
        date=format_date_br(date_iso),
        status=html.escape(status),
        extra=extra,
        rows=_rows(items),
        discount=format_brl(record.get("discount_cents") or 0),
        total=format_brl(record["total_cents"]),
    )


def export_service_order_html(db, os_id, destination):
    order = db.get_service_order(os_id)
    if not order:
        raise ValueError("Ordem de serviço não encontrada.")
    extra = ""
    if order.get("problem"):
        extra += f"<p><strong>Problema relatado:</strong> {html.escape(order['problem'])}</p>"
    if order.get("diagnosis"):
        extra += f"<p><strong>Diagnóstico:</strong> {html.escape(order['diagnosis'])}</p>"
    if order.get("mechanic"):
        extra += f"<p><strong>Mecânico responsável:</strong> {html.escape(order['mechanic'])}</p>"
    content = _render(db, f"Ordem de Serviço #{os_id}", order, db.os_items(os_id),
                      order["opened_at"], order["status_label"], extra)
    _write(destination, content)
    return destination


def export_quote_html(db, quote_id, destination):
    quote = db.get_quote(quote_id)
    if not quote:
        raise ValueError("Orçamento não encontrado.")
    extra = f"<p><strong>Validade:</strong> {format_date_br(quote['valid_until'])}</p>"
    if quote.get("notes"):
        extra += f"<p><strong>Observações:</strong> {html.escape(quote['notes'])}</p>"
    content = _render(db, f"Orçamento #{quote_id}", quote, db.quote_items(quote_id),
                      quote["created_at"], quote["status_label"], extra)
    _write(destination, content)
    return destination


def _write(destination, content):
    folder = os.path.dirname(os.path.abspath(destination))
    os.makedirs(folder, exist_ok=True)
    with open(destination, "w", encoding="utf-8") as fh:
        fh.write(content)


# ---------------------------------------------------------------------------
# Orçamento em PDF (para entregar ao cliente)
# ---------------------------------------------------------------------------
import re as _re
import unicodedata as _unicodedata
from datetime import date as _date

from . import pdf as _pdf


def suggested_quote_pdf_filename(db, quote_id) -> str:
    quote = db.get_quote(quote_id)
    name = quote["client_name"] if quote else "Cliente"
    plain = _unicodedata.normalize("NFKD", name)
    plain = "".join(c for c in plain if not _unicodedata.combining(c))
    slug = _re.sub(r"[^A-Za-z0-9]+", "-", plain).strip("-") or "Cliente"
    return f"Orcamento-{int(quote_id):04d}-{slug}.pdf"


def export_quote_pdf(db, quote_id, destination):
    """Gera o orçamento em PDF A4 apresentável para entregar ao cliente."""
    quote = db.get_quote(quote_id)
    if not quote:
        raise ValueError("Orçamento não encontrado.")
    items = db.quote_items(quote_id)
    client = db.get_client(quote["client_id"]) or {}
    vehicle = None
    if quote.get("vehicle_id"):
        vehicle = next((v for v in db.list_vehicles(quote["client_id"])
                        if v["id"] == quote["vehicle_id"]), None)
    settings = db.get_settings()
    workshop = settings.get("workshop_name") or "Minha Oficina"
    workshop_info = " · ".join(
        x for x in (settings.get("workshop_phone", ""),
                    settings.get("workshop_address", ""),
                    settings.get("workshop_document", "")) if x)
    subtotal = sum(round(float(i["qty"]) * i["unit_cents"]) for i in items)
    discount = int(quote.get("discount_cents") or 0)
    total = int(quote["total_cents"])

    doc = _pdf.PdfDocument(f"Orçamento #{quote_id} — {workshop}")
    margin = _pdf.MARGIN
    width = _pdf.PAGE_WIDTH - 2 * margin

    def continuation(d):
        y = _pdf.brand_header(d, workshop, workshop_info, "ORÇAMENTO")
        d.text(margin, y + 8, f"Orçamento nº {int(quote_id):04d} (continuação)",
               size=12, bold=True, color=_pdf.NAVY_SOFT)
        return y + 26

    y = _pdf.brand_header(doc, workshop, workshop_info, "ORÇAMENTO")
    doc.text(margin, y + 18, "ORÇAMENTO", size=22, bold=True,
             color=_pdf.NAVY_SOFT)
    meta_x = _pdf.PAGE_WIDTH - margin
    doc.text(meta_x, y + 8, f"Nº {int(quote_id):04d}", size=13, bold=True,
             color=_pdf.ORANGE_DARK, align="right")
    doc.text(meta_x, y + 26,
             f"Emitido em {format_date_br(quote['created_at'])}",
             size=9.5, color=_pdf.TEXT_SECONDARY, align="right")
    doc.text(meta_x, y + 41,
             f"Válido até {format_date_br(quote['valid_until'])}",
             size=9.5, color=_pdf.TEXT_SECONDARY, align="right")
    doc.text(meta_x, y + 56, f"Status: {quote['status_label']}", size=9.5,
             bold=True, color=_pdf.TEXT_SECONDARY, align="right")
    y += 72

    # Cartões cliente / veículo
    card_w = (width - 12) / 2
    client_lines = [quote["client_name"]]
    for value in (client.get("phone"), client.get("email"),
                  client.get("document"), client.get("address")):
        if value:
            client_lines.append(str(value))
    vehicle_lines = []
    if vehicle:
        name = " ".join(str(p) for p in (
            vehicle.get("brand"), vehicle.get("model"), vehicle.get("year"))
            if p)
        if name:
            vehicle_lines.append(name)
        if vehicle.get("plate"):
            vehicle_lines.append(f"Placa: {vehicle['plate']}")
        extra = " · ".join(str(p) for p in (
            vehicle.get("color"),
            f"{vehicle['km']} km" if vehicle.get("km") else "") if p)
        if extra:
            vehicle_lines.append(extra)
    if not vehicle_lines:
        vehicle_lines = ["—"]
    card_h = 30 + max(len(client_lines), len(vehicle_lines)) * 15
    for index, (title, lines) in enumerate(
            (("CLIENTE", client_lines), ("VEÍCULO", vehicle_lines))):
        x = margin + index * (card_w + 12)
        doc.rect(x, y, card_w, card_h, fill=_pdf.CARD_BG, stroke=_pdf.BORDER)
        doc.rect(x, y, 4, card_h, fill=_pdf.ORANGE if index == 0 else _pdf.NAVY_SOFT)
        doc.text(x + 14, y + 19, title, size=8.5, bold=True,
                 color=_pdf.TEXT_MUTED)
        line_y = y + 37
        for position, line in enumerate(lines):
            doc.wrapped(x + 14, line_y - 10, line, card_w - 26,
                        size=10.5 if position == 0 else 9.5,
                        bold=(position == 0),
                        color=_pdf.TEXT if position == 0 else _pdf.TEXT_SECONDARY,
                        leading=15)
            line_y += 15
    y += card_h + 18

    doc.text(margin, y + 6, "Itens do orçamento", size=12, bold=True,
             color=_pdf.NAVY_SOFT)
    y += 16
    rows = [[
        item["description"],
        f"{float(item['qty']):g}".replace(".", ","),
        format_brl(item["unit_cents"]),
        format_brl(round(float(item["qty"]) * item["unit_cents"])),
    ] for item in items]
    if rows:
        y = doc.table(
            margin, y, width,
            [("Descrição", 3.8, "left"), ("Qtd.", 0.8, "center"),
             ("Valor unitário", 1.4, "right"), ("Subtotal", 1.4, "right")],
            rows, on_new_page=continuation)
    else:
        doc.rect(margin, y, width, 44, fill=_pdf.CARD_BG, stroke=_pdf.BORDER)
        doc.text(_pdf.PAGE_WIDTH / 2, y + 28,
                 "Nenhum item neste orçamento ainda.", size=10.5,
                 color=_pdf.TEXT_SECONDARY, align="center")
        y += 44

    # Totais
    totals_w = 250
    totals_x = _pdf.PAGE_WIDTH - margin - totals_w
    if y + 96 > _pdf.PAGE_HEIGHT - 150:
        doc.new_page()
        y = continuation(doc)
    y += 14
    doc.text(totals_x, y + 10, "Subtotal", size=10.5,
             color=_pdf.TEXT_SECONDARY)
    doc.text(_pdf.PAGE_WIDTH - margin, y + 10, format_brl(subtotal),
             size=10.5, align="right")
    y += 20
    doc.text(totals_x, y + 10, "Desconto", size=10.5,
             color=_pdf.TEXT_SECONDARY)
    doc.text(_pdf.PAGE_WIDTH - margin, y + 10,
             f"- {format_brl(discount)}" if discount else format_brl(0),
             size=10.5, align="right")
    y += 18
    doc.rect(totals_x, y, totals_w, 38, fill=_pdf.NAVY)
    doc.text(totals_x + 14, y + 25, "TOTAL", size=12, bold=True,
             color=_pdf.WHITE)
    doc.text(_pdf.PAGE_WIDTH - margin - 14, y + 25, format_brl(total),
             size=14, bold=True, color="#F5B27D", align="right")
    y += 58

    conditions = []
    if quote.get("notes"):
        conditions.append(f"Observações: {quote['notes']}")
    conditions.append(
        f"Orçamento válido até {format_date_br(quote['valid_until'])}. "
        "Serviços ou peças adicionais, se necessários, só serão executados "
        "com autorização prévia do cliente e podem alterar o valor final.")
    conditions.append(
        "Forma e prazo de pagamento a combinar na aprovação deste orçamento.")
    needed = 24 + sum(len(_pdf.wrap_text(c, width, 9.5)) * 14
                      for c in conditions) + 78
    if y + needed > _pdf.PAGE_HEIGHT - 52:
        doc.new_page()
        y = continuation(doc) + 8
    doc.text(margin, y + 8, "Condições", size=11, bold=True,
             color=_pdf.NAVY_SOFT)
    y += 16
    for condition in conditions:
        y = doc.wrapped(margin, y, f"•  {condition}", width, size=9.5,
                        color=_pdf.TEXT_SECONDARY, leading=14) + 3

    y += 34
    sign_w = (width - 40) / 2
    for index, caption in enumerate(
            (f"Aprovação do cliente — {quote['client_name']}",
             f"{workshop} — responsável")):
        x = margin + index * (sign_w + 40)
        doc.line(x, y, x + sign_w, y, color=_pdf.TEXT_MUTED)
        doc.wrapped(x, y + 5, caption, sign_w, size=8.5,
                    color=_pdf.TEXT_MUTED, leading=12, align="center")
    doc.save(destination,
             footer=f"C4 Auto Center · Orçamento nº {int(quote_id):04d} · "
                    f"Gerado em {format_date_br(_date.today().isoformat())}")
    return destination
