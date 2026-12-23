"""Utilidades de formatação e validação (moeda BRL, datas, horários, placas)."""
from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta


class ValidationError(ValueError):
    """Erro de validação com mensagem pronta para mostrar ao usuário.

    ``field`` (opcional) é a chave do campo do formulário com problema,
    para a tela focar nele sem fechar nem perder o que foi digitado.
    """

    def __init__(self, message, field=None):
        super().__init__(message)
        self.field = field


def format_brl(cents: int | float | None) -> str:
    """Formata centavos como moeda brasileira: 123456 -> 'R$ 1.234,56'."""
    value = int(round(cents or 0))
    sign = "-" if value < 0 else ""
    value = abs(value)
    reais, cent = divmod(value, 100)
    grouped = f"{reais:,}".replace(",", ".")
    return f"{sign}R$ {grouped},{cent:02d}"


def parse_money(text: str | int | float | None, field: str = "Valor",
                field_key: str | None = None) -> int:
    """Converte texto monetário ('1.234,56', '1234.56', 'R$ 80') em centavos."""
    if text is None or (isinstance(text, str) and not text.strip()):
        return 0
    if isinstance(text, (int, float)):
        if not math.isfinite(float(text)):
            raise ValidationError(
                f"{field}: '{text}' não é um valor válido. Lance só "
                "números, ex.: 180,00.", field=field_key)
        return int(round(float(text) * 100))
    cleaned = str(text).strip().replace("R$", "").replace(" ", "")
    if not cleaned:
        return 0
    negative = cleaned.startswith("-")
    cleaned = cleaned.lstrip("-+")
    if "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    try:
        value = float(cleaned)
        if not math.isfinite(value):
            raise ValueError
    except ValueError:
        raise ValidationError(
            f"{field}: '{text}' não é um valor válido. Lance só números, "
            "ex.: 180,00 ou 1.234,56 (sem letras).", field=field_key)
    cents = int(round(value * 100))
    return -cents if negative else cents


def parse_date(text: str | date | None, field: str = "Data",
               field_key: str | None = None) -> str:
    """Aceita dd/mm/aaaa ou aaaa-mm-dd e devolve ISO (aaaa-mm-dd)."""
    if isinstance(text, date):
        return text.isoformat()
    if not text or not str(text).strip():
        raise ValidationError(
            f"{field}: informe a data no formato dd/mm/aaaa, "
            "ex.: 20/12/2026.", field=field_key)
    raw = str(text).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValidationError(
        f"{field}: '{text}' não é uma data válida. Use o formato "
        "dd/mm/aaaa, ex.: 20/12/2026.", field=field_key)


def format_date_br(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        return datetime.strptime(str(iso)[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return str(iso)


def parse_time(text: str | None, field: str = "Hora",
               field_key: str | None = None) -> str:
    """Valida e normaliza horário HH:MM (24h)."""
    if not text or not str(text).strip():
        raise ValidationError(
            f"{field}: informe o horário no formato HH:MM, ex.: 09:30.",
            field=field_key)
    raw = str(text).strip().replace("h", ":").rstrip(":")
    parts = raw.split(":")
    try:
        hour = int(parts[0])
        minute = int(parts[1]) if len(parts) > 1 else 0
    except (ValueError, IndexError):
        raise ValidationError(
            f"{field}: '{text}' não é um horário válido. Use HH:MM "
            "(24 horas), ex.: 09:30 ou 14:00.", field=field_key)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValidationError(
            f"{field}: '{text}' não é um horário válido. Use HH:MM "
            "(24 horas), ex.: 09:30 ou 14:00.", field=field_key)
    return f"{hour:02d}:{minute:02d}"


def time_to_minutes(hhmm: str) -> int:
    hour, minute = hhmm.split(":")
    return int(hour) * 60 + int(minute)


def add_minutes(hhmm: str, minutes: int) -> str:
    total = time_to_minutes(hhmm) + int(minutes)
    return f"{total // 60:02d}:{total % 60:02d}"


_PLATE_RE = re.compile(r"^[A-Z]{3}-?\d[A-Z0-9]\d{2}$")


def normalize_plate(text: str | None) -> str:
    """Normaliza placa (antiga ABC-1234 ou Mercosul ABC1D23)."""
    if not text or not str(text).strip():
        raise ValidationError(
            "Placa: informe a placa do veículo, ex.: ABC-1234 ou ABC1D23.",
            field="plate")
    plate = str(text).strip().upper().replace(" ", "")
    if not _PLATE_RE.match(plate):
        raise ValidationError(
            f"Placa: '{text}' não é uma placa válida. Lance no formato "
            "ABC-1234 (antiga) ou ABC1D23 (Mercosul).", field="plate")
    if len(plate) == 7 and plate[3].isdigit() and plate[4].isdigit():
        plate = f"{plate[:3]}-{plate[3:]}"
    return plate


def parse_int(text, field: str, minimum: int | None = None,
              field_key: str | None = None) -> int:
    if text is None or (isinstance(text, str) and not text.strip()):
        value = 0
    else:
        try:
            value = int(str(text).strip().replace(".", ""))
        except ValueError:
            raise ValidationError(
                f"{field}: '{text}' não é um número inteiro. Lance só "
                "números, sem letras nem vírgula, ex.: 60.",
                field=field_key)
    if minimum is not None and value < minimum:
        raise ValidationError(
            f"{field}: deve ser no mínimo {minimum} (você lançou {value}).",
            field=field_key)
    return value


def today_iso() -> str:
    return date.today().isoformat()


def month_bounds(iso: str) -> tuple[str, str]:
    d = datetime.strptime(iso[:10], "%Y-%m-%d").date()
    first = d.replace(day=1)
    nxt = (first + timedelta(days=32)).replace(day=1)
    return first.isoformat(), (nxt - timedelta(days=1)).isoformat()


def parse_qty(text, field: str = "Quantidade") -> float:
    """Quantidade de item: aceita 1, 2, 0,5 etc.; recusa texto/zero."""
    raw = str(text or "").strip().replace(",", ".")
    try:
        value = float(raw)
    except ValueError:
        raise ValidationError(
            f"{field}: '{text}' não é uma quantidade válida. Lance um "
            "número maior que zero, ex.: 1 ou 0,5.", field="qty")
    if not math.isfinite(value) or value <= 0 or value > 1_000_000:
        raise ValidationError(
            f"{field}: deve ser maior que zero, ex.: 1 ou 0,5.", field="qty")
    return round(value, 3)


def parse_stock(text, field: str = "Estoque", field_key=None) -> float:
    """Estoque fracionado: aceita 0, 10, 2,5; recusa negativo/infinito."""
    raw = str(text if text is not None else "").strip().replace(",", ".")
    if not raw:
        return 0.0
    try:
        value = float(raw)
    except ValueError:
        raise ValidationError(
            f"{field}: '{text}' não é uma quantidade válida. Lance "
            "um número maior ou igual a zero, ex.: 10 ou 2,5.",
            field=field_key)
    if not math.isfinite(value) or value < 0 or value > 1_000_000:
        raise ValidationError(
            f"{field}: não pode ser negativo. Lance 0 ou um número, "
            "ex.: 10 ou 2,5.", field=field_key)
    return round(value, 3)
