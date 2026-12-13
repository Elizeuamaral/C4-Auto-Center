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
