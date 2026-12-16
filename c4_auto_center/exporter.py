"""Documentos em PDF da ordem de serviço e do orçamento.

Os dois documentos compartilham a mesma identidade visual e o escritor de
PDF próprio do sistema. Não há exportação em HTML: o arquivo entregue ou
impresso é sempre o PDF gerado a partir do registro selecionado.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date

from . import pdf as _pdf
from .utils import format_brl, format_date_br


def _slug(name) -> str:
    plain = unicodedata.normalize("NFKD", str(name or "Cliente"))
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return re.sub(r"[^A-Za-z0-9]+", "-", plain).strip("-") or "Cliente"


def _workshop(db):
    settings = db.get_settings()
    name = settings.get("workshop_name") or "Minha Oficina"
    info = " · ".join(
        str(x) for x in (settings.get("workshop_phone", ""),
                         settings.get("workshop_address", ""),
                         settings.get("workshop_document", "")) if x)
    return name, info


def _client_and_vehicle(db, client_id, vehicle_id):
    client = db.get_client(client_id) or {}
    vehicle = None
    if vehicle_id:
        vehicle = next((v for v in db.list_vehicles(client_id)
                        if v["id"] == vehicle_id), None)
    return client, vehicle


def _vehicle_lines(vehicle):
    if not vehicle:
        return ["—"]
    lines = []
    name = " ".join(str(p) for p in (
        vehicle.get("brand"), vehicle.get("model"), vehicle.get("year")) if p)
    if name:
        lines.append(name)
    if vehicle.get("plate"):
        lines.append(f"Placa: {vehicle['plate']}")
    extra = " · ".join(str(p) for p in (
        vehicle.get("color"),
        f"{vehicle['km']} km" if vehicle.get("km") else "") if p)
    if extra:
        lines.append(extra)
    return lines or ["—"]


def _client_lines(record, client):
    lines = [record["client_name"]]
    for value in (client.get("phone") or record.get("client_phone"),
                  client.get("email"), client.get("document"),
                  client.get("address")):
        if value:
            lines.append(str(value))
    return lines


def _wrapped_line_count(lines, width):
    total = 0
    for index, line in enumerate(lines):
        total += len(_pdf.wrap_text(
            line, width, 10.5 if index == 0 else 9.5, bold=(index == 0)))
    return max(1, total)


def _draw_cards(doc, y, client_lines, vehicle_lines):
    margin = _pdf.MARGIN
    width = _pdf.PAGE_WIDTH - 2 * margin
    card_w = (width - 12) / 2
    counts = [_wrapped_line_count(lines, card_w - 26)
              for lines in (client_lines, vehicle_lines)]
    card_h = 30 + max(counts) * 15
    for index, (title, lines) in enumerate(
            (("CLIENTE", client_lines), ("VEÍCULO", vehicle_lines))):
        x = margin + index * (card_w + 12)
        doc.rect(x, y, card_w, card_h, fill=_pdf.CARD_BG, stroke=_pdf.BORDER)
        doc.rect(x, y, 4, card_h,
                 fill=_pdf.ORANGE if index == 0 else _pdf.NAVY_SOFT)
        doc.text(x + 14, y + 19, title, size=8.5, bold=True,
                 color=_pdf.TEXT_MUTED)
        line_y = y + 27
        for position, line in enumerate(lines):
            line_y = doc.wrapped(
                x + 14, line_y, line, card_w - 26,
                size=10.5 if position == 0 else 9.5,
                bold=(position == 0),
                color=_pdf.TEXT if position == 0 else _pdf.TEXT_SECONDARY,
                leading=15)
    return y + card_h + 18


def _export_document_pdf(destination, *, workshop, workshop_info, label,
                         heading, number, meta_lines, client_lines,
                         vehicle_lines, intro_sections, items_heading,
                         columns, rows, empty_text, subtotal, discount,
                         total, notes_heading, notes, signatures, footer):
    """Monta um documento A4 no padrão visual do C4 Auto Center."""
    doc = _pdf.PdfDocument(f"{heading.title()} nº {number:04d} — {workshop}")
    margin = _pdf.MARGIN
    width = _pdf.PAGE_WIDTH - 2 * margin

    def continuation(document):
        y = _pdf.brand_header(document, workshop, workshop_info, label)
        document.text(
            margin, y + 8,
            f"{heading.title()} nº {number:04d} (continuação)",
            size=12, bold=True, color=_pdf.NAVY_SOFT)
        return y + 26

    y = _pdf.brand_header(doc, workshop, workshop_info, label)
    # Títulos longos (ORDEM DE SERVIÇO) usam fonte um pouco menor para não
    # invadir a coluna de metadados da direita.
    title_size = 22 if len(heading) <= 12 else 19
    doc.text(margin, y + 18, heading, size=title_size, bold=True,
             color=_pdf.NAVY_SOFT)
    meta_x = _pdf.PAGE_WIDTH - margin
    doc.text(meta_x, y + 8, f"Nº {number:04d}", size=13, bold=True,
             color=_pdf.ORANGE_DARK, align="right")
    meta_y = y + 26
    for line in meta_lines:
        doc.text(meta_x, meta_y, line, size=9.5,
                 color=_pdf.TEXT_SECONDARY, align="right")
        meta_y += 15
    y += max(72, meta_y - y + 8)

    y = _draw_cards(doc, y, client_lines, vehicle_lines)

    for title, paragraphs in intro_sections:
        paragraphs = [str(p) for p in paragraphs if p]
        if not paragraphs:
            continue
        needed = 24 + sum(
            len(_pdf.wrap_text(p, width, 9.5)) * 14 + 3 for p in paragraphs)
        if y + needed > _pdf.PAGE_HEIGHT - 70:
            doc.new_page()
            y = continuation(doc) + 8
        doc.text(margin, y + 6, title, size=12, bold=True,
                 color=_pdf.NAVY_SOFT)
        y += 16
        for paragraph in paragraphs:
            y = doc.wrapped(margin, y, paragraph, width, size=9.5,
                            color=_pdf.TEXT_SECONDARY, leading=14) + 3
        y += 10

    if y + 90 > _pdf.PAGE_HEIGHT - 70:
        doc.new_page()
        y = continuation(doc) + 8
    doc.text(margin, y + 6, items_heading, size=12, bold=True,
             color=_pdf.NAVY_SOFT)
    y += 16
    if rows:
        y = doc.table(margin, y, width, columns, rows,
                      on_new_page=continuation)
    else:
        doc.rect(margin, y, width, 44, fill=_pdf.CARD_BG, stroke=_pdf.BORDER)
        doc.text(_pdf.PAGE_WIDTH / 2, y + 28, empty_text, size=10.5,
                 color=_pdf.TEXT_SECONDARY, align="center")
        y += 44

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

    notes = [str(note) for note in notes if note]
    if notes:
        needed = 24 + sum(
            len(_pdf.wrap_text(note, width, 9.5)) * 14 + 3
            for note in notes) + 78
        if y + needed > _pdf.PAGE_HEIGHT - 52:
            doc.new_page()
            y = continuation(doc) + 8
        doc.text(margin, y + 8, notes_heading, size=11, bold=True,
                 color=_pdf.NAVY_SOFT)
        y += 16
        for note in notes:
            y = doc.wrapped(margin, y, f"•  {note}", width, size=9.5,
                            color=_pdf.TEXT_SECONDARY, leading=14) + 3

    if y + 92 > _pdf.PAGE_HEIGHT - 52:
        doc.new_page()
        y = continuation(doc) + 20
    y += 34
    sign_w = (width - 40) / 2
    for index, caption in enumerate(signatures):
        x = margin + index * (sign_w + 40)
        doc.line(x, y, x + sign_w, y, color=_pdf.TEXT_MUTED)
        doc.wrapped(x, y + 5, caption, sign_w, size=8.5,
                    color=_pdf.TEXT_MUTED, leading=12, align="center")
    doc.save(destination, footer=footer)
    return destination


def _item_rows(items, include_kind=False):
    rows = []
    for item in items:
        qty = float(item["qty"])
        row = []
        if include_kind:
            row.append("Serviço" if item.get("kind") == "servico" else "Peça")
        row.extend([
            item["description"],
            f"{qty:g}".replace(".", ","),
            format_brl(item["unit_cents"]),
            format_brl(round(qty * item["unit_cents"])),
        ])
        rows.append(row)
    return rows


def _subtotal(items):
    return sum(round(float(item["qty"]) * item["unit_cents"])
               for item in items)


# ---------------------------------------------------------------------------
# Ordem de serviço em PDF
# ---------------------------------------------------------------------------

def suggested_service_order_pdf_filename(db, os_id) -> str:
    order = db.get_service_order(os_id)
    name = order["client_name"] if order else "Cliente"
    return f"OS-{int(os_id):04d}-{_slug(name)}.pdf"


def export_service_order_pdf(db, os_id, destination):
    """Gera a ordem de serviço em PDF A4 para entregar/imprimir."""
    order = db.get_service_order(os_id)
    if not order:
        raise ValueError("Ordem de serviço não encontrada.")
    items = db.os_items(os_id)
    client, vehicle = _client_and_vehicle(
        db, order["client_id"], order.get("vehicle_id"))
    workshop, workshop_info = _workshop(db)

    meta = [f"Abertura: {format_date_br(order['opened_at'])}"]
    if order.get("delivered_at"):
        meta.append(f"Entrega: {format_date_br(order['delivered_at'])}")
    meta.append(f"Status: {order['status_label']}")

    details = []
    if order.get("problem"):
        details.append(f"Problema relatado: {order['problem']}")
    if order.get("diagnosis"):
        details.append(f"Diagnóstico: {order['diagnosis']}")
    attendance = []
    if order.get("mechanic"):
        attendance.append(f"Mecânico responsável: {order['mechanic']}")
    if order.get("km"):
        attendance.append(f"KM do veículo: {int(order['km']):,}".replace(
            ",", "."))
    if attendance:
        details.append(" · ".join(attendance))
    if not details:
        details = ["—"]

    notes = [
        "Serviços ou peças adicionais, se necessários, só serão executados "
        "com autorização prévia do cliente e podem alterar o valor final.",
        "Confira os itens e o total desta ordem de serviço. Em caso de "
        "dúvida, fale com a oficina antes da retirada do veículo.",
    ]

    return _export_document_pdf(
        destination,
        workshop=workshop,
        workshop_info=workshop_info,
        label="ORDEM DE SERVIÇO",
        heading="ORDEM DE SERVIÇO",
        number=int(os_id),
        meta_lines=meta,
        client_lines=_client_lines(order, client),
        vehicle_lines=_vehicle_lines(vehicle),
        intro_sections=[("Atendimento", details)],
        items_heading="Itens da ordem de serviço",
        columns=[("Tipo", 1.0, "center"), ("Descrição", 3.5, "left"),
                 ("Qtd.", 0.7, "center"), ("Valor unitário", 1.3, "right"),
                 ("Subtotal", 1.3, "right")],
        rows=_item_rows(items, include_kind=True),
        empty_text="Nenhum item nesta ordem de serviço ainda.",
        subtotal=_subtotal(items),
        discount=int(order.get("discount_cents") or 0),
        total=int(order["total_cents"]),
        notes_heading="Observações",
        notes=notes,
        signatures=(f"Assinatura do cliente — {order['client_name']}",
                    f"{workshop} — responsável"),
        footer=(f"C4 Auto Center · Ordem de serviço nº {int(os_id):04d} · "
                f"Gerado em {format_date_br(date.today().isoformat())}"),
    )


# ---------------------------------------------------------------------------
# Orçamento em PDF (para entregar ao cliente)
# ---------------------------------------------------------------------------

def suggested_quote_pdf_filename(db, quote_id) -> str:
    quote = db.get_quote(quote_id)
    name = quote["client_name"] if quote else "Cliente"
    return f"Orcamento-{int(quote_id):04d}-{_slug(name)}.pdf"


def export_quote_pdf(db, quote_id, destination):
    """Gera o orçamento em PDF A4 apresentável para entregar ao cliente."""
    quote = db.get_quote(quote_id)
    if not quote:
        raise ValueError("Orçamento não encontrado.")
    items = db.quote_items(quote_id)
    client, vehicle = _client_and_vehicle(
        db, quote["client_id"], quote.get("vehicle_id"))
    workshop, workshop_info = _workshop(db)

    conditions = []
    if quote.get("notes"):
        conditions.append(f"Observações: {quote['notes']}")
    conditions.append(
        f"Orçamento válido até {format_date_br(quote['valid_until'])}. "
        "Serviços ou peças adicionais, se necessários, só serão executados "
        "com autorização prévia do cliente e podem alterar o valor final.")
    conditions.append(
        "Forma e prazo de pagamento a combinar na aprovação deste orçamento.")

    return _export_document_pdf(
        destination,
        workshop=workshop,
        workshop_info=workshop_info,
        label="ORÇAMENTO",
        heading="ORÇAMENTO",
        number=int(quote_id),
        meta_lines=[
            f"Emitido em {format_date_br(quote['created_at'])}",
            f"Válido até {format_date_br(quote['valid_until'])}",
            f"Status: {quote['status_label']}",
        ],
        client_lines=_client_lines(quote, client),
        vehicle_lines=_vehicle_lines(vehicle),
        intro_sections=[],
        items_heading="Itens do orçamento",
        columns=[("Descrição", 3.8, "left"), ("Qtd.", 0.8, "center"),
                 ("Valor unitário", 1.4, "right"),
                 ("Subtotal", 1.4, "right")],
        rows=_item_rows(items),
        empty_text="Nenhum item neste orçamento ainda.",
        subtotal=_subtotal(items),
        discount=int(quote.get("discount_cents") or 0),
        total=int(quote["total_cents"]),
        notes_heading="Condições",
        notes=conditions,
        signatures=(f"Aprovação do cliente — {quote['client_name']}",
                    f"{workshop} — responsável"),
        footer=(f"C4 Auto Center · Orçamento nº {int(quote_id):04d} · "
                f"Gerado em {format_date_br(date.today().isoformat())}"),
    )
