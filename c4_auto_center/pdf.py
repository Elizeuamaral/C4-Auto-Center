"""Escritor de PDF mínimo, só com a biblioteca padrão.

Gera documentos A4 apresentáveis (orçamento para o cliente e relatórios)
sem nenhuma dependência externa. Usa as fontes Helvetica/Helvetica-Bold
embutidas em todo leitor de PDF, com codificação WinAnsi (acentos do
português corretos). O conteúdo fica sem compressão de propósito: o texto
continua extraível/pesquisável e o arquivo segue pequeno para esses usos.

Coordenadas da API: origem no canto superior esquerdo, em pontos (pt),
como nas telas — a conversão para o sistema do PDF é interna.
"""
from __future__ import annotations

import os
import unicodedata

PAGE_WIDTH = 595.28   # A4
PAGE_HEIGHT = 841.89
MARGIN = 42.0

NAVY = "#141F2E"
NAVY_SOFT = "#1E2E44"
ORANGE = "#E86A17"
ORANGE_DARK = "#B84F0B"
TEXT = "#1B2836"
TEXT_SECONDARY = "#54687E"
TEXT_MUTED = "#7C8DA1"
BORDER = "#D9E1EA"
ROW_ALT = "#F7F9FC"
CARD_BG = "#F4F7FA"
WHITE = "#FFFFFF"

# Larguras da Helvetica (unidades/1000) para os caracteres imprimíveis ASCII.
_WIDTHS = {}
_ascii_widths = (
    278, 278, 278, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333,
    278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278,
    584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278,
    500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944,
    667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556,
    278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500,
    278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
)
for _code, _width in zip(range(32, 127), _ascii_widths):
    _WIDTHS[chr(_code)] = _width
_WIDTHS.update({"—": 1000, "–": 556, "•": 350, "·": 278, "“": 333, "”": 333,
                "‘": 222, "’": 222, "…": 1000, "€": 556})


def _char_width(char: str) -> int:
    if char in _WIDTHS:
        return _WIDTHS[char]
    base = unicodedata.normalize("NFKD", char)
    base = "".join(c for c in base if not unicodedata.combining(c))
    if base and base[0] in _WIDTHS:
        return _WIDTHS[base[0]]
    return 556


def text_width(text: str, size: float, bold: bool = False) -> float:
    factor = 1.02 if bold else 1.0
    return sum(_char_width(c) for c in str(text)) * size / 1000.0 * factor


def wrap_text(text: str, max_width: float, size: float, bold: bool = False):
    """Quebra o texto em linhas que cabem em max_width (respeita \\n)."""
    lines = []
    for paragraph in str(text or "").split("\n"):
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = ""
        for word in words:
            # Palavra maior que a coluna: quebra em pedaços que cabem.
            while text_width(word, size, bold) > max_width and len(word) > 1:
                cut = max(1, int(len(word) * max_width
                                 / text_width(word, size, bold)))
                while cut > 1 and text_width(word[:cut], size, bold) > max_width:
                    cut -= 1
                if current:
                    lines.append(current)
                    current = ""
                lines.append(word[:cut])
                word = word[cut:]
            candidate = f"{current} {word}".strip()
            if text_width(candidate, size, bold) <= max_width:
                current = candidate
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
    return lines or [""]


def _rgb(color: str) -> str:
    color = color.lstrip("#")
    r, g, b = (int(color[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return f"{r:.3f} {g:.3f} {b:.3f}"


def _escape(text: str) -> bytes:
    raw = str(text).encode("cp1252", "replace")
    return (raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(")
            .replace(b")", b"\\)"))


class PdfDocument:
    """Documento PDF A4 com desenho simples (texto, retângulos, linhas)."""

    def __init__(self, title: str = "C4 Auto Center"):
        self.title = title
        self.pages: list[list[bytes]] = []
        self._ops: list[bytes] = []
        self.new_page()

    # ---------- páginas ----------
    def new_page(self):
        self._ops = []
        self.pages.append(self._ops)

    @property
    def page_count(self) -> int:
        return len(self.pages)

    # ---------- primitivas (y medido a partir do topo) ----------
    def _y(self, y_top: float) -> float:
        return PAGE_HEIGHT - y_top

    def rect(self, x, y, width, height, fill=None, stroke=None, line_width=0.8):
        ops = []
        if fill:
            ops.append(f"{_rgb(fill)} rg".encode())
        if stroke:
            ops.append(f"{_rgb(stroke)} RG {line_width:.2f} w".encode())
        mode = "B" if (fill and stroke) else ("f" if fill else "S")
        ops.append(
            f"{x:.2f} {self._y(y + height):.2f} {width:.2f} {height:.2f} re {mode}"
            .encode())
        self._ops.extend(ops)

    def line(self, x1, y1, x2, y2, color=BORDER, line_width=0.8):
        self._ops.append(f"{_rgb(color)} RG {line_width:.2f} w".encode())
        self._ops.append(
            f"{x1:.2f} {self._y(y1):.2f} m {x2:.2f} {self._y(y2):.2f} l S".encode())

    def text(self, x, y, text, size=10, bold=False, color=TEXT, align="left"):
        """Desenha uma linha; y é a linha de base a partir do topo."""
        text = str(text)
        if align == "right":
            x -= text_width(text, size, bold)
        elif align == "center":
            x -= text_width(text, size, bold) / 2.0
        font = "F2" if bold else "F1"
        self._ops.append(f"{_rgb(color)} rg".encode())
        self._ops.append(
            b"BT /" + font.encode() + f" {size:.1f} Tf {x:.2f} {self._y(y):.2f} Td ("
            .encode() + _escape(text) + b") Tj ET")

    def wrapped(self, x, y, text, max_width, size=10, bold=False, color=TEXT,
                leading=None, align="left"):
        """Desenha texto quebrado; devolve o y logo abaixo do bloco."""
        leading = leading or size * 1.35
        for line in wrap_text(text, max_width, size, bold):
            if line:
                line_x = x
                if align == "right":
                    line_x = x + max_width
                elif align == "center":
                    line_x = x + max_width / 2.0
                self.text(line_x, y + size, line, size=size, bold=bold,
                          color=color, align=align)
            y += leading
        return y

    # ---------- tabela ----------
    def table(self, x, y, width, columns, rows, header_fill=NAVY_SOFT,
              font_size=9, header_size=8.5, row_backgrounds=None,
              total_row=None, on_new_page=None, bottom_limit=None):
        """Tabela com quebra de página e cabeçalho repetido.

        columns: lista de (título, peso, alinhamento). rows: listas de str.
        on_new_page(doc) pode desenhar um cabeçalho de continuação e deve
        devolver o novo y. Devolve o y abaixo da tabela.
        """
        bottom_limit = bottom_limit or (PAGE_HEIGHT - MARGIN - 18)
        total_weight = sum(c[1] for c in columns) or 1
        widths = [width * c[1] / total_weight for c in columns]
        pad_x, pad_y = 6.0, 5.0
        leading = font_size * 1.3

        def cell_lines(row):
            return [wrap_text(str(value), widths[i] - 2 * pad_x, font_size)
                    for i, value in enumerate(row)]

        def draw_header(at_y):
            wrapped = [wrap_text(title.upper(), col_width - 2 * pad_x,
                                 header_size, bold=True)
                       for (title, _w, _a), col_width in zip(columns, widths)]
            height = max(22, max(len(lines) for lines in wrapped) * 11 + 11)
            self.rect(x, at_y, width, height, fill=header_fill)
            cursor = x
            for (_title, _weight, align), col_width, lines in zip(
                    columns, widths, wrapped):
                for index, line in enumerate(lines):
                    base_y = at_y + 15 + index * 11
                    if align == "right":
                        self.text(cursor + col_width - pad_x, base_y, line,
                                  size=header_size, bold=True, color=WHITE,
                                  align="right")
                    elif align == "center":
                        self.text(cursor + col_width / 2, base_y, line,
                                  size=header_size, bold=True, color=WHITE,
                                  align="center")
                    else:
                        self.text(cursor + pad_x, base_y, line,
                                  size=header_size, bold=True, color=WHITE)
                cursor += col_width
            return at_y + height

        def draw_row(at_y, row, background, bold=False, color=TEXT):
            wrapped_cells = cell_lines(row)
            height = max(len(c) for c in wrapped_cells) * leading + 2 * pad_y
            if background:
                self.rect(x, at_y, width, height, fill=background)
            cursor = x
            for (_title, _weight, align), col_width, lines in zip(
                    columns, widths, wrapped_cells):
                for index, line in enumerate(lines):
                    base_y = at_y + pad_y + font_size + index * leading
                    if align == "right":
                        self.text(cursor + col_width - pad_x, base_y, line,
                                  size=font_size, bold=bold, color=color,
                                  align="right")
                    elif align == "center":
                        self.text(cursor + col_width / 2, base_y, line,
                                  size=font_size, bold=bold, color=color,
                                  align="center")
                    else:
                        self.text(cursor + pad_x, base_y, line,
                                  size=font_size, bold=bold, color=color)
                cursor += col_width
            self.line(x, at_y + height, x + width, at_y + height)
            return at_y + height

        y = draw_header(y)
        for index, row in enumerate(rows):
            height = max(len(c) for c in cell_lines(row)) * leading + 2 * pad_y
            if y + height > bottom_limit:
                self.new_page()
                y = on_new_page(self) if on_new_page else MARGIN
                y = draw_header(y)
            background = None
            if row_backgrounds and index < len(row_backgrounds):
                background = row_backgrounds[index]
            elif index % 2 == 1:
                background = ROW_ALT
            y = draw_row(y, row, background)
        if total_row:
            height = max(len(c) for c in cell_lines(total_row)) * leading + 2 * pad_y
            if y + height > bottom_limit:
                self.new_page()
                y = on_new_page(self) if on_new_page else MARGIN
                y = draw_header(y)
            y = draw_row(y, total_row, "#FFF4EA", bold=True, color=ORANGE_DARK)
        # Moldura externa da tabela (último trecho desenhado).
        self.rect(x, y - 0.8, width, 0.8, fill=BORDER)
        return y

    # ---------- gravação ----------
    def save(self, destination: str, footer: str | None = None):
        if footer:
            total = len(self.pages)
            for index, ops in enumerate(self.pages, start=1):
                self._ops = ops
                self.line(MARGIN, PAGE_HEIGHT - 34, PAGE_WIDTH - MARGIN,
                          PAGE_HEIGHT - 34)
                self.text(MARGIN, PAGE_HEIGHT - 22, footer, size=8,
                          color=TEXT_MUTED)
                self.text(PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 22,
                          f"Página {index} de {total}", size=8,
                          color=TEXT_MUTED, align="right")
        objects: list[bytes] = []

        def add(body: bytes) -> int:
            objects.append(body)
            return len(objects)  # número do objeto (1-based)

        font_regular = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica"
                           b" /Encoding /WinAnsiEncoding >>")
        font_bold = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold"
                        b" /Encoding /WinAnsiEncoding >>")
        page_ids = []
        content_ids = []
        for ops in self.pages:
            stream = b"\n".join(ops)
            content_ids.append(add(b"<< /Length " + str(len(stream)).encode()
                                   + b" >>\nstream\n" + stream + b"\nendstream"))
            page_ids.append(None)  # preenchido abaixo (precisa do pai)
        pages_id = len(objects) + len(self.pages) + 1
        for index, content_id in enumerate(content_ids):
            body = (
                f"<< /Type /Page /Parent {pages_id} 0 R "
                f"/MediaBox [0 0 {PAGE_WIDTH:.2f} {PAGE_HEIGHT:.2f}] "
                f"/Resources << /Font << /F1 {font_regular} 0 R "
                f"/F2 {font_bold} 0 R >> >> /Contents {content_id} 0 R >>"
            ).encode()
            page_ids[index] = add(body)
        kids = " ".join(f"{pid} 0 R" for pid in page_ids)
        actual_pages_id = add(f"<< /Type /Pages /Kids [{kids}] "
                              f"/Count {len(page_ids)} >>".encode())
        assert actual_pages_id == pages_id
        catalog_id = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode())
        info_id = add(b"<< /Title (" + _escape(self.title)
                      + b") /Creator (C4 Auto Center) >>")

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for number, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
        xref_at = len(out)
        out += f"xref\n0 {len(objects) + 1}\n".encode()
        out += b"0000000000 65535 f \n"
        for offset in offsets:
            out += f"{offset:010d} 00000 n \n".encode()
        out += (f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R "
                f"/Info {info_id} 0 R >>\nstartxref\n{xref_at}\n%%EOF\n").encode()

        folder = os.path.dirname(os.path.abspath(destination))
        os.makedirs(folder, exist_ok=True)
        with open(destination, "wb") as fh:
            fh.write(out)
        return destination


def brand_header(doc: PdfDocument, workshop_name: str, workshop_info: str,
                 document_label: str):
    """Cabeçalho marinho com a marca; devolve o y abaixo dele."""
    doc.rect(0, 0, PAGE_WIDTH, 74, fill=NAVY)
    doc.rect(0, 74, PAGE_WIDTH, 4, fill=ORANGE)
    # Marca C4
    doc.rect(MARGIN, 18, 38, 38, fill=ORANGE)
    doc.text(MARGIN + 19, 44, "C4", size=17, bold=True, color=WHITE,
             align="center")
    doc.text(MARGIN + 50, 36, workshop_name or "Oficina", size=16, bold=True,
             color=WHITE)
    doc.text(MARGIN + 50, 54, workshop_info or "Gestão para oficinas",
             size=9, color="#B9C7D8")
    doc.text(PAGE_WIDTH - MARGIN, 36, "C4 AUTO CENTER", size=10, bold=True,
             color=WHITE, align="right")
    doc.text(PAGE_WIDTH - MARGIN, 54, document_label, size=9,
             color="#F5B27D", align="right")
    return 96.0
