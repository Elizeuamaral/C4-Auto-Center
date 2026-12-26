"""Interface desktop (Tkinter) do C4 Auto Center — somente biblioteca padrão.

v0.6.0: login com usuários criados pelo administrador (CRUD em
Configurações → Usuários e acesso). Demonstração continua sem login.
"""
from __future__ import annotations

import calendar as calendar_module
import json
import os
import subprocess
import sys
import tkinter as tk
import tkinter.font as tkfont
from datetime import date, timedelta
from tkinter import filedialog, messagebox, ttk

from . import __version__
from .database import (OS_COLUMNS, OS_STATUS_LABELS,
                       QUOTE_STATUS_LABELS, RestoreAuditPendingError,
                       format_qty)
from .exporter import (
    export_quote_pdf,
    export_service_order_pdf,
    suggested_quote_pdf_filename,
    suggested_service_order_pdf_filename,
)
from .reports import REPORT_TYPES, build_report, generate_report, suggested_filename
from .updater import apply_update, inspect_package
from .utils import (
    ValidationError,
    format_brl,
    format_date_br,
    month_bounds,
    parse_date,
    parse_int,
    parse_money,
    parse_qty,
    parse_stock,
)

WEEKDAYS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
WEEKDAYS_FULL = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
                 "sexta-feira", "sábado", "domingo"]
MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
          "agosto", "setembro", "outubro", "novembro", "dezembro"]

# ---------------------------------------------------------------------------
# Identidade visual
# ---------------------------------------------------------------------------
SIDEBAR_BG = "#141F2E"        # azul-marinho/grafite
SIDEBAR_HOVER = "#1C2B3F"
SIDEBAR_ACTIVE = "#22344C"
SIDEBAR_TEXT = "#B9C7D8"
SIDEBAR_MUTED = "#7E90A8"
SIDEBAR_FAINT = "#5F738C"
ACCENT = "#E86A17"            # laranja automotivo (cor de destaque única)
ACCENT_HOVER = "#CF5C0E"
ACCENT_PRESSED = "#B84F0B"
ACCENT_TINT = "#FFF4EA"
CONTENT_BG = "#EDF0F4"
CARD_BG = "#FFFFFF"
BORDER = "#D9E1EA"
BORDER_STRONG = "#C3CEDA"
TEXT = "#1B2836"
TEXT_SECONDARY = "#54687E"
TEXT_MUTED = "#7C8DA1"
SELECT_BG = "#FDE3CC"
HEADING_BG = "#1E2E44"
HEADING_HOVER = "#273C59"
ROW_ALT = "#F7F9FC"

# status -> (cor do texto, fundo suave da linha/pílula, cor forte p/ cabeçalhos)
STATUS_STYLES = {
    "aguardando": ("#92400E", "#FFFBEB", "#D97706"),
    "em_execucao": ("#1E40AF", "#EFF6FF", "#2563EB"),
    "aguardando_pecas": ("#5B21B6", "#F5F3FF", "#7C3AED"),
    "pronto": ("#166534", "#F0FDF4", "#16A34A"),
    "entregue": ("#33475E", "#EEF2F7", "#64748B"),
    "cancelada": ("#991B1B", "#FEF2F2", "#DC2626"),
    "rascunho": ("#475569", "#F1F5F9", "#64748B"),
    "enviado": ("#1E40AF", "#EFF6FF", "#2563EB"),
    "aprovado": ("#166534", "#F0FDF4", "#16A34A"),
    "recusado": ("#991B1B", "#FEF2F2", "#DC2626"),
    "vencido": ("#9A3412", "#FFF7ED", "#EA580C"),
    "agendado": ("#1E40AF", "#EFF6FF", "#2563EB"),
    "checkin": ("#166534", "#F0FDF4", "#16A34A"),
    "cancelado": ("#991B1B", "#FEF2F2", "#DC2626"),
    "concluido": ("#33475E", "#EEF2F7", "#64748B"),
    "pago": ("#166534", "#F0FDF4", "#16A34A"),
    "ativo": ("#166534", "#F0FDF4", "#16A34A"),
    "inativo": ("#991B1B", "#FEF2F2", "#DC2626"),
    "aberto": ("#92400E", "#FFFBEB", "#D97706"),
    "estoque_baixo": ("#991B1B", "#FEF2F2", "#DC2626"),
}

PAGES = [
    ("painel", "Painel", "Painel do dia"),
    ("agenda", "Agenda", "Agenda"),
    ("os", "Ordens de serviço", "Ordens de serviço"),
    ("orcamentos", "Orçamentos", "Orçamentos"),
    ("servicos", "Serviços e preços", "Serviços e preços"),
    ("clientes", "Clientes e veículos", "Clientes e veículos"),
    ("pecas", "Peças e estoque", "Peças e estoque"),
    ("financeiro", "Financeiro", "Financeiro"),
    ("relatorios", "Relatórios", "Relatórios"),
    ("config", "Configurações", "Configurações"),
]
PAGE_SUBTITLES = {
    "agenda": "Agendamentos por semana ou mês — clique em um dia para ver os horários",
    "os": "Arraste os cartões ou use os botões de cada ordem de serviço",
    "orcamentos": "Gere o PDF para entregar ao cliente; ao aprovar, a OS é gerada automaticamente",
    "servicos": "Catálogo de serviços e preços da oficina",
    "clientes": "Cadastro de clientes, veículos e histórico de atendimentos",
    "pecas": "Controle de peças, custos, preços de venda e estoque mínimo",
    "financeiro": "Contas a receber geradas na entrega das ordens de serviço",
    "relatorios": "Prévia do período e geração de relatórios em PDF ou planilha (CSV)",
    "config": "Dados da oficina, usuários e acesso, licença, atualização, backup e começar do zero",
}

FONT = "TkDefaultFont"  # substituído em setup_theme() pela melhor fonte disponível


def F(size, bold=False, italic=False):
    style = " ".join(part for part, on in (("bold", bold), ("italic", italic)) if on)
    return (FONT, size, style) if style else (FONT, size)


def setup_theme(root):
    """Escolhe a fonte (Segoe UI no Windows) e estiliza os widgets ttk."""
    global FONT
    families = set(tkfont.families(root))
    for candidate in ("Segoe UI", "Noto Sans", "DejaVu Sans", "Helvetica", "Arial"):
        if candidate in families:
            FONT = candidate
            break
    else:
        FONT = tkfont.nametofont("TkDefaultFont").actual("family")
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        try:
            tkfont.nametofont(name).configure(family=FONT, size=10)
        except tk.TclError:
            pass
    root.option_add("*Font", F(10))
    root.option_add("*TCombobox*Listbox.font", F(10))
    root.option_add("*TCombobox*Listbox.background", CARD_BG)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", SELECT_BG)
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    def flat(name, **kw):
        base = dict(relief="flat", borderwidth=1)
        base.update(kw)
        style.configure(name, **base)

    # Botões
    flat("Primary.TButton", background=ACCENT, foreground="#FFFFFF",
         bordercolor=ACCENT_PRESSED, lightcolor=ACCENT, darkcolor=ACCENT,
         font=F(10, bold=True), padding=(16, 7), focusthickness=1,
         focuscolor="#F5B27D")
    style.map("Primary.TButton",
              background=[("pressed", ACCENT_PRESSED), ("active", ACCENT_HOVER),
                          ("disabled", "#E8C4A8")],
              lightcolor=[("active", ACCENT_HOVER), ("pressed", ACCENT_PRESSED)],
              darkcolor=[("active", ACCENT_HOVER), ("pressed", ACCENT_PRESSED)],
              foreground=[("disabled", "#FFFFFF")])
    flat("Secondary.TButton", background="#F7FAFC", foreground="#24344A",
         bordercolor="#A9BCD2", lightcolor="#F7FAFC", darkcolor="#F7FAFC",
         font=F(10), padding=(14, 7), focusthickness=1, focuscolor="#9DB8D2")
    style.map("Secondary.TButton",
              background=[("pressed", "#DFE7F0"), ("active", "#EDF1F6")],
              lightcolor=[("active", "#EDF1F6"), ("pressed", "#DFE7F0")],
              darkcolor=[("active", "#EDF1F6"), ("pressed", "#DFE7F0")],
              bordercolor=[("active", "#7E97B4")])
    flat("Danger.TButton", background=CARD_BG, foreground="#B42318",
         bordercolor="#E5A49E", lightcolor=CARD_BG, darkcolor=CARD_BG,
         font=F(10), padding=(14, 7), focusthickness=1, focuscolor="#E8A49E")
    style.map("Danger.TButton",
              background=[("pressed", "#FBE3E0"), ("active", "#FDF0EF")],
              lightcolor=[("active", "#FDF0EF"), ("pressed", "#FBE3E0")],
              darkcolor=[("active", "#FDF0EF"), ("pressed", "#FBE3E0")])
    for small, base in (("TinyPrimary.TButton", "Primary.TButton"),
                        ("TinySecondary.TButton", "Secondary.TButton"),
                        ("SmallPrimary.TButton", "Primary.TButton"),
                        ("SmallSecondary.TButton", "Secondary.TButton"),
                        ("SmallDanger.TButton", "Danger.TButton")):
        style.configure(small, padding=(7, 4) if small.startswith("Tiny") else (9, 4),
                        font=F(9, bold=base == "Primary.TButton"))
        style.map(small,
                  background=style.map(base, "background"),
                  lightcolor=style.map(base, "lightcolor"),
                  darkcolor=style.map(base, "darkcolor"),
                  bordercolor=style.map(base, "bordercolor"),
                  foreground=style.map(base, "foreground"))

    # Combobox
    flat("TCombobox", fieldbackground=CARD_BG, background=CARD_BG,
         foreground=TEXT, bordercolor=BORDER_STRONG, lightcolor=CARD_BG,
         darkcolor=CARD_BG, arrowcolor=TEXT_SECONDARY, padding=(8, 6),
         selectbackground=CARD_BG, selectforeground=TEXT, font=F(10))
    style.map("TCombobox",
              fieldbackground=[("readonly", CARD_BG), ("disabled", "#EEF2F7")],
              bordercolor=[("focus", ACCENT), ("active", "#A9BCD2")],
              arrowcolor=[("active", ACCENT)])

    # Tabelas
    style.configure("Treeview", background=CARD_BG, fieldbackground=CARD_BG,
                    foreground=TEXT, font=F(10), rowheight=28,
                    borderwidth=0, relief="flat")
    style.map("Treeview",
              background=[("selected", SELECT_BG)],
              foreground=[("selected", TEXT)])
    style.configure("Treeview.Heading", background=HEADING_BG, foreground="#FFFFFF",
                    font=F(9, bold=True), relief="flat", borderwidth=0,
                    padding=(8, 7), lightcolor=HEADING_BG, darkcolor=HEADING_BG)
    style.map("Treeview.Heading", background=[("active", HEADING_HOVER)],
              lightcolor=[("active", HEADING_HOVER)],
              darkcolor=[("active", HEADING_HOVER)])

    # Barras de rolagem
    for orient in ("Vertical", "Horizontal"):
        flat(f"{orient}.TScrollbar", background="#C7D2DE", troughcolor="#EEF2F7",
             bordercolor="#EEF2F7", lightcolor="#C7D2DE", darkcolor="#C7D2DE",
             arrowcolor=TEXT_SECONDARY, arrowsize=12, width=12, gripcount=0)
        style.map(f"{orient}.TScrollbar",
                  background=[("active", "#A9BCD2"), ("pressed", ACCENT)],
                  lightcolor=[("active", "#A9BCD2")],
                  darkcolor=[("active", "#A9BCD2")])
    style.configure("TSeparator", background=BORDER)
    return FONT


# ---------------------------------------------------------------------------
# Componentes reutilizáveis
# ---------------------------------------------------------------------------
def _days_text(days) -> str:
    return f"{days} dia restante" if days == 1 else f"{days} dias restantes"


def money_entry(cents) -> str:
    return f"{(cents or 0) / 100:.2f}".replace(".", ",")


def label(parent, text, size=10, bold=False, italic=False, fg=TEXT, bg=CARD_BG,
          anchor="w", justify="left", wraplength=0):
    return tk.Label(parent, text=text, font=F(size, bold, italic), fg=fg, bg=bg,
                    anchor=anchor, justify=justify, wraplength=wraplength)


def card(parent, bg=CARD_BG):
    return tk.Frame(parent, bg=bg, highlightthickness=1,
                    highlightbackground=BORDER, highlightcolor=BORDER)


def card_header(parent, title, subtitle=None):
    """Cabeçalho de cartão; devolve o frame para adicionar ações à direita."""
    header = tk.Frame(parent, bg=CARD_BG)
    header.pack(fill="x", padx=14, pady=(10, 6))
    label(header, title, size=11, bold=True).pack(side="left")
    if subtitle:
        label(header, subtitle, size=9, fg=TEXT_MUTED).pack(side="left", padx=(8, 0),
                                                            pady=(3, 0))
    return header


class EntryField(tk.Frame):
    """Campo de texto com borda, respiro interno e placeholder opcional."""

    def __init__(self, parent, textvariable=None, width=30, placeholder=None,
                 show=None):
        super().__init__(parent, bg=CARD_BG, highlightthickness=1,
                         highlightbackground=BORDER_STRONG, highlightcolor=BORDER_STRONG)
        self.var = textvariable if textvariable is not None else tk.StringVar()
        self.placeholder = placeholder
        self._placeholder_on = False
        self.entry = tk.Entry(
            self, textvariable=self.var, width=width, font=F(10), bd=0,
            relief="flat", bg=CARD_BG, fg=TEXT, insertbackground=TEXT,
            selectbackground=SELECT_BG, selectforeground=TEXT,
            highlightthickness=0, show=show or "")
        self.entry.pack(fill="both", expand=True, padx=9, pady=6)
        self.entry.bind("<FocusIn>", self._focus_in)
        self.entry.bind("<FocusOut>", self._focus_out)
        if placeholder and not self.var.get():
            self._show_placeholder()

    def _show_placeholder(self):
        self._placeholder_on = True
        self.var.set(self.placeholder)
        self.entry.configure(fg=TEXT_MUTED)

    def _focus_in(self, _event=None):
        self.configure(highlightbackground=ACCENT, highlightcolor=ACCENT)
        if self._placeholder_on and self.var.get() == self.placeholder:
            self._placeholder_on = False
            self.var.set("")
            self.entry.configure(fg=TEXT)

    def _focus_out(self, _event=None):
        self.configure(highlightbackground=BORDER_STRONG,
                       highlightcolor=BORDER_STRONG)
        if self.placeholder and not self.var.get():
            self._show_placeholder()

    def value(self):
        if self._placeholder_on and self.var.get() == self.placeholder:
            return ""
        return self.var.get().strip()

    def set_value(self, text):
        self._placeholder_on = False
        self.var.set(text)
        self.entry.configure(fg=TEXT)
        if self.placeholder and not text:
            self._show_placeholder()

    def set_width(self, width):
        self.entry.configure(width=width)

    def set_placeholder(self, text):
        if self._placeholder_on:
            self.placeholder = text
            self.var.set(text)
        else:
            self.placeholder = text

    def focus_set(self):  # noqa: D102 - delega para o Entry interno
        self.entry.focus_set()

    def bind_return(self, command):
        self.entry.bind("<Return>", lambda _e: command())


def make_tree(parent, columns, height=12):
    """Tabela estilizada. columns: (nome, largura, âncora[, estica])."""
    wrapper = tk.Frame(parent, bg=CARD_BG, highlightthickness=1,
                       highlightbackground=BORDER, highlightcolor=BORDER)
    wrapper.pack(fill="both", expand=True)
    names = [c[0] for c in columns]
    tree = ttk.Treeview(wrapper, columns=names, show="headings", height=height,
                        selectmode="browse")
    for spec in columns:
        name, width, anchor = spec[0], spec[1], spec[2]
        stretch = len(spec) > 3 and spec[3]
        tree.heading(name, text=name.upper(), anchor=anchor)
        tree.column(name, width=width, minwidth=56 if stretch else width,
                    anchor=anchor, stretch=bool(stretch))
    scroll = ttk.Scrollbar(wrapper, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    stretch = [c for c in columns if len(c) > 3 and c[3]]
    if stretch:
        stretch_name = stretch[0][0]
        others_width = sum(c[1] for c in columns if c[0] != stretch_name)

        def fit_stretch_column(event, tree=tree, name=stretch_name,
                               others=others_width):
            # A coluna flexível absorve a diferença: a tabela sempre cabe
            # na largura disponível, sem cortar a última coluna.
            target = max(90, event.width - others - 2)
            if abs(tree.column(name, "width") - target) > 1:
                tree.column(name, width=target)

        tree.bind("<Configure>", fit_stretch_column)
    tree.tag_configure("even", background=CARD_BG)
    tree.tag_configure("odd", background=ROW_ALT)
    for status, (fg, bg, _strong) in STATUS_STYLES.items():
        tree.tag_configure(f"st_{status}", background=bg, foreground=fg)
    tree._empty_label = tk.Label(tree, text="", font=F(10, italic=True),
                                 fg=TEXT_MUTED, bg=CARD_BG)

    def place_empty(event=None, tree=tree):
        if tree._empty_label.winfo_ismapped():
            y = max(64, int(tree.winfo_height() * 0.55))
            tree._empty_label.place(relx=0.5, y=y, anchor="center")

    tree._place_empty = place_empty
    tree.bind("<Configure>", place_empty, add="+")
    return tree


def add_row(tree, iid, values, status=None):
    """Insere linha com zebra ou cor de status."""
    if status and status in STATUS_STYLES:
        tags = (f"st_{status}",)
    else:
        tags = ("odd" if len(tree.get_children()) % 2 else "even",)
    if iid:
        tree.insert("", "end", iid=iid, values=values, tags=tags)
    else:
        tree.insert("", "end", values=values, tags=tags)


def set_empty(tree, text):
    """Mostra/esconde a mensagem amigável de tabela vazia."""
    if text:
        tree._empty_label.configure(text=text)
        y = max(64, int(tree.winfo_height() * 0.55))
        tree._empty_label.place(relx=0.5, y=y, anchor="center")
        tree._empty_label.lift()
    else:
        tree._empty_label.place_forget()


def selected_id(tree):
    selection = tree.selection()
    if selection and str(selection[0]).isdigit():
        return int(selection[0])
    return None


def center_window(window, parent):
    window.update_idletasks()
    width = window.winfo_width() or window.winfo_reqwidth()
    height = window.winfo_height() or window.winfo_reqheight()
    if parent is not None and parent.winfo_exists():
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
    else:
        x = (window.winfo_screenwidth() - width) // 2
        y = (window.winfo_screenheight() - height) // 2
    x = max(0, min(x, window.winfo_screenwidth() - width))
    y = max(0, min(y, window.winfo_screenheight() - height))
    window.geometry(f"+{x}+{y}")


def round_rectangle(canvas, x1, y1, x2, y2, radius, **kwargs):
    points = [x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
              x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
              x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1]
    return canvas.create_polygon(points, smooth=True, **kwargs)


def small_button(parent, text, command, primary=False):
    if primary:
        return tk.Button(parent, text=text, command=command, font=F(9, bold=True),
                         bg=ACCENT, fg="#FFFFFF", activebackground=ACCENT_HOVER,
                         activeforeground="#FFFFFF", bd=1, relief="solid",
                         highlightthickness=0, padx=6, pady=4, cursor="hand2")
    return tk.Button(parent, text=text, command=command, font=F(9),
                     bg="#F7FAFC", fg="#24344A", activebackground="#EDF1F6",
                     activeforeground="#24344A", bd=1, relief="solid",
                     highlightthickness=0, padx=6, pady=4, cursor="hand2")


def status_pill(parent, text, status, bg=CARD_BG):
    fg, tint, _strong = STATUS_STYLES.get(status, (TEXT_SECONDARY, "#EEF2F7", TEXT_MUTED))
    pill = tk.Label(parent, text=text, font=F(9, bold=True), fg=fg, bg=tint,
                    padx=9, pady=2)
    return pill


def checked(field_key, func):
    """Executa func() marcando o campo no erro, para a tela focar nele."""
    try:
        return func()
    except ValidationError as exc:
        if exc.field is None:
            exc.field = field_key
        raise


class FormDialog(tk.Toplevel):
    """Diálogo de formulário genérico. fields: (chave, rótulo, tipo, opções).

    on_change: dict opcional {chave: função(vars)} chamado quando o campo
    muda (ex.: selecionar o serviço preenche a duração do agendamento).
    on_submit: função(dados) que valida e grava. Se levantar
    ValidationError, o aviso aparece, o usuário aperta OK e volta ao
    MESMO formulário, com tudo que digitou preservado, para corrigir —
    a tela só fecha quando grava com sucesso (ou em Cancelar).
    """

    def __init__(self, parent, title, fields, initial=None, on_change=None,
                 on_submit=None):
        self.on_submit = on_submit
        super().__init__(parent)
        self.title(title)
        self.configure(bg=CARD_BG)
        self.resizable(False, False)
        self.result = None
        self.vars = {}
        self.widgets = {}
        self.kinds = {}
        initial = initial or {}
        body = tk.Frame(self, bg=CARD_BG)
        body.pack(fill="both", expand=True, padx=22, pady=18)
        label(body, title, size=13, bold=True).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 14))
        body.columnconfigure(1, weight=1)
        first_widget = None
        for row, (key, field_label, kind, options) in enumerate(fields, start=1):
            label(body, field_label, fg=TEXT_SECONDARY).grid(
                row=row, column=0, sticky="e", padx=(0, 12), pady=5)
            var = tk.StringVar(value=str(initial.get(key, "") or ""))
            self.vars[key] = var
            self.kinds[key] = kind
            if kind == "combo":
                widget = ttk.Combobox(body, textvariable=var, values=options or [],
                                      width=44, state="readonly")
            elif kind == "password":
                widget = EntryField(body, textvariable=var, width=44, show="•")
            else:
                widget = EntryField(body, textvariable=var, width=44)
            widget.grid(row=row, column=1, sticky="ew", pady=5)
            self.widgets[key] = widget
            if on_change and key in on_change:
                callback = on_change[key]
                var.trace_add("write", lambda *_a, cb=callback: cb(self.vars, self.widgets))
            if first_widget is None:
                first_widget = widget
        buttons = tk.Frame(body, bg=CARD_BG)
        buttons.grid(row=len(fields) + 1, column=0, columnspan=2, sticky="e",
                     pady=(16, 0))
        ttk.Button(buttons, text="Cancelar", style="Secondary.TButton",
                   command=self.destroy).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Salvar", style="Primary.TButton",
                   command=self._save).pack(side="left")
        self.bind("<Return>", lambda _e: self._save())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.transient(parent)
        center_window(self, parent)
        if first_widget is not None:
            first_widget.focus_set()
        self.grab_set()
        self.wait_window()

    def _save(self):
        # Senha não é aparada: espaços fazem parte do que foi digitado.
        data = {key: (var.get() if self.kinds.get(key) == "password"
                      else var.get().strip())
                for key, var in self.vars.items()}
        if self.on_submit is not None:
            try:
                self.on_submit(data)
            except ValidationError as exc:
                messagebox.showwarning(
                    "Verifique os dados",
                    f"{exc}\n\nCorrija o campo e clique em Salvar de novo. "
                    "Nada do que você digitou foi perdido.",
                    parent=self)
                widget = self.widgets.get(exc.field) if exc.field else None
                if widget is not None:
                    widget.focus_set()
                    if hasattr(widget, "selection_range"):
                        try:
                            widget.selection_range(0, "end")
                        except tk.TclError:
                            pass
                return
            except Exception as exc:  # proteção da UI: não perde o formulário
                messagebox.showerror(
                    "Não consegui salvar",
                    f"{exc}\n\nO formulário continua aberto com os dados "
                    "que você digitou.", parent=self)
                return
        self.result = data
        self.destroy()


# ---------------------------------------------------------------------------
# Ícones do menu lateral (desenhados em Canvas, só biblioteca padrão)
# ---------------------------------------------------------------------------
def _icon_painel(c, color):
    for x, y in ((3, 3), (11, 3), (3, 11), (11, 11)):
        c.create_rectangle(x, y, x + 6, y + 6, outline=color, width=1.7)


def _icon_agenda(c, color):
    c.create_rectangle(3, 4.5, 17, 17.5, outline=color, width=1.7)
    c.create_line(3, 8.5, 17, 8.5, fill=color, width=1.7)
    c.create_line(6.5, 2.5, 6.5, 6, fill=color, width=1.7, capstyle="round")
    c.create_line(13.5, 2.5, 13.5, 6, fill=color, width=1.7, capstyle="round")
    for x, y in ((6.2, 11.5), (10, 11.5), (13.8, 11.5), (6.2, 15), (10, 15)):
        c.create_oval(x - 1.1, y - 1.1, x + 1.1, y + 1.1, fill=color, outline="")


def _icon_os(c, color):
    c.create_rectangle(4.5, 3.5, 15.5, 17.5, outline=color, width=1.7)
    c.create_rectangle(7.5, 2, 12.5, 5.5, outline=color, width=1.7,
                       fill=SIDEBAR_BG)
    for y, x2 in ((9.5, 13), (12.5, 13), (15.5, 11)):
        c.create_line(7, y, x2, y, fill=color, width=1.7, capstyle="round")


def _icon_orcamentos(c, color):
    c.create_polygon(5, 2.5, 12, 2.5, 15.5, 6, 15.5, 17.5, 5, 17.5,
                     outline=color, fill="", width=1.7)
    c.create_line(12, 2.5, 12, 6, 15.5, 6, fill=color, width=1.7)
    for y in (10.5, 13.5):
        c.create_line(7.5, y, 13, y, fill=color, width=1.7, capstyle="round")


def _icon_servicos(c, color):
    c.create_polygon(3.5, 3.5, 10.5, 3.5, 16.5, 9.5, 9.5, 16.5, 3.5, 10.5,
                     outline=color, fill="", width=1.7)
    c.create_oval(5.6, 5.6, 8.2, 8.2, outline=color, width=1.7)


def _icon_clientes(c, color):
    c.create_oval(7, 2.8, 13, 8.8, outline=color, width=1.7)
    c.create_arc(3.2, 10, 16.8, 21, start=20, extent=140, style="arc",
                 outline=color, width=1.7)


def _icon_pecas(c, color):
    c.create_polygon(10, 2.8, 16.8, 6.4, 10, 10, 3.2, 6.4,
                     outline=color, fill="", width=1.7)
    c.create_line(3.2, 6.4, 3.2, 13.6, 10, 17.2, 16.8, 13.6, 16.8, 6.4,
                   fill=color, width=1.7)
    c.create_line(10, 10, 10, 17.2, fill=color, width=1.7)


def _icon_financeiro(c, color):
    c.create_rectangle(2.5, 5.5, 17.5, 14.5, outline=color, width=1.7)
    c.create_oval(7.4, 7.4, 12.6, 12.6, outline=color, width=1.7)
    for x in (5, 15):
        c.create_oval(x - 1, 9, x + 1, 11, fill=color, outline="")


def _icon_relatorios(c, color):
    for x, top in ((3.8, 11), (8.4, 7), (13, 3.8)):
        c.create_rectangle(x, top, x + 3.2, 17.2, outline=color, width=1.7)


def _gear(c, color, radius_out=6.4, radius_in=4.2, spokes=8, width=2.7):
    import math
    for i in range(spokes):
        angle = 2 * math.pi * i / spokes
        c.create_line(10 + radius_in * math.cos(angle), 10 + radius_in * math.sin(angle),
                      10 + radius_out * math.cos(angle), 10 + radius_out * math.sin(angle),
                      fill=color, width=width, capstyle="round")
    c.create_oval(10 - 3.4, 10 - 3.4, 10 + 3.4, 10 + 3.4, outline=color, width=1.8)


def _icon_config(c, color):
    _gear(c, color)


NAV_ICONS = {
    "painel": _icon_painel, "agenda": _icon_agenda, "os": _icon_os,
    "orcamentos": _icon_orcamentos, "servicos": _icon_servicos,
    "clientes": _icon_clientes, "pecas": _icon_pecas,
    "financeiro": _icon_financeiro, "relatorios": _icon_relatorios,
    "config": _icon_config,
}


class App:
    def __init__(self, db, license_manager=None, demo=False):
        self.db = db
        self.license = license_manager
        self.demo = demo
        self.root = tk.Tk()
        setup_theme(self.root)
        title = f"C4 Auto Center v{__version__}"
        if demo:
            title += " — Demonstração (dados fictícios)"
        self.root.title(title)
        self.root.configure(bg=CONTENT_BG)
        # Ícone da marca na janela/barra de tarefas (mesmo do atalho).
        try:
            icon_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "assets", "c4-auto-center.png")
            if os.path.isfile(icon_path):
                self._window_icon = tk.PhotoImage(file=icon_path)
                self.root.iconphoto(True, self._window_icon)
        except tk.TclError:
            pass
        width = min(1280, self.root.winfo_screenwidth() - 40)
        height = min(800, self.root.winfo_screenheight() - 60)
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(1080, 720)
        center_window(self.root, None)
        # Pasta do programa (para aplicar atualização sem desinstalar).
        self.install_dir = os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))
        self.agenda_mode = "semana"
        self.agenda_anchor = date.today()
        self.selected_day = date.today()
        self._refreshing_clients = False
        self._drag_os_id = None
        self._drag_card = None
        self.current_page = "painel"
        self.lock_frame = None
        self.login_frame = None
        self.current_user = None
        self._trial_welcome_shown = False
        if demo:
            # Demonstração é vitrine: sem login, identificada na tela.
            self.current_user = {"id": None, "name": "Demonstração",
                                 "username": "demo", "role": "admin",
                                 "role_label": "Demonstração", "active": True}

        # Ordem das travas: licença vencida primeiro, depois o login.
        if self.license is not None and self.license.locked:
            self._build_lock_screen()
        elif demo:
            self._build_main()
        else:
            self._build_login_screen()

    # ---------- login e sessão ----------
    @property
    def is_admin(self):
        return bool(self.current_user
                    and self.current_user.get("role") == "admin")

    def _clear_root(self):
        for child in self.root.winfo_children():
            child.destroy()
        self.lock_frame = None
        self.login_frame = None
        self.root.columnconfigure(0, weight=0)
        self.root.columnconfigure(1, weight=0)
        self.root.rowconfigure(0, weight=0)

    def _enter_system(self, user):
        self.current_user = user
        # Sessão autenticada por token emitido no login (Fase 3R):
        # declarar o id não autentica ninguém na camada de dados.
        if user and user.get("session_token"):
            self.db.set_session(user["session_token"])
        self._clear_root()
        self._build_main()
        self.root.after(60_000, self._session_watchdog)
        if (self.license is not None and self.license.first_run
                and not self._trial_welcome_shown):
            self._trial_welcome_shown = True
            self.root.after(400, self._show_trial_welcome)

    def logout(self):
        """Sair/trocar usuário: volta ao login sem fechar o programa."""
        self.current_user = None
        self.db.logout()
        self._clear_root()
        self._build_login_screen()

    def _refresh_session(self, warn=True):
        """Revalida a sessão aberta contra o banco (Fase 3).

        Desativação, exclusão, troca de senha ou de perfil feitas por
        outro administrador valem na hora, sem fechar o programa.
        """
        if self.demo or not self.current_user:
            return True
        user = self.db.validate_current_session()
        if user is None:
            self.logout()
            if warn:
                messagebox.showwarning(
                    "Sessão encerrada",
                    "Sua sessão expirou ou seu acesso foi alterado. "
                    "Entre novamente com usuário e senha.",
                    parent=self.root)
            return False
        token = self.current_user.get("session_token")
        self.current_user = user
        self.current_user["session_token"] = token
        return True

    def _session_watchdog(self):
        """Expiração por inatividade/duração máxima com a tela aberta."""
        if self.demo or not self.current_user:
            return
        if self._refresh_session():
            self.root.after(60_000, self._session_watchdog)

    def _auth_card(self, title, subtitle):
        frame = tk.Frame(self.root, bg=SIDEBAR_BG)
        frame.pack(fill="both", expand=True)
        self.login_frame = frame
        card_box = card(frame)
        card_box.place(relx=0.5, rely=0.5, anchor="center", width=540)
        body = tk.Frame(card_box, bg=CARD_BG)
        body.pack(fill="both", expand=True, padx=36, pady=30)
        brand = tk.Frame(body, bg=CARD_BG)
        brand.pack(anchor="w")
        logo = tk.Canvas(brand, width=46, height=46, bg=CARD_BG,
                         highlightthickness=0)
        logo.pack(side="left")
        round_rectangle(logo, 1, 1, 45, 45, 11, fill=ACCENT, outline="")
        logo.create_text(23, 24, text="C4", fill="#FFFFFF",
                         font=F(16, bold=True))
        brand_text = tk.Frame(brand, bg=CARD_BG)
        brand_text.pack(side="left", padx=(12, 0))
        label(brand_text, "C4 Auto Center", size=15, bold=True).pack(anchor="w")
        label(brand_text, "Gestão para oficinas", size=9,
              fg=TEXT_MUTED).pack(anchor="w")
        label(body, title, size=18, bold=True).pack(anchor="w", pady=(22, 4))
        label(body, subtitle, size=10, fg=TEXT_SECONDARY,
              wraplength=468).pack(anchor="w", pady=(0, 8))
        return body

    @staticmethod
    def _auth_field(body, field_label, show=None):
        label(body, field_label, size=10, bold=True).pack(
            anchor="w", pady=(12, 4))
        var = tk.StringVar()
        field = EntryField(body, textvariable=var, width=52, show=show)
        field.pack(fill="x")
        return var, field

    def _build_login_screen(self):
        if not self.db.has_users():
            self._build_first_admin_screen()
            return
        body = self._auth_card(
            "Entrar no sistema",
            "Informe o usuário e a senha criados pelo administrador "
            "da oficina.")
        username_var, username_field = self._auth_field(body, "Usuário")
        password_var, password_field = self._auth_field(
            body, "Senha", show="•")
        show_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            body, text="Mostrar senha", variable=show_var, bg=CARD_BG,
            fg=TEXT_SECONDARY, font=F(9), activebackground=CARD_BG,
            selectcolor=CARD_BG, highlightthickness=0, cursor="hand2",
            command=lambda: password_field.entry.configure(
                show="" if show_var.get() else "•")).pack(
                    anchor="w", pady=(8, 0))
        error_label = label(body, "", size=9, fg="#B42318", wraplength=468)
        error_label.pack(anchor="w", pady=(10, 0))

        def attempt():
            try:
                user = self.db.authenticate(
                    username_var.get(), password_var.get())
            except ValidationError as exc:
                error_label.configure(text=str(exc))
                password_var.set("")
                target = (username_field if exc.field == "username"
                          else password_field)
                target.focus_set()
                return False
            self._enter_system(user)
            return True

        buttons = tk.Frame(body, bg=CARD_BG)
        buttons.pack(fill="x", pady=(18, 0))
        ttk.Button(buttons, text="Fechar", style="Secondary.TButton",
                   command=self.root.destroy).pack(side="right")
        ttk.Button(buttons, text="Entrar", style="Primary.TButton",
                   command=attempt).pack(side="right", padx=(0, 8))
        label(body, "Esqueceu a senha? Peça a um administrador para "
                    "redefinir em Configurações → Usuários e acesso.",
              size=9, fg=TEXT_MUTED, wraplength=468).pack(
                  anchor="w", pady=(16, 0))
        username_field.bind_return(lambda: password_field.focus_set())
        password_field.bind_return(attempt)
        self.login_username_var = username_var
        self.login_password_var = password_var
        self.login_error_label = error_label
        self.login_attempt = attempt
        username_field.focus_set()

    def _build_first_admin_screen(self):
        body = self._auth_card(
            "Criar usuário administrador",
            "Primeira abertura: crie o administrador que vai gerenciar "
            "os acessos da oficina. Não existe usuário nem senha de "
            "fábrica — guarde esta senha em lugar seguro. Os dados já "
            "cadastrados são mantidos.")
        name_var, name_field = self._auth_field(body, "Seu nome")
        username_var, username_field = self._auth_field(
            body, "Usuário (para entrar, ex.: carlos.silva)")
        password_var, password_field = self._auth_field(
            body, "Senha (mínimo 10 caracteres)", show="•")
        confirm_var, confirm_field = self._auth_field(
            body, "Confirmar senha", show="•")
        show_var = tk.BooleanVar(value=False)

        def toggle_show():
            show = "" if show_var.get() else "•"
            password_field.entry.configure(show=show)
            confirm_field.entry.configure(show=show)

        tk.Checkbutton(
            body, text="Mostrar senha", variable=show_var, bg=CARD_BG,
            fg=TEXT_SECONDARY, font=F(9), activebackground=CARD_BG,
            selectcolor=CARD_BG, highlightthickness=0, cursor="hand2",
            command=toggle_show).pack(anchor="w", pady=(8, 0))
        error_label = label(body, "", size=9, fg="#B42318", wraplength=468)
        error_label.pack(anchor="w", pady=(10, 0))
        fields = {"name": name_field, "username": username_field,
                  "password": password_field,
                  "password_confirm": confirm_field}

        def create():
            try:
                user = self.db.create_first_admin(
                    name_var.get(), username_var.get(),
                    password_var.get(), confirm_var.get())
                user = self.db.authenticate(username_var.get(),
                                            password_var.get())
            except ValidationError as exc:
                error_label.configure(
                    text=f"{exc} Nada foi perdido: corrija e tente de novo.")
                target = fields.get(exc.field) if exc.field else None
                if target is not None:
                    target.focus_set()
                return False
            self._enter_system(user)
            return True

        buttons = tk.Frame(body, bg=CARD_BG)
        buttons.pack(fill="x", pady=(18, 0))
        ttk.Button(buttons, text="Fechar", style="Secondary.TButton",
                   command=self.root.destroy).pack(side="right")
        ttk.Button(buttons, text="Criar administrador e entrar",
                   style="Primary.TButton", command=create).pack(
                       side="right", padx=(0, 8))
        name_field.bind_return(lambda: username_field.focus_set())
        username_field.bind_return(lambda: password_field.focus_set())
        password_field.bind_return(lambda: confirm_field.focus_set())
        confirm_field.bind_return(create)
        self.first_admin_vars = {"name": name_var, "username": username_var,
                                 "password": password_var,
                                 "password_confirm": confirm_var}
        self.first_admin_error_label = error_label
        self.first_admin_create = create
        name_field.focus_set()

    def _build_main(self):
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)
        self._build_sidebar()
        content = tk.Frame(self.root, bg=CONTENT_BG)
        content.grid(row=0, column=1, sticky="nsew")
        content.columnconfigure(0, weight=1)
        content.rowconfigure(1, weight=1)
        self._build_topbar(content)
        page_area = tk.Frame(content, bg=CONTENT_BG)
        page_area.grid(row=1, column=0, sticky="nsew")
        page_area.columnconfigure(0, weight=1)
        page_area.rowconfigure(0, weight=1)
        self.tabs = {}
        for key, _nav, _title in PAGES:
            frame = tk.Frame(page_area, bg=CONTENT_BG)
            frame.grid(row=0, column=0, sticky="nsew", padx=20, pady=16)
            self.tabs[key] = frame
        self._build_dashboard()
        self._build_agenda()
        self._build_kanban()
        self._build_quotes()
        self._build_services()
        self._build_clients()
        self._build_parts()
        self._build_finance()
        self._build_reports()
        self._build_settings()
        self.show_tab("painel")

    # ---------- estrutura: menu lateral + topo ----------
    def _build_sidebar(self):
        sidebar = tk.Frame(self.root, bg=SIDEBAR_BG, width=232)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.columnconfigure(0, weight=1)
        sidebar.rowconfigure(2, weight=1)

        brand = tk.Frame(sidebar, bg=SIDEBAR_BG)
        brand.grid(row=0, column=0, sticky="ew", padx=18, pady=(20, 6))
        logo = tk.Canvas(brand, width=42, height=42, bg=SIDEBAR_BG,
                         highlightthickness=0)
        logo.pack(side="left")
        round_rectangle(logo, 1, 1, 41, 41, 10, fill=ACCENT, outline="")
        logo.create_text(21, 22, text="C4", fill="#FFFFFF", font=F(15, bold=True))
        brand_text = tk.Frame(brand, bg=SIDEBAR_BG)
        brand_text.pack(side="left", padx=(12, 0))
        label(brand_text, "C4 Auto Center", size=13, bold=True, fg="#FFFFFF",
              bg=SIDEBAR_BG).pack(anchor="w")
        label(brand_text, "Gestão para oficinas", size=9, fg=SIDEBAR_MUTED,
              bg=SIDEBAR_BG).pack(anchor="w")

        label(sidebar, "MENU", size=9, bold=True, fg=SIDEBAR_FAINT,
              bg=SIDEBAR_BG).grid(row=1, column=0, sticky="w", padx=22,
                                  pady=(18, 6))
        nav = tk.Frame(sidebar, bg=SIDEBAR_BG)
        nav.grid(row=2, column=0, sticky="new")
        self.nav_items = {}
        for key, nav_label, _title in PAGES:
            if key == "config" and not self.is_admin:
                # Usuário comum: módulos operacionais, sem Configurações
                # (licença, atualização, backup, zerar e usuários).
                continue
            item = tk.Frame(nav, bg=SIDEBAR_BG, cursor="hand2", takefocus=1,
                            highlightthickness=1, highlightbackground=SIDEBAR_BG,
                            highlightcolor="#3D5878")
            item.pack(fill="x", padx=12, pady=2)
            bar = tk.Frame(item, bg=SIDEBAR_BG, width=4)
            bar.pack(side="left", fill="y")
            icon = tk.Canvas(item, width=20, height=20, bg=SIDEBAR_BG,
                             highlightthickness=0)
            icon.pack(side="left", padx=(12, 10), pady=8)
            text = label(item, nav_label, size=10, fg=SIDEBAR_TEXT, bg=SIDEBAR_BG)
            text.pack(side="left", pady=8)
            self.nav_items[key] = (item, bar, icon, text)
            for widget in (item, bar, icon, text):
                widget.bind("<Button-1>", lambda _e, k=key: self.show_tab(k))
                widget.bind("<Enter>", lambda _e, k=key: self._nav_hover(k, True))
                widget.bind("<Leave>", lambda _e, k=key: self._nav_hover(k, False))
            item.bind("<Return>", lambda _e, k=key: self.show_tab(k))
            item.bind("<space>", lambda _e, k=key: self.show_tab(k))

        footer = tk.Frame(sidebar, bg=SIDEBAR_BG)
        footer.grid(row=3, column=0, sticky="ew", padx=22, pady=(12, 18))
        self.user_box = tk.Frame(footer, bg=SIDEBAR_BG)
        self.user_box.pack(fill="x", pady=(0, 12))
        self.refresh_user_box()
        self.license_box = tk.Frame(footer, bg=SIDEBAR_BG)
        self.license_box.pack(fill="x", pady=(0, 12))
        self.refresh_license_box()
        tk.Frame(footer, bg="#24344A", height=1).pack(fill="x", pady=(0, 12))
        settings = self.db.get_settings()
        self.sidebar_workshop = label(
            footer, settings.get("workshop_name") or "Minha oficina",
            size=10, bold=True, fg="#E6EDF5", bg=SIDEBAR_BG, wraplength=186)
        self.sidebar_workshop.pack(anchor="w")
        label(footer, f"Versão {__version__} · 100% offline", size=9,
              fg=SIDEBAR_MUTED, bg=SIDEBAR_BG).pack(anchor="w", pady=(2, 0))

    def refresh_user_box(self):
        """Quem está logado + Sair/trocar usuário, no menu lateral."""
        if not hasattr(self, "user_box"):
            return
        for child in self.user_box.winfo_children():
            child.destroy()
        if not self.current_user:
            return
        label(self.user_box, self.current_user.get("name") or "",
              size=10, bold=True, fg="#FFFFFF", bg=SIDEBAR_BG,
              wraplength=186).pack(anchor="w")
        label(self.user_box,
              self.current_user.get("role_label") or "", size=9,
              fg=SIDEBAR_MUTED, bg=SIDEBAR_BG).pack(anchor="w")
        if not self.demo:
            small_button(self.user_box, "Sair / trocar usuário",
                         self.logout).pack(anchor="w", pady=(7, 0))

    def _nav_paint(self, key, state):
        if key not in self.nav_items:
            return
        item, bar, icon, text = self.nav_items[key]
        if state == "active":
            bg, fg, icon_color, bold = SIDEBAR_ACTIVE, "#FFFFFF", ACCENT, True
            bar_bg = ACCENT
        elif state == "hover":
            bg, fg, icon_color, bold = SIDEBAR_HOVER, "#E6EDF5", "#D7E2EE", False
            bar_bg = bg
        else:
            bg, fg, icon_color, bold = SIDEBAR_BG, SIDEBAR_TEXT, "#93A5BB", False
            bar_bg = bg
        item.configure(bg=bg, highlightbackground=bg)
        bar.configure(bg=bar_bg)
        icon.configure(bg=bg)
        text.configure(bg=bg, fg=fg, font=F(10, bold=bold))
        icon.delete("all")
        NAV_ICONS[key](icon, icon_color)

    def _nav_hover(self, key, entering):
        if key == self.current_page:
            return
        self._nav_paint(key, "hover" if entering else "idle")

    # ---------- licença: teste de 7 dias e ativação ----------
    def refresh_license_box(self):
        """Aviso permanente no menu lateral: demonstração, teste ou ativado."""
        if not hasattr(self, "license_box"):
            return
        for child in self.license_box.winfo_children():
            child.destroy()
        if self.demo:
            box = tk.Frame(self.license_box, bg="#7C3A06")
            box.pack(fill="x")
            label(box, "DEMONSTRAÇÃO", size=10, bold=True, fg="#FFFFFF",
                  bg="#7C3A06").pack(anchor="w", padx=10, pady=(7, 0))
            label(box, "Dados fictícios, separados do sistema real.",
                  size=8, fg="#FDE3CC", bg="#7C3A06",
                  wraplength=168).pack(anchor="w", padx=10, pady=(1, 8))
            return
        if self.license is None:
            return
        status = self.license.status()
        if status.get("persist_error"):
            # Falha de proteção/gravação da licença (Fase 3R2): avisa
            # sem esconder; a licença anterior continua preservada.
            label(self.license_box,
                  "⚠ Não foi possível gravar o estado da licença com "
                  "proteção. A licença anterior foi preservada; feche "
                  "e abra o sistema de novo e, se continuar, fale com "
                  "o vendedor.", size=8, bold=True, fg="#F5B27D",
                  bg=SIDEBAR_BG, wraplength=186).pack(
                      anchor="w", pady=(0, 6))
        if status["state"] == "ativado":
            label(self.license_box,
                  f"✓ Ativado para {status['workshop']}", size=9, bold=True,
                  fg="#7EE2A8", bg=SIDEBAR_BG, wraplength=186).pack(anchor="w")
            return
        days = status["days_remaining"]
        box = tk.Frame(self.license_box, bg="#24344A")
        box.pack(fill="x")
        label(box, "Período de teste", size=9, bold=True, fg="#F5B27D",
              bg="#24344A").pack(anchor="w", padx=10, pady=(8, 0))
        label(box, _days_text(days), size=11, bold=True,
              fg="#FFFFFF", bg="#24344A").pack(anchor="w", padx=10)
        small_button(box, "Ativar agora", self.open_activation_dialog,
                     primary=True).pack(anchor="w", padx=10, pady=(6, 9))

    def _show_trial_welcome(self):
        status = self.license.status()
        messagebox.showinfo(
            "Período de teste de 7 dias",
            "Bem-vindo ao C4 Auto Center!\n\n"
            f"Seu teste gratuito de 7 dias começou hoje e vai até "
            f"{format_date_br(status['expires_at'].date().isoformat())}. "
            "Use o sistema normalmente e cadastre sua oficina.\n\n"
            "Se você já comprou, clique em \"Ativar agora\" no menu lateral "
            "e insira o código de ativação: o sistema nunca trava e tudo "
            "que você cadastrar continua salvo.\n\n"
            f"Código desta instalação: {status['install_code']}\n"
            "(envie este código ao vendedor para receber o código de "
            "ativação)", parent=self.root)

    def _copy_to_clipboard(self, text, parent=None):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        messagebox.showinfo("Copiado", f"Copiado:\n{text}",
                            parent=parent or self.root)

    def _install_code_row(self, parent, bg=CARD_BG):
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x")
        code_box = tk.Frame(row, bg="#F1F5F9", highlightthickness=1,
                            highlightbackground=BORDER,
                            highlightcolor=BORDER)
        code_box.pack(side="left", fill="x", expand=True)
        label(code_box, self.license.install_code, size=14, bold=True,
              fg=TEXT, bg="#F1F5F9").pack(padx=14, pady=8)
        ttk.Button(row, text="Copiar código", style="Secondary.TButton",
                   command=lambda: self._copy_to_clipboard(
                       self.license.install_code,
                       parent=parent.winfo_toplevel())).pack(
                           side="left", padx=(10, 0))
        return row

    def _activation_form(self, parent, on_success, bg=CARD_BG):
        """Campo do código + botão Ativar. Devolve (texto, função_ativar)."""
        label(parent, "Código de ativação recebido do vendedor:",
              size=10, bold=True, bg=bg).pack(anchor="w", pady=(14, 4))
        code_text = tk.Text(parent, height=4, font=F(10), wrap="word",
                            bg="#FFFFFF", fg=TEXT, relief="solid", bd=1,
                            highlightthickness=1,
                            highlightbackground=BORDER_STRONG,
                            highlightcolor=ACCENT)
        code_text.pack(fill="x")
        error_label = label(parent, "", size=9, fg="#B42318", bg=bg,
                            wraplength=540)
        error_label.pack(anchor="w", pady=(6, 0))

        def activate():
            code = code_text.get("1.0", "end").strip()
            try:
                workshop = self.license.activate(code)
            except ValidationError as exc:
                error_label.configure(
                    text=f"{exc} Confira o código colado e tente de novo "
                         "— ele continua no campo acima.")
                code_text.focus_set()
                return False
            on_success(workshop)
            return True

        return code_text, activate

    def open_activation_dialog(self):
        if self.license is None:
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Ativar o C4 Auto Center")
        dialog.configure(bg=CARD_BG)
        dialog.resizable(False, False)
        dialog.transient(self.root)
        body = tk.Frame(dialog, bg=CARD_BG)
        body.pack(fill="both", expand=True, padx=24, pady=20)
        label(body, "Ativar o C4 Auto Center", size=15, bold=True).pack(
            anchor="w")
        label(body, "1. Envie o código desta instalação ao vendedor.\n"
                    "2. Ele devolve um código de ativação só para esta "
                    "instalação.\n"
                    "3. Cole o código abaixo e clique em Ativar. "
                    "A ativação é permanente e seus dados continuam salvos.",
              size=10, fg=TEXT_SECONDARY, wraplength=540).pack(
                  anchor="w", pady=(6, 14))
        label(body, "Código desta instalação:", size=10, bold=True).pack(
            anchor="w", pady=(0, 4))
        self._install_code_row(body)

        def on_success(workshop):
            dialog.destroy()
            self.refresh_license_box()
            self.refresh_settings_license()
            messagebox.showinfo(
                "Sistema ativado",
                f"Ativação concluída para {workshop}.\n\n"
                "O sistema está liberado permanentemente neste computador "
                "e todos os dados cadastrados foram mantidos.",
                parent=self.root)

        code_text, activate = self._activation_form(body, on_success)
        buttons = tk.Frame(body, bg=CARD_BG)
        buttons.pack(fill="x", pady=(14, 0))
        ttk.Button(buttons, text="Cancelar", style="Secondary.TButton",
                   command=dialog.destroy).pack(side="right")
        ttk.Button(buttons, text="Ativar", style="Primary.TButton",
                   command=activate).pack(side="right", padx=(0, 8))
        dialog.geometry("600x520")
        center_window(dialog, self.root)
        dialog.code_text = code_text
        dialog.activate = activate
        self._activation_dialog = dialog
        dialog.grab_set()
        code_text.focus_set()
        return dialog

    def _build_lock_screen(self):
        """Tela de trava: sem acesso às telas/dados até ativar."""
        status = self.license.status()
        frame = tk.Frame(self.root, bg=SIDEBAR_BG)
        frame.pack(fill="both", expand=True)
        self.lock_frame = frame
        card_box = card(frame)
        card_box.place(relx=0.5, rely=0.5, anchor="center", width=640)
        body = tk.Frame(card_box, bg=CARD_BG)
        body.pack(fill="both", expand=True, padx=32, pady=28)

        brand = tk.Frame(body, bg=CARD_BG)
        brand.pack(anchor="w")
        logo = tk.Canvas(brand, width=46, height=46, bg=CARD_BG,
                         highlightthickness=0)
        logo.pack(side="left")
        round_rectangle(logo, 1, 1, 45, 45, 11, fill=ACCENT, outline="")
        logo.create_text(23, 24, text="C4", fill="#FFFFFF",
                         font=F(16, bold=True))
        brand_text = tk.Frame(brand, bg=CARD_BG)
        brand_text.pack(side="left", padx=(12, 0))
        label(brand_text, "C4 Auto Center", size=15, bold=True).pack(
            anchor="w")
        label(brand_text, "Gestão para oficinas", size=9,
              fg=TEXT_MUTED).pack(anchor="w")

        if status["state"] == "relogio":
            title = "Confira a data do computador"
            explanation = (
                "A data deste computador está anterior à última vez que o "
                "sistema foi aberto. Corrija a data e a hora do Windows e "
                "abra o sistema de novo — ou ative agora com o código do "
                "vendedor. Seus dados estão salvos e nada foi apagado.")
        elif status["state"] == "dispositivo":
            title = "Licença de outro computador"
            explanation = (
                "Esta licença foi ativada em outro computador e não "
                "pode ser copiada para este. Se você trocou de "
                "computador, faça a transferência abaixo: o sistema "
                "gera um novo código desta instalação, você envia ao "
                "vendedor e ativa com o código novo. Seus dados estão "
                "salvos e nada foi apagado.")
        elif status["state"] == "adulterado":
            title = "Ativação necessária"
            explanation = (
                "Não foi possível confirmar o período de teste desta "
                "instalação. Insira o código de ativação para liberar o "
                "sistema. Seus dados estão salvos e nada foi apagado.")
        else:
            title = "Período de teste encerrado"
            explanation = (
                "Os 7 dias de teste gratuito terminaram. Para continuar "
                "usando o C4 Auto Center, ative o sistema com o código do "
                "vendedor. Tudo que você cadastrou durante o teste "
                "continua salvo e volta a aparecer após a ativação.")
        label(body, title, size=18, bold=True).pack(anchor="w", pady=(20, 6))
        label(body, explanation, size=10, fg=TEXT_SECONDARY,
              wraplength=570).pack(anchor="w")
        label(body, "Para ativar: envie o código desta instalação ao "
                    "vendedor, receba o código de ativação e cole abaixo. "
                    "Entre em contato com o vendedor para ativar.",
              size=10, fg=TEXT_SECONDARY, wraplength=570).pack(
                  anchor="w", pady=(8, 14))
        label(body, "Código desta instalação:", size=10, bold=True).pack(
            anchor="w", pady=(0, 4))
        self._install_code_row(body)

        def on_success(workshop):
            self._clear_root()
            self._build_login_screen()
            messagebox.showinfo(
                "Sistema ativado",
                f"Ativação concluída para {workshop}.\n\n"
                "O sistema está liberado permanentemente neste computador "
                "e todos os dados cadastrados foram mantidos. Entre com "
                "seu usuário e senha para continuar.", parent=self.root)

        code_text, activate = self._activation_form(body, on_success)
        buttons = tk.Frame(body, bg=CARD_BG)
        buttons.pack(fill="x", pady=(16, 0))
        ttk.Button(buttons, text="Fechar", style="Secondary.TButton",
                   command=self.root.destroy).pack(side="right")
        if status["state"] == "dispositivo":
            ttk.Button(
                buttons, text="Transferir para este computador",
                style="Secondary.TButton",
                command=self._prepare_license_transfer).pack(
                    side="right", padx=(0, 8))
        ttk.Button(buttons, text="Ativar e liberar o sistema",
                   style="Primary.TButton", command=activate).pack(
                       side="right", padx=(0, 8))
        self.lock_code_text = code_text
        self.lock_activate = activate
        code_text.focus_set()

    def _prepare_license_transfer(self):
        if not messagebox.askyesno(
                "Transferir licença",
                "Gerar um novo código de instalação para este "
                "computador?\n\nA ativação antiga continua válida só "
                "no computador original. Envie o novo código ao "
                "vendedor para receber um novo código de ativação. "
                "Seus dados não são apagados.", parent=self.root):
            return
        self.license.prepare_transfer()
        self._clear_root()
        self._build_lock_screen()
        messagebox.showinfo(
            "Transferência preparada",
            "Novo código desta instalação: "
            f"{self.license.install_code}\n\nEnvie este código ao "
            "vendedor e cole o novo código de ativação na tela.",
            parent=self.root)

    def _build_topbar(self, content):
        topbar = tk.Frame(content, bg=CARD_BG)
        topbar.grid(row=0, column=0, sticky="ew")
        inner = tk.Frame(topbar, bg=CARD_BG)
        inner.pack(fill="x", padx=20, pady=9)
        titles = tk.Frame(inner, bg=CARD_BG)
        titles.pack(side="left")
        self.page_title = label(titles, "", size=15, bold=True)
        self.page_title.pack(anchor="w")
        self.page_subtitle = label(titles, "", size=9, fg=TEXT_MUTED)
        self.page_subtitle.pack(anchor="w", pady=(1, 0))
        search_box = tk.Frame(inner, bg=CARD_BG)
        search_box.pack(side="right")
        self.search_var = tk.StringVar()
        self.search_field = EntryField(
            search_box, textvariable=self.search_var, width=32,
            placeholder="Buscar cliente, placa ou OS…")
        self.search_field.pack(side="left")
        self.search_field.bind_return(self.global_search)
        ttk.Button(search_box, text="Buscar", style="Secondary.TButton",
                   command=self.global_search).pack(side="left", padx=(8, 0))
        self.refresh_button = ttk.Button(
            search_box, text="Atualizar", style="Secondary.TButton",
            command=self.refresh_all)
        self.refresh_button.pack(side="left", padx=(8, 0))
        tk.Frame(topbar, bg=BORDER, height=1).pack(fill="x")
        self.root.bind("<Configure>", self._on_root_configure)

    def _on_root_configure(self, event):
        if event.widget is self.root:
            wide = event.width >= 1200
            self.search_field.set_width(32 if wide else 20)
            self.search_field.set_placeholder(
                "Buscar cliente, placa ou OS…" if wide else "Cliente, placa ou OS")
            if hasattr(self, "dash_stock_text"):
                self.dash_stock_text.configure(wraplength=900 if wide else 590)
            if wide and not self.refresh_button.winfo_ismapped():
                self.refresh_button.pack(side="left", padx=(8, 0))
            elif not wide and self.refresh_button.winfo_ismapped():
                self.refresh_button.pack_forget()

    # ---------- utilidades de UI ----------
    def run(self):
        self.root.mainloop()

    def show_tab(self, key):
        if not self._refresh_session():
            return
        if key == "config" and not self.is_admin:
            messagebox.showwarning(
                "Acesso restrito",
                "Configurações é somente para administradores.",
                parent=self.root)
            key = "painel"
        self.current_page = key
        self.tabs[key].tkraise()
        for page_key, _nav, title in PAGES:
            self._nav_paint(page_key, "active" if page_key == key else "idle")
            if page_key == key:
                self.page_title.configure(text=title)
        if key == "painel":
            today = date.today()
            self.page_subtitle.configure(
                text=f"Hoje, {WEEKDAYS_FULL[today.weekday()]} · {today.day} de "
                     f"{MONTHS[today.month - 1]} de {today.year} — o resumo da oficina")
        else:
            self.page_subtitle.configure(text=PAGE_SUBTITLES.get(key, ""))
        self.refresh_all()
        if key == "relatorios":
            self.refresh_reports()

    def guard(self, func, parent=None, widgets=None):
        """Executa ação mostrando erros de validação em mensagem clara.

        A tela de origem NÃO fecha em erro: o aviso aparece, o usuário
        aperta OK e continua no mesmo formulário, com os dados digitados,
        focando o campo com problema quando ele é conhecido.
        """
        parent = parent or self.root
        if not self._refresh_session():
            return None
        try:
            return func()
        except ValidationError as exc:
            messagebox.showwarning(
                "Verifique os dados",
                f"{exc}\n\nCorrija o campo e tente de novo. Nada do que "
                "você digitou foi perdido.", parent=parent)
            widget = (widgets or {}).get(exc.field) if exc.field else None
            if widget is not None:
                widget.focus_set()
        except Exception as exc:  # pragma: no cover - proteção da UI
            messagebox.showerror("Erro inesperado", str(exc), parent=parent)
        return None

    def open_generated_file(self, path, parent=None):
        """Oferece abrir o arquivo gerado no programa padrão do sistema."""
        parent = parent or self.root
        if not messagebox.askyesno(
                "Arquivo gerado",
                f"Arquivo gerado com sucesso:\n{path}\n\nAbrir agora?",
                parent=parent):
            return
        try:
            if os.name == "nt":
                os.startfile(path)  # noqa: S606 - abrir documento do usuário
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except OSError as exc:
            messagebox.showwarning(
                "Abrir arquivo",
                f"Não consegui abrir automaticamente ({exc}).\n"
                f"O arquivo está salvo em:\n{path}", parent=parent)

    def ask(self, title, fields, initial=None, on_change=None, on_submit=None):
        dialog = FormDialog(self.root, title, fields, initial,
                            on_change=on_change, on_submit=on_submit)
        self._last_form_dialog = dialog
        return dialog.result

    def client_options(self):
        clients = self.db.list_clients()
        return clients, {f"{c['name']} (#{c['id']})": c["id"] for c in clients}

    def vehicle_options(self, client_id=None):
        vehicles = self.db.list_vehicles(client_id)
        labels = {}
        for v in vehicles:
            label_text = f"{v['plate']} — {v['brand']} {v['model']}"
            labels[label_text] = v["id"]
        return vehicles, labels

    NO_VEHICLE_LABEL = "(nenhum veículo cadastrado para este cliente)"

    def client_vehicle_picker(self, client_map, start_blank=False):
        """Cliente + veículo dependente: só carros do cliente selecionado.

        Retorna (cliente_inicial, opções_iniciais, mapa_mutável,
        veículo_inicial, callback_on_change_do_cliente). O mapa é atualizado
        a cada troca de cliente, para o salvamento usar a lista vigente.
        """
        vehicle_map = {}

        def options_for(client_label):
            _vehicles, labels = self.vehicle_options(client_map.get(client_label))
            vehicle_map.clear()
            vehicle_map.update(labels)
            if not labels:
                return [self.NO_VEHICLE_LABEL], self.NO_VEHICLE_LABEL
            options = ["(nenhum)"] + list(labels)
            # Um único carro: já vem selecionado.
            initial = next(iter(labels)) if len(labels) == 1 else "(nenhum)"
            return options, initial

        if start_blank:
            # Novo agendamento abre sem nada preenchido: cliente e
            # veículo vazios até o usuário escolher.
            vehicle_map.clear()
            first_client, options, initial_vehicle = "", [""], ""
        else:
            first_client = next(iter(client_map))
            options, initial_vehicle = options_for(first_client)

        def on_client_change(vars_, widgets):
            if not vars_["client"].get():
                vehicle_map.clear()
                widgets["vehicle"].configure(values=[""])
                vars_["vehicle"].set("")
                return
            new_options, suggested = options_for(vars_["client"].get())
            widgets["vehicle"].configure(values=new_options)
            # Limpa seleção de outro cliente; com um carro só, pré-seleciona.
            if len(vehicle_map) == 1 or vars_["vehicle"].get() not in new_options:
                vars_["vehicle"].set(suggested)

        return first_client, options, vehicle_map, initial_vehicle, on_client_change

    def refresh_all(self):
        self.refresh_dashboard()
        self.refresh_agenda()
        self.refresh_kanban()
        self.refresh_quotes()
        self.refresh_services()
        self.refresh_clients()
        self.refresh_parts()
        self.refresh_finance()
        if getattr(self, "users_tree", None):
            self.refresh_users()

    def global_search(self):
        term = self.search_field.value()
        if not term:
            return
        results = self.db.global_search(term)
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Resultados para '{term}'")
        dialog.configure(bg=CARD_BG)
        dialog.geometry("580x420")
        dialog.transient(self.root)
        body = tk.Frame(dialog, bg=CARD_BG)
        body.pack(fill="both", expand=True, padx=20, pady=16)
        label(body, f"Resultados para “{term}”", size=13, bold=True).pack(anchor="w")
        label(body, f"{len(results)} resultado(s) — clique duas vezes para abrir",
              size=9, fg=TEXT_MUTED).pack(anchor="w", pady=(2, 12))
        if not results:
            label(body, "Nada encontrado. Verifique o nome, a placa ou o número da OS.",
                  fg=TEXT_SECONDARY).pack(anchor="w", pady=8)
            ttk.Button(body, text="Fechar", style="Secondary.TButton",
                       command=dialog.destroy).pack(anchor="e", pady=(16, 0))
            center_window(dialog, self.root)
            return
        listbox = tk.Listbox(body, font=F(10), bg=CARD_BG, fg=TEXT, bd=0,
                             relief="flat", activestyle="none",
                             selectbackground=SELECT_BG, selectforeground=TEXT,
                             highlightthickness=1, highlightbackground=BORDER,
                             highlightcolor=BORDER)
        listbox.pack(fill="both", expand=True)
        for result in results:
            listbox.insert("end", f"  [{result['kind']}]  {result['label']}")

        def open_result(_event=None):
            index = listbox.curselection()
            if not index:
                return
            result = results[index[0]]
            dialog.destroy()
            if result["kind"] == "OS":
                self.show_tab("os")
                self.os_detail(result["id"])
            else:
                self.show_tab("clientes")
                if result["kind"] == "Cliente":
                    self._select_client(result["id"])

        listbox.bind("<Double-Button-1>", open_result)
        listbox.bind("<Return>", open_result)
        buttons = tk.Frame(body, bg=CARD_BG)
        buttons.pack(fill="x", pady=(14, 0))
        ttk.Button(buttons, text="Fechar", style="Secondary.TButton",
                   command=dialog.destroy).pack(side="right")
        ttk.Button(buttons, text="Abrir selecionado", style="Primary.TButton",
                   command=open_result).pack(side="right", padx=(0, 8))
        center_window(dialog, self.root)
        listbox.focus_set()

    # ---------- painel do dia ----------
    def _kpi_card(self, parent, title, color):
        box = card(parent)
        tk.Frame(box, bg=color, width=4).pack(side="left", fill="y")
        inner = tk.Frame(box, bg=CARD_BG)
        inner.pack(side="left", fill="both", expand=True, padx=14, pady=9)
        label(inner, title, size=9, bold=True, fg=TEXT_MUTED).pack(anchor="w")
        value = label(inner, "—", size=20, bold=True)
        value.pack(anchor="w", pady=(2, 0))
        caption = label(inner, "", size=9, fg=TEXT_SECONDARY)
        caption.pack(anchor="w")
        return box, value, caption

    def _build_dashboard(self):
        frame = self.tabs["painel"]
        cards = tk.Frame(frame, bg=CONTENT_BG)
        cards.pack(fill="x")
        self.dash_labels = {}
        self.dash_captions = {}
        for col, (key, title, color) in enumerate([
                ("appointments", "AGENDAMENTOS HOJE", "#2563EB"),
                ("orders", "VEÍCULOS NA OFICINA", ACCENT),
                ("quotes", "ORÇAMENTOS", "#7C3AED"),
                ("revenue", "FATURAMENTO DO MÊS", "#16A34A")]):
            box, value, caption = self._kpi_card(cards, title, color)
            box.grid(row=0, column=col, sticky="nsew",
                     padx=(0 if col == 0 else 6, 0 if col == 3 else 6))
            cards.columnconfigure(col, weight=1, uniform="kpi")
            self.dash_labels[key] = value
            self.dash_captions[key] = caption

        self.dash_stock = tk.Frame(frame, bg="#FFFBEB", highlightthickness=1,
                                   highlightbackground="#F2C94C",
                                   highlightcolor="#F2C94C")
        self.dash_stock_text = label(self.dash_stock, "", size=10, fg="#92400E",
                                     bg="#FFFBEB")
        self.dash_stock_text.pack(side="left", padx=14, pady=9)
        ttk.Button(self.dash_stock, text="Ver peças", style="SmallSecondary.TButton",
                   command=lambda: self.show_tab("pecas")).pack(
                       side="right", padx=10, pady=6)

        agenda_card = card(frame)
        self.dash_agenda_card = agenda_card
        agenda_card.pack(fill="x", pady=(14, 0))
        header = card_header(agenda_card, "Agenda de hoje")
        self.dash_agenda_count = label(header, "", size=9, fg=TEXT_MUTED)
        self.dash_agenda_count.pack(side="left", padx=(8, 0), pady=(3, 0))
        ttk.Button(header, text="Ver agenda", style="SmallSecondary.TButton",
                   command=lambda: self.show_tab("agenda")).pack(side="right")
        holder = tk.Frame(agenda_card, bg=CARD_BG)
        holder.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.dash_agenda = make_tree(holder, [
            ("Hora", 60, "center"), ("Cliente", 190, "w"),
            ("Placa", 100, "center"), ("Serviço", 300, "w", True),
            ("Responsável", 116, "w"), ("Status", 122, "center")], height=4)
        self.dash_agenda.bind("<Double-Button-1>",
                              lambda _e: self.show_tab("agenda"))

        orders_card = card(frame)
        orders_card.pack(fill="both", expand=True, pady=(14, 0))
        header = card_header(orders_card, "Ordens de serviço abertas")
        self.dash_orders_count = label(header, "", size=9, fg=TEXT_MUTED)
        self.dash_orders_count.pack(side="left", padx=(8, 0), pady=(3, 0))
        ttk.Button(header, text="Ver kanban", style="SmallSecondary.TButton",
                   command=lambda: self.show_tab("os")).pack(side="right")
        holder = tk.Frame(orders_card, bg=CARD_BG)
        holder.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.dash_orders = make_tree(holder, [
            ("OS", 60, "center"), ("Cliente", 260, "w", True),
            ("Placa", 110, "center"), ("Status", 176, "center"),
            ("Mecânico", 150, "w"), ("Total", 130, "e")], height=5)
        self.dash_orders.bind(
            "<Double-Button-1>",
            lambda _e: selected_id(self.dash_orders) and
            self.os_detail(selected_id(self.dash_orders)))

    def refresh_dashboard(self):
        data = self.db.dashboard()
        self.dash_labels["appointments"].config(text=str(data["appointments_count"]))
        today_appts = data["appointments_today"]
        self.dash_captions["appointments"].config(
            text=f"primeiro às {today_appts[0]['time']}" if today_appts
            else "nenhum horário hoje")
        self.dash_labels["orders"].config(text=str(data["open_orders_count"]))
        self.dash_captions["orders"].config(
            text=f"{data['delivered_month']} entregue(s) no mês")
        self.dash_labels["quotes"].config(text=str(data["pending_quotes_count"]))
        pending_total = sum(q["total_cents"] for q in data["pending_quotes"])
        self.dash_captions["quotes"].config(
            text=f"aguardando · {format_brl(pending_total)}"
            if data["pending_quotes"] else "nenhuma proposta pendente")
        self.dash_labels["revenue"].config(text=format_brl(data["revenue_month_cents"]))
        self.dash_captions["revenue"].config(
            text=f"recebido em {MONTHS[date.today().month - 1]}")
        self.dash_agenda.delete(*self.dash_agenda.get_children())
        for appt in today_appts:
            add_row(self.dash_agenda, str(appt["id"]), (
                appt["time"], appt["client_name"], appt["plate"] or "—",
                appt["service_name"] or "—", appt["responsible"] or "—",
                appt["status_label"]), status=appt["status"])
        set_empty(self.dash_agenda,
                  None if today_appts else "Nenhum agendamento para hoje.")
        self.dash_agenda_count.config(text=f"{len(today_appts)} agendamento(s)")
        self.dash_orders.delete(*self.dash_orders.get_children())
        for order in data["open_orders"]:
            add_row(self.dash_orders, str(order["id"]), (
                f"#{order['id']}", order["client_name"], order["plate"] or "—",
                order["status_label"], order["mechanic"] or "—",
                format_brl(order["total_cents"])), status=order["status"])
        set_empty(self.dash_orders,
                  None if data["open_orders"] else "Nenhuma OS aberta no momento.")
        self.dash_orders_count.config(text=f"{len(data['open_orders'])} OS aberta(s)")
        if data["low_stock"]:
            names = ", ".join(f"{p['name']} ({format_qty(p['stock'])} un.)"
                              for p in data["low_stock"])
            self.dash_stock_text.config(text=f"Estoque baixo: {names}")
            if not self.dash_stock.winfo_ismapped():
                self.dash_stock.pack(fill="x", pady=(14, 0),
                                     before=self.dash_agenda_card)
        else:
            self.dash_stock.pack_forget()

    # ---------- agenda (calendário semana/mês) ----------
    def _build_agenda(self):
        frame = self.tabs["agenda"]
        toolbar = tk.Frame(frame, bg=CONTENT_BG)
        toolbar.pack(fill="x")
        self.agenda_mode_var = tk.StringVar(value="semana")
        segmented = tk.Frame(toolbar, bg=CARD_BG, highlightthickness=1,
                             highlightbackground=BORDER_STRONG,
                             highlightcolor=BORDER_STRONG)
        segmented.pack(side="left")
        self.agenda_segment_buttons = {}
        for mode, text in (("semana", "Semana"), ("mes", "Mês")):
            button = tk.Button(
                segmented, text=text, font=F(10, bold=True), bd=0, relief="flat",
                padx=16, pady=6, cursor="hand2",
                command=lambda m=mode: self._agenda_set_mode(m))
            button.pack(side="left")
            self.agenda_segment_buttons[mode] = button
        ttk.Button(toolbar, text="◀  Anterior", style="SmallSecondary.TButton",
                   command=lambda: self._agenda_move(-1)).pack(side="left",
                                                               padx=(14, 6))
        ttk.Button(toolbar, text="Hoje", style="SmallSecondary.TButton",
                   command=self._agenda_today).pack(side="left")
        ttk.Button(toolbar, text="Próximo  ▶", style="SmallSecondary.TButton",
                   command=lambda: self._agenda_move(1)).pack(side="left", padx=6)
        ttk.Button(toolbar, text="Novo agendamento", style="Primary.TButton",
                   command=self.new_appointment).pack(side="right")
        self.agenda_title = label(toolbar, "", size=12, bold=True, bg=CONTENT_BG)
        self.agenda_title.pack(side="left", padx=16)
        self._paint_segmented()

        calendar_card = card(frame)
        self.calendar_card = calendar_card
        calendar_card.pack(fill="x", pady=(14, 0))
        self.calendar_frame = tk.Frame(calendar_card, bg=CARD_BG)
        self.calendar_frame.pack(fill="both", expand=True, padx=12, pady=10)

        day_card = card(frame)
        self.agenda_day_card = day_card
        day_card.pack(fill="both", expand=True, pady=(14, 0))
        header = card_header(day_card, "Horários do dia")
        self.agenda_day_label = label(header, "", size=9, fg=TEXT_MUTED)
        self.agenda_day_label.pack(side="left", padx=(8, 0), pady=(3, 0))
        ttk.Button(header, text="Cancelar agendamento",
                   style="SmallDanger.TButton",
                   command=self.cancel_selected_appointment).pack(side="right")
        ttk.Button(header, text="Check-in (gera OS)", style="SmallPrimary.TButton",
                   command=self.checkin_selected).pack(side="right", padx=(0, 8))
        holder = tk.Frame(day_card, bg=CARD_BG)
        holder.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.agenda_tree = make_tree(holder, [
            ("Hora", 60, "center"), ("Cliente", 180, "w"),
            ("Placa", 100, "center"), ("Serviço", 280, "w", True),
            ("Duração", 80, "center"), ("Responsável", 116, "w"),
            ("Status", 122, "center")], height=4)

    def _paint_segmented(self):
        for mode, button in self.agenda_segment_buttons.items():
            if mode == self.agenda_mode:
                button.configure(bg=HEADING_BG, fg="#FFFFFF",
                                 activebackground=HEADING_HOVER,
                                 activeforeground="#FFFFFF")
            else:
                button.configure(bg=CARD_BG, fg=TEXT_SECONDARY,
                                 activebackground="#EDF1F6",
                                 activeforeground=TEXT)

    def _agenda_set_mode(self, mode):
        self.agenda_mode_var.set(mode)
        self._agenda_mode_changed()

    def _agenda_mode_changed(self):
        self.agenda_mode = self.agenda_mode_var.get()
        self._paint_segmented()
        self.refresh_agenda()

    def _agenda_move(self, direction):
        if self.agenda_mode == "mes":
            year = self.agenda_anchor.year
            month = self.agenda_anchor.month + direction
            if month < 1:
                year, month = year - 1, 12
            elif month > 12:
                year, month = year + 1, 1
            self.agenda_anchor = date(year, month, 1)
        else:
            self.agenda_anchor += timedelta(days=7 * direction)
        self.refresh_agenda()

    def _agenda_today(self):
        self.agenda_anchor = date.today()
        self.selected_day = date.today()
        self.refresh_agenda()

    def _select_day(self, day):
        self.selected_day = day
        self.agenda_anchor = day
        self.refresh_agenda()

    def refresh_agenda(self):
        for child in self.calendar_frame.winfo_children():
            child.destroy()
        today = date.today()
        if self.agenda_mode == "mes":
            anchor = self.agenda_anchor.replace(day=1)
            first, last = month_bounds(anchor.isoformat())
            appointments = self.db.list_appointments(first, last)
            if self.root.winfo_width() >= 1200:
                title = f"{MONTHS[anchor.month - 1].capitalize()} de {anchor.year}"
            else:
                title = f"{MONTHS[anchor.month - 1].capitalize()}/{anchor.year}"
            self.agenda_title.config(text=title)
            weeks = calendar_module.Calendar(firstweekday=0).monthdatescalendar(
                anchor.year, anchor.month)
        else:
            monday = self.agenda_anchor - timedelta(days=self.agenda_anchor.weekday())
            sunday = monday + timedelta(days=6)
            appointments = self.db.list_appointments(monday.isoformat(),
                                                     sunday.isoformat())
            if monday.month == sunday.month:
                if self.root.winfo_width() >= 1200:
                    title = (f"{monday.day}–{sunday.day} de "
                             f"{MONTHS[monday.month - 1]} de {monday.year}")
                else:
                    title = (f"{monday.day}–{sunday.day} "
                             f"{MONTHS[monday.month - 1][:3]} {monday.year}")
            else:
                title = (f"{format_date_br(monday.isoformat())} a "
                         f"{format_date_br(sunday.isoformat())}")
            self.agenda_title.config(text=title)
            weeks = [[monday + timedelta(days=i) for i in range(7)]]
        by_day = {}
        for appt in appointments:
            if appt["status"] != "cancelado":
                by_day.setdefault(appt["date"], []).append(appt)
        for col, name in enumerate(WEEKDAYS):
            label(self.calendar_frame, name.upper(), size=9, bold=True,
                  fg=TEXT_MUTED, anchor="center").grid(row=0, column=col,
                                                       pady=(0, 6))
            self.calendar_frame.columnconfigure(col, weight=1, uniform="cal")
        month_mode = self.agenda_mode == "mes"
        for row_index in range(1, 7):
            self.calendar_frame.rowconfigure(row_index, weight=0, minsize=0)
        self.calendar_card.pack_configure(fill="both", expand=month_mode)
        self.agenda_day_card.pack_configure(fill="both", expand=not month_mode)
        for row, week in enumerate(weeks, start=1):
            self.calendar_frame.rowconfigure(
                row, weight=1, minsize=54 if month_mode else 118)
            for col, day in enumerate(week):
                self._calendar_cell(row, col, day, by_day.get(day.isoformat(), []),
                                    today, month_mode)
        self.agenda_day_label.config(
            text=f"{WEEKDAYS_FULL[self.selected_day.weekday()]}, "
                 f"{format_date_br(self.selected_day.isoformat())}")
        self.agenda_tree.delete(*self.agenda_tree.get_children())
        day_iso = self.selected_day.isoformat()
        day_appointments = self.db.list_appointments(day_iso, day_iso)
        for appt in day_appointments:
            add_row(self.agenda_tree, str(appt["id"]), (
                appt["time"], appt["client_name"], appt["plate"] or "—",
                appt["service_name"] or "—", f"{appt['duration_min']} min",
                appt["responsible"] or "—", appt["status_label"]),
                status=appt["status"])
        set_empty(self.agenda_tree,
                  None if day_appointments
                  else "Nenhum agendamento neste dia. Clique duas vezes no dia "
                       "para agendar.")

    def _calendar_cell(self, row, col, day, appointments, today, month_mode):
        in_month = (not month_mode) or day.month == self.agenda_anchor.month
        selected = day == self.selected_day
        if selected:
            bg, border, border_width = ACCENT_TINT, ACCENT, 2
        elif not in_month:
            bg, border, border_width = "#F8FAFC", BORDER, 1
        else:
            bg, border, border_width = CARD_BG, BORDER, 1
        cell = tk.Frame(self.calendar_frame, bg=bg, cursor="hand2",
                        highlightthickness=border_width,
                        highlightbackground=border, highlightcolor=border)
        cell.grid(row=row, column=col, sticky="nsew", padx=3, pady=3)
        widgets = [cell]
        top = tk.Frame(cell, bg=bg)
        top.pack(fill="x", padx=7, pady=(5, 1))
        widgets.append(top)
        if day == today:
            number = tk.Label(top, text=str(day.day), font=F(10, bold=True),
                              fg="#FFFFFF", bg=ACCENT, padx=7, pady=1)
            number.pack(side="left")
            tag = label(top, "hoje", size=9, bold=True, fg=ACCENT, bg=bg)
            tag.pack(side="left", padx=(6, 0))
            widgets += [number, tag]
        else:
            number = label(top, str(day.day), size=10 if month_mode else 13,
                           bold=True, bg=bg,
                           fg=TEXT if in_month else TEXT_MUTED)
            number.pack(side="left")
            widgets.append(number)
        # Célula do dia: SOMENTE a quantidade de clientes agendados.
        # Os nomes/horários ficam na tabela abaixo do calendário.
        if appointments:
            total = len(appointments)
            badge_text = "1 agendado" if total == 1 else f"{total} agendados"
            badge_fg, badge_bg, _strong = STATUS_STYLES["agendado"]
            if not in_month:
                badge_fg, badge_bg = TEXT_MUTED, "#EEF2F7"
            badge = tk.Label(cell, text=badge_text,
                             font=F(10 if month_mode else 11, bold=True),
                             fg=badge_fg, bg=badge_bg, anchor="center",
                             padx=8, pady=3 if month_mode else 5)
            badge.pack(fill="x", padx=8, pady=(6, 8) if month_mode else (14, 10))
            widgets.append(badge)
        elif not month_mode:
            empty = label(cell, "Sem agendamentos", size=9, italic=True,
                          fg=TEXT_MUTED, bg=bg, anchor="center")
            empty.pack(fill="x", padx=8, pady=(14, 10))
            widgets.append(empty)

        def on_click(_event=None, d=day):
            self._select_day(d)

        def on_double(_event=None, d=day):
            self._select_day(d)
            self.new_appointment()

        def on_enter(_event=None):
            if not selected:
                hover_bg = "#F2F6FA" if in_month else "#EFF3F8"
                cell.configure(bg=hover_bg)
                top.configure(bg=hover_bg)
                for widget in widgets:
                    if isinstance(widget, tk.Label) and widget.cget("bg") == bg:
                        widget.configure(bg=hover_bg)

        def on_leave(_event=None):
            if not selected:
                cell.configure(bg=bg)
                top.configure(bg=bg)
                for widget in widgets:
                    if isinstance(widget, tk.Label) and widget.cget("bg") != bg \
                            and widget.cget("bg") in ("#F2F6FA", "#EFF3F8"):
                        widget.configure(bg=bg)

        for widget in widgets:
            widget.bind("<Button-1>", on_click)
            widget.bind("<Double-Button-1>", on_double)
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)

    def new_appointment(self):
        clients, client_map = self.client_options()
        if not clients:
            messagebox.showinfo("Agenda", "Cadastre um cliente primeiro.",
                                parent=self.root)
            self.show_tab("clientes")
            return
        # Abre sem nada preenchido: cliente, veículo, serviço, data,
        # hora, duração, responsável e problema relatado vazios.
        (_blank, vehicle_options, vehicle_map,
         _initial_vehicle, on_client_change) = self.client_vehicle_picker(
            client_map, start_blank=True)
        services = self.db.list_services()
        service_map = {"": None, "(nenhum)": None}
        for service in services:
            service_map[f"{service['name']} — {format_brl(service['price_cents'])}"] = \
                service["id"]

        def fill_duration(vars_, _widgets=None):
            # Ao selecionar/trocar o serviço, a duração vem do tempo
            # estimado do catálogo; continua editável manualmente depois.
            chosen = vars_["service"].get()
            if not chosen:
                vars_["duration"].set("")
                return
            service_id = service_map.get(chosen)
            vars_["duration"].set(str(self.db.service_duration(service_id)))

        created = {}

        def create(data):
            if not data["client"]:
                raise ValidationError(
                    "Cliente: selecione o cliente do agendamento.",
                    field="client")
            if not data["duration"]:
                raise ValidationError(
                    "Duração (min): informe a duração em minutos, ex.: 60. "
                    "Ao selecionar um serviço, ela preenche sozinha.",
                    field="duration")
            created["id"] = self.db.create_appointment(
                client_map[data["client"]], vehicle_map.get(data["vehicle"]),
                service_map.get(data["service"]),
                checked("date", lambda: data["date"]),
                checked("time", lambda: data["time"]),
                checked("duration", lambda: parse_int(
                    data["duration"], "Duração (min)", minimum=1)),
                data["responsible"], data["notes"])
            self.refresh_all()

        data = self.ask("Novo agendamento", [
            ("client", "Cliente", "combo", [""] + list(client_map)),
            ("vehicle", "Veículo", "combo", vehicle_options),
            ("service", "Serviço", "combo", list(service_map)),
            ("date", "Data (dd/mm/aaaa)", "text", None),
            ("time", "Hora (HH:MM)", "text", None),
            ("duration", "Duração (min)", "text", None),
            ("responsible", "Responsável", "text", None),
            ("notes", "Problema relatado", "text", None),
        ], {}, on_change={"service": fill_duration,
                          "client": on_client_change},
            on_submit=create)
        if data and created.get("id"):
            messagebox.showinfo(
                "Agenda", f"Agendamento #{created['id']} criado.",
                parent=self.root)

    def checkin_selected(self):
        appt_id = selected_id(self.agenda_tree)
        if not appt_id:
            messagebox.showinfo("Agenda", "Selecione um agendamento do dia.",
                                parent=self.root)
            return

        def do_checkin():
            os_id = self.db.checkin_appointment(appt_id)
            messagebox.showinfo("Check-in", f"Ordem de serviço #{os_id} gerada"
                                " (coluna Aguardando).", parent=self.root)
            self.refresh_all()
            self.show_tab("os")
        self.guard(do_checkin)

    def cancel_selected_appointment(self):
        appt_id = selected_id(self.agenda_tree)
        if not appt_id:
            return
        if messagebox.askyesno("Agenda", "Cancelar este agendamento?",
                               parent=self.root):
            self.db.cancel_appointment(appt_id)
            self.refresh_all()

    # ---------- ordens de serviço (kanban) ----------
    def _build_kanban(self):
        frame = self.tabs["os"]
        toolbar = tk.Frame(frame, bg=CONTENT_BG)
        toolbar.pack(fill="x")
        self.kanban_summary = label(toolbar, "", size=10, fg=TEXT_SECONDARY,
                                    bg=CONTENT_BG)
        self.kanban_summary.pack(side="left", pady=6)
        ttk.Button(toolbar, text="Nova ordem de serviço", style="Primary.TButton",
                   command=self.new_service_order).pack(side="right")
        board = tk.Frame(frame, bg=CONTENT_BG)
        board.pack(fill="both", expand=True, pady=(14, 0))
        board.rowconfigure(0, weight=1)
        self.kanban_columns = {}
        self.kanban_counts = {}
        for col, status in enumerate(OS_COLUMNS):
            _fg, _tint, strong = STATUS_STYLES[status]
            column = tk.Frame(board, bg="#E7ECF2", highlightthickness=1,
                              highlightbackground=BORDER, highlightcolor=BORDER)
            column.grid(row=0, column=col, sticky="nsew",
                        padx=(0 if col == 0 else 6, 0 if col == 3 else 6))
            board.columnconfigure(col, weight=1, uniform="kanban")
            header = tk.Frame(column, bg=strong)
            header.pack(fill="x")
            label(header, OS_STATUS_LABELS[status], size=10, bold=True,
                  fg="#FFFFFF", bg=strong).pack(side="left", padx=10, pady=9)
            count = tk.Label(header, text="0", font=F(10, bold=True), fg=strong,
                             bg="#FFFFFF", padx=8, pady=1)
            count.pack(side="right", padx=10, pady=8)
            self.kanban_counts[status] = count
            canvas = tk.Canvas(column, highlightthickness=0, bg="#E7ECF2")
            scroll = ttk.Scrollbar(column, orient="vertical", command=canvas.yview)
            inner = tk.Frame(canvas, bg="#E7ECF2")
            window_id = canvas.create_window((0, 0), window=inner, anchor="nw")
            inner.bind("<Configure>",
                       lambda _e, c=canvas: c.configure(scrollregion=c.bbox("all")))
            canvas.bind("<Configure>",
                        lambda e, c=canvas, w=window_id: c.itemconfig(w, width=e.width))
            canvas.configure(yscrollcommand=scroll.set)
            canvas.pack(side="left", fill="both", expand=True)
            scroll.pack(side="right", fill="y")
            self._bind_wheel(canvas)
            self.kanban_columns[status] = (column, inner, canvas)

    def _bind_wheel(self, canvas):
        def on_wheel(event):
            if getattr(event, "num", None) == 4:
                canvas.yview_scroll(-1, "units")
            elif getattr(event, "num", None) == 5:
                canvas.yview_scroll(1, "units")
            elif getattr(event, "delta", 0):
                canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

        def on_enter(_event):
            canvas.bind_all("<MouseWheel>", on_wheel)
            canvas.bind_all("<Button-4>", on_wheel)
            canvas.bind_all("<Button-5>", on_wheel)

        def on_leave(_event):
            x, y = canvas.winfo_pointerxy()
            if not (canvas.winfo_rootx() <= x < canvas.winfo_rootx() + canvas.winfo_width()
                    and canvas.winfo_rooty() <= y
                    < canvas.winfo_rooty() + canvas.winfo_height()):
                canvas.unbind_all("<MouseWheel>")
                canvas.unbind_all("<Button-4>")
                canvas.unbind_all("<Button-5>")

        canvas.bind("<Enter>", on_enter)
        canvas.bind("<Leave>", on_leave)

    def refresh_kanban(self):
        orders = self.db.list_service_orders()
        open_orders = [o for o in orders if o["status"] in OS_COLUMNS]
        ready = sum(1 for o in open_orders if o["status"] == "pronto")
        self.kanban_summary.config(
            text=f"{len(open_orders)} OS aberta(s) · {ready} pronta(s) para retirada")
        for status, (_column, inner, _canvas) in self.kanban_columns.items():
            for child in inner.winfo_children():
                child.destroy()
            column_orders = [o for o in orders if o["status"] == status]
            self.kanban_counts[status].config(text=str(len(column_orders)))
            if not column_orders:
                empty = tk.Frame(inner, bg="#E7ECF2", highlightthickness=1,
                                 highlightbackground=BORDER_STRONG,
                                 highlightcolor=BORDER_STRONG)
                empty.pack(fill="x", padx=10, pady=10)
                label(empty, "Nenhuma OS aqui", size=9, italic=True,
                      fg=TEXT_MUTED, bg="#E7ECF2", anchor="center").pack(pady=14)
            for order in column_orders:
                self._kanban_card(inner, order)

    def _kanban_card(self, parent, order):
        _fg, _tint, strong = STATUS_STYLES[order["status"]]
        card_frame = tk.Frame(parent, bg=CARD_BG, highlightthickness=1,
                              highlightbackground=BORDER, highlightcolor=BORDER,
                              cursor="hand2")
        card_frame.pack(fill="x", padx=10, pady=(10, 0))
        tk.Frame(card_frame, bg=strong, height=3).pack(fill="x")
        body = tk.Frame(card_frame, bg=CARD_BG)
        body.pack(fill="x", padx=12, pady=(9, 11))
        top = tk.Frame(body, bg=CARD_BG)
        top.pack(fill="x")
        os_label = label(top, f"OS #{order['id']}", size=11, bold=True)
        os_label.pack(side="left")
        total_label = label(top, format_brl(order["total_cents"]), size=11,
                            bold=True, fg=ACCENT_PRESSED)
        total_label.pack(side="right")
        client_label = label(body, order["client_name"], size=10, wraplength=200)
        client_label.pack(anchor="w", pady=(3, 0))
        meta = tk.Frame(body, bg=CARD_BG)
        meta.pack(fill="x", pady=(6, 0))
        plate = tk.Label(meta, text=order["plate"] or "sem placa",
                         font=F(9, bold=True), fg="#33475E", bg="#EEF2F7",
                         padx=7, pady=2)
        plate.pack(side="left")
        mechanic = label(meta, order["mechanic"] or "sem mecânico", size=9,
                         fg=TEXT_MUTED)
        mechanic.pack(side="right", pady=(3, 0))
        widgets = [card_frame, body, top, os_label, total_label, client_label,
                   meta, plate, mechanic]
        if order.get("problem"):
            problem = order["problem"]
            if len(problem) > 31:
                problem = problem[:30] + "…"
            problem_label = label(body, problem, size=9, italic=True,
                                  fg=TEXT_SECONDARY, wraplength=200)
            problem_label.pack(anchor="w", pady=(6, 0))
            widgets.append(problem_label)
        buttons = tk.Frame(body, bg=CARD_BG)
        buttons.pack(fill="x", pady=(10, 0))
        small_button(buttons, "Voltar",
                     lambda oid=order["id"]: self._move_os(oid, -1)).pack(
                         side="left", fill="x", expand=True)
        if order["status"] == "pronto":
            # Última coluna: sem "Avançar". O botão de finalizar ocupa a
            # largura toda do cartão para o rótulo longo caber sem cortar.
            small_button(buttons, "Detalhes",
                         lambda oid=order["id"]: self.os_detail(oid)).pack(
                             side="left", fill="x", expand=True, padx=(6, 0))
            small_button(body, "Finalizar e gerar cobrança",
                         lambda o=dict(order): self._finalize_os(o),
                         primary=True).pack(fill="x", pady=(6, 0))
        else:
            small_button(buttons, "Avançar",
                         lambda oid=order["id"]: self._move_os(oid, 1),
                         primary=True).pack(side="left", fill="x", expand=True,
                                            padx=(6, 0))
            small_button(body, "Detalhes",
                         lambda oid=order["id"]: self.os_detail(oid)).pack(
                             fill="x", pady=(6, 0))
        wrap_labels = [client_label] + ([problem_label]
                                        if order.get("problem") else [])
        last_width = [0]

        def fit_wrap(event, labels=wrap_labels, last=last_width):
            if event.width > 40 and abs(event.width - last[0]) > 2:
                last[0] = event.width
                for wrap_label in labels:
                    wrap_label.configure(wraplength=event.width - 2)

        body.bind("<Configure>", fit_wrap)
        for widget in widgets:
            widget.bind("<ButtonPress-1>",
                        lambda _e, oid=order["id"], c=card_frame:
                        self._drag_start(oid, c))
            widget.bind("<B1-Motion>", self._drag_motion)
            widget.bind("<ButtonRelease-1>", self._drag_end)
            widget.bind("<Double-Button-1>",
                        lambda _e, oid=order["id"]: self.os_detail(oid))

    def _drag_start(self, os_id, card_frame=None):
        self._drag_os_id = os_id
        self._drag_card = card_frame
        if card_frame is not None:
            card_frame.configure(highlightbackground=ACCENT, highlightcolor=ACCENT)

    def _drag_target(self, x_root):
        for status, (column, _inner, _canvas) in self.kanban_columns.items():
            x0 = column.winfo_rootx()
            if x0 <= x_root < x0 + column.winfo_width():
                return status
        return None

    def _drag_motion(self, event):
        if not self._drag_os_id:
            return
        target = self._drag_target(event.x_root)
        for status, (column, inner, canvas) in self.kanban_columns.items():
            bg = "#FDEBD9" if status == target else "#E7ECF2"
            column.configure(bg=bg)
            inner.configure(bg=bg)
            canvas.configure(bg=bg)

    def _drag_end(self, event):
        os_id, self._drag_os_id = self._drag_os_id, None
        if self._drag_card is not None and self._drag_card.winfo_exists():
            self._drag_card.configure(highlightbackground=BORDER,
                                      highlightcolor=BORDER)
        self._drag_card = None
        for column, inner, canvas in self.kanban_columns.values():
            column.configure(bg="#E7ECF2")
            inner.configure(bg="#E7ECF2")
            canvas.configure(bg="#E7ECF2")
        if not os_id:
            return
        status = self._drag_target(event.x_root)
        if status:
            order = self.db.get_service_order(os_id)
            if order and order["status"] != status:
                self.guard(lambda: (self.db.move_service_order(os_id, status),
                                    self.refresh_all()))

    def _finalize_os(self, order):
        """Finaliza a OS em 'Pronto p/ retirada' e gera a cobrança.

        deliver_service_order é idempotente: repetir não duplica a conta
        a receber. Depois de finalizar, o cartão sai do kanban.
        """
        os_id = order["id"]
        confirmed = messagebox.askyesno(
            "Finalizar e gerar cobrança",
            f"Finalizar a OS #{os_id} de {order['client_name']} "
            f"({format_brl(order['total_cents'])})?\n\n"
            "A OS sai do kanban como entregue e a cobrança é gerada "
            "no Financeiro (contas a receber).",
            parent=self.root)
        if not confirmed:
            return

        def finalize():
            receivable_id = self.db.deliver_service_order(os_id)
            self.refresh_all()
            messagebox.showinfo(
                "Finalizar e gerar cobrança",
                f"OS #{os_id} finalizada. Cobrança #{receivable_id} "
                f"de {format_brl(order['total_cents'])} gerada no Financeiro.",
                parent=self.root)
        self.guard(finalize)

    def _move_os(self, os_id, direction):
        def move():
            self.db.advance_service_order(os_id, direction)
            self.refresh_all()
        self.guard(move)

    def new_service_order(self):
        clients, client_map = self.client_options()
        if not clients:
            messagebox.showinfo("OS", "Cadastre um cliente primeiro.",
                                parent=self.root)
            self.show_tab("clientes")
            return
        (first_client, vehicle_options, vehicle_map,
         initial_vehicle, on_client_change) = self.client_vehicle_picker(client_map)
        created = {}

        def create(data):
            created["id"] = self.db.create_service_order(
                client_map[data["client"]], vehicle_map.get(data["vehicle"]),
                mechanic=data["mechanic"], problem=data["problem"],
                km=checked("km", lambda: parse_int(
                    data["km"], "KM atual", minimum=0)))
            self.refresh_all()

        data = self.ask("Nova ordem de serviço", [
            ("client", "Cliente", "combo", list(client_map)),
            ("vehicle", "Veículo", "combo", vehicle_options),
            ("mechanic", "Mecânico", "text", None),
            ("problem", "Problema relatado", "text", None),
            ("km", "KM atual", "text", None),
        ], {"client": first_client, "vehicle": initial_vehicle},
            on_change={"client": on_client_change}, on_submit=create)
        if data and created.get("id"):
            self.os_detail(created["id"])

    def os_detail(self, os_id):
        order = self.db.get_service_order(os_id)
        if not order:
            return
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Ordem de Serviço #{os_id} — {order['status_label']}")
        dialog.configure(bg=CONTENT_BG)
        dialog.geometry("900x660")
        dialog.minsize(760, 560)
        dialog.transient(self.root)
        body = tk.Frame(dialog, bg=CONTENT_BG)
        body.pack(fill="both", expand=True, padx=18, pady=16)

        header_card = card(body)
        header_card.pack(fill="x")
        header = tk.Frame(header_card, bg=CARD_BG)
        header.pack(fill="x", padx=16, pady=13)
        title_row = tk.Frame(header, bg=CARD_BG)
        title_row.pack(fill="x")
        label(title_row, f"Ordem de Serviço #{os_id}", size=14, bold=True).pack(
            side="left")
        status_pill(title_row, order["status_label"], order["status"]).pack(
            side="left", padx=(12, 0), pady=(3, 0))
        vehicle_text = " ".join(part for part in (
            order["brand"] or "", order["model"] or "", order["plate"] or "") if part)
        label(header,
              f"Cliente: {order['client_name']}   ·   Veículo: {vehicle_text or '—'}"
              f"   ·   Abertura: {format_date_br(order['opened_at'])}",
              size=10, fg=TEXT_SECONDARY).pack(anchor="w", pady=(5, 0))

        fields_card = card(body)
        fields_card.pack(fill="x", pady=(12, 0))
        fields = tk.Frame(fields_card, bg=CARD_BG)
        fields.pack(fill="x", padx=16, pady=12)
        fields.columnconfigure(1, weight=1)
        fields.columnconfigure(3, weight=1)
        vars_ = {}
        field_widgets = {}

        def add_field(row, col, key, field_label, span=1):
            label(fields, field_label, fg=TEXT_SECONDARY).grid(
                row=row, column=col, sticky="e",
                padx=(16 if col else 0, 10), pady=5)
            initial = money_entry(order["discount_cents"]) if key == "discount" \
                else str(order.get(key) or "")
            var = tk.StringVar(value=initial)
            vars_[key] = var
            widget = EntryField(fields, textvariable=var, width=24)
            widget.grid(row=row, column=col + 1, columnspan=span,
                        sticky="ew", pady=5)
            field_widgets[key] = widget

        add_field(0, 0, "mechanic", "Mecânico")
        add_field(0, 2, "km", "KM")
        add_field(1, 0, "problem", "Problema relatado", span=3)
        add_field(2, 0, "diagnosis", "Diagnóstico", span=3)
        add_field(3, 0, "discount", "Desconto (R$)")
        label(fields, "O total é recalculado ao salvar.", size=9,
              fg=TEXT_MUTED).grid(row=3, column=2, columnspan=2, sticky="w",
                                  padx=(10, 0))

        buttons = tk.Frame(body, bg=CONTENT_BG)
        buttons.pack(side="bottom", fill="x", pady=(14, 0))
        total_bar = tk.Frame(body, bg=CONTENT_BG)
        total_bar.pack(side="bottom", fill="x", pady=(12, 0))
        total_label = label(total_bar, "", size=12, bold=True, bg=CONTENT_BG,
                            fg=ACCENT_PRESSED)
        total_label.pack(side="right")
        subtotal_label = label(total_bar, "", size=10, fg=TEXT_SECONDARY,
                               bg=CONTENT_BG)
        subtotal_label.pack(side="right", padx=(0, 14), pady=(3, 0))

        items_card = card(body)
        items_card.pack(fill="both", expand=True, pady=(12, 0))
        items_header = card_header(items_card, "Itens da OS")
        holder = tk.Frame(items_card, bg=CARD_BG)
        holder.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        items_tree = make_tree(holder, [
            ("Tipo", 90, "center"), ("Descrição", 380, "w", True),
            ("Qtd.", 70, "center"), ("Unitário", 120, "e"),
            ("Subtotal", 130, "e")], height=7)

        def reload_items():
            items_tree.delete(*items_tree.get_children())
            items = self.db.os_items(os_id)
            for item in items:
                add_row(items_tree, str(item["id"]), (
                    "Serviço" if item["kind"] == "servico" else "Peça",
                    item["description"], f"{item['qty']:g}",
                    format_brl(item["unit_cents"]),
                    format_brl(round(item["qty"] * item["unit_cents"]))))
            set_empty(items_tree,
                      None if items else "Nenhum item ainda. Adicione serviços "
                                         "e peças pelos botões acima.")
            subtotal_label.config(
                text=f"Subtotal: {format_brl(self.db.os_subtotal(os_id))}")
            total_label.config(text=f"Total: {format_brl(self.db.os_total(os_id))}")
        reload_items()

        def save_fields():
            self.db.update_service_order(
                os_id, mechanic=vars_["mechanic"].get(), problem=vars_["problem"].get(),
                diagnosis=vars_["diagnosis"].get(),
                km=parse_int(vars_["km"].get(), "KM", minimum=0,
                             field_key="km"),
                discount_cents=parse_money(
                    vars_["discount"].get(), "Desconto (R$)",
                    field_key="discount"))
            reload_items()
            self.refresh_all()

        def add_service():
            services = self.db.list_services()
            if not services:
                messagebox.showinfo(
                    "OS", "Nenhum serviço no catálogo. Cadastre em "
                    "\"Serviços e preços\" primeiro.", parent=dialog)
                return
            mapping = {f"{s['name']} — {format_brl(s['price_cents'])}": s
                       for s in services}

            def submit(data):
                service = mapping.get(data["service"])
                if service is None:
                    raise ValidationError(
                        "Serviço: selecione um serviço da lista.",
                        field="service")
                self.db.add_os_item(
                    os_id, "servico", service["id"], service["name"],
                    parse_qty(data["qty"]), service["price_cents"])
                reload_items()
                self.refresh_all()

            FormDialog(dialog, "Adicionar serviço", [
                ("service", "Serviço", "combo", list(mapping)),
                ("qty", "Quantidade", "text", None),
            ], {"service": next(iter(mapping), ""), "qty": "1"},
                on_submit=submit)

        def add_part():
            parts = self.db.list_parts()
            if not parts:
                messagebox.showinfo("OS", "Nenhuma peça cadastrada.", parent=dialog)
                return
            mapping = {f"{p['name']} — {format_brl(p['sale_cents'])}"
                       f" (estoque {format_qty(p['stock'])})": p
                       for p in parts}

            def submit(data):
                part = mapping.get(data["part"])
                if part is None:
                    raise ValidationError(
                        "Peça: selecione uma peça da lista.", field="part")
                self.db.add_os_item(
                    os_id, "peca", part["id"], part["name"],
                    parse_qty(data["qty"]), part["sale_cents"])
                reload_items()
                self.refresh_all()

            FormDialog(dialog, "Adicionar peça", [
                ("part", "Peça", "combo", list(mapping)),
                ("qty", "Quantidade", "text", None),
            ], {"part": next(iter(mapping)), "qty": "1"}, on_submit=submit)

        def remove_item():
            item_id = selected_id(items_tree)
            if item_id:
                self.guard(lambda: (self.db.remove_os_item(item_id), reload_items(),
                                    self.refresh_all()))

        ttk.Button(items_header, text="Remover item", style="SmallDanger.TButton",
                   command=remove_item).pack(side="right")
        ttk.Button(items_header, text="Adicionar peça",
                   style="SmallSecondary.TButton",
                   command=add_part).pack(side="right", padx=(0, 8))
        ttk.Button(items_header, text="Adicionar serviço",
                   style="SmallSecondary.TButton",
                   command=add_service).pack(side="right", padx=(0, 8))


        def deliver():
            def do_deliver():
                save_fields()
                receivable_id = self.db.deliver_service_order(os_id)
                messagebox.showinfo(
                    "Entrega", f"OS #{os_id} entregue. Conta a receber"
                    f" #{receivable_id} gerada no Financeiro.", parent=dialog)
                dialog.destroy()
                self.refresh_all()
            self.guard(do_deliver, parent=dialog, widgets=field_widgets)

        ttk.Button(buttons, text="Gerar PDF",
                   style="Primary.TButton",
                   command=lambda: self.generate_service_order_pdf(
                       os_id, parent=dialog, before=save_fields,
                       widgets=field_widgets)).pack(side="left")
        ttk.Button(buttons, text="Entregar e gerar cobrança",
                   style="Primary.TButton", command=deliver).pack(side="right")
        ttk.Button(buttons, text="Salvar dados", style="Secondary.TButton",
                   command=lambda: self.guard(save_fields, parent=dialog,
                                               widgets=field_widgets)).pack(
                       side="right", padx=(0, 8))
        ttk.Button(buttons, text="Fechar", style="Secondary.TButton",
                   command=dialog.destroy).pack(side="right", padx=(0, 8))
        center_window(dialog, self.root)
        return dialog

    # ---------- orçamentos ----------
    def _build_quotes(self):
        frame = self.tabs["orcamentos"]
        toolbar = tk.Frame(frame, bg=CONTENT_BG)
        toolbar.pack(fill="x")
        label(toolbar, "Selecione um orçamento e clique em Gerar PDF para "
                       "entregar ao cliente.",
              fg=TEXT_SECONDARY, bg=CONTENT_BG).pack(side="left", pady=6)
        ttk.Button(toolbar, text="Novo orçamento", style="Primary.TButton",
                   command=self.new_quote).pack(side="right")
        table_card = card(frame)
        table_card.pack(fill="both", expand=True, pady=(14, 0))
        holder = tk.Frame(table_card, bg=CARD_BG)
        holder.pack(fill="both", expand=True, padx=14, pady=14)
        self.quotes_tree = make_tree(holder, [
            ("Nº", 60, "center"), ("Cliente", 240, "w", True),
            ("Placa", 110, "center"), ("Criado em", 110, "center"),
            ("Validade", 110, "center"), ("Status", 122, "center"),
            ("Total", 124, "e"), ("OS", 70, "center")], height=16)
        self.quotes_tree.bind("<Double-Button-1>",
                              lambda _e: self.quote_detail_selected())
        actions = tk.Frame(frame, bg=CONTENT_BG)
        actions.pack(fill="x", pady=(12, 0))
        ttk.Button(actions, text="Detalhes / itens", style="Secondary.TButton",
                   command=self.quote_detail_selected).pack(side="left")
        ttk.Button(actions, text="Gerar PDF", style="Primary.TButton",
                   command=lambda: self.generate_quote_pdf()).pack(
                       side="left", padx=8)
        ttk.Button(actions, text="Aprovar (gera OS)", style="Secondary.TButton",
                   command=self.approve_selected_quote).pack(side="left")
        ttk.Button(actions, text="Excluir", style="Danger.TButton",
                   command=self.delete_selected_quote).pack(side="left")

    def refresh_quotes(self):
        self.quotes_tree.delete(*self.quotes_tree.get_children())
        quotes = self.db.list_quotes()
        for quote in quotes:
            add_row(self.quotes_tree, str(quote["id"]), (
                f"#{quote['id']}", quote["client_name"], quote["plate"] or "—",
                format_date_br(quote["created_at"]),
                format_date_br(quote["valid_until"]), quote["status_label"],
                format_brl(quote["total_cents"]),
                f"#{quote['service_order_id']}" if quote["service_order_id"] else "—"),
                status=quote["status"])
        set_empty(self.quotes_tree,
                  None if quotes else "Nenhum orçamento ainda. Clique em "
                                      "“Novo orçamento” para criar o primeiro.")

    def new_quote(self):
        clients, client_map = self.client_options()
        if not clients:
            messagebox.showinfo("Orçamentos", "Cadastre um cliente primeiro.",
                                parent=self.root)
            self.show_tab("clientes")
            return
        (first_client, vehicle_options, vehicle_map,
         initial_vehicle, on_client_change) = self.client_vehicle_picker(client_map)
        created = {}

        def create(data):
            created["id"] = self.db.create_quote(
                client_map[data["client"]], vehicle_map.get(data["vehicle"]),
                checked("valid_until", lambda: data["valid_until"]),
                checked("discount", lambda: parse_money(
                    data["discount"], "Desconto (R$)")),
                data["notes"])
            self.refresh_all()

        data = self.ask("Novo orçamento", [
            ("client", "Cliente", "combo", list(client_map)),
            ("vehicle", "Veículo", "combo", vehicle_options),
            ("valid_until", "Validade (dd/mm/aaaa)", "text", None),
            ("discount", "Desconto (R$)", "text", None),
            ("notes", "Observações", "text", None),
        ], {"client": first_client, "vehicle": initial_vehicle,
            "valid_until": format_date_br((date.today() + timedelta(days=15)).isoformat()),
            "discount": "0,00"}, on_change={"client": on_client_change},
            on_submit=create)
        if data and created.get("id"):
            self.quote_detail(created["id"])

    def quote_detail_selected(self):
        quote_id = selected_id(self.quotes_tree)
        if quote_id:
            self.quote_detail(quote_id)

    def quote_detail(self, quote_id):
        quote = self.db.get_quote(quote_id)
        if not quote:
            return
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Orçamento #{quote_id} — {quote['status_label']}")
        dialog.configure(bg=CONTENT_BG)
        dialog.geometry("920x620")
        dialog.minsize(720, 520)
        dialog.transient(self.root)
        body = tk.Frame(dialog, bg=CONTENT_BG)
        body.pack(fill="both", expand=True, padx=18, pady=16)

        header_card = card(body)
        header_card.pack(fill="x")
        header = tk.Frame(header_card, bg=CARD_BG)
        header.pack(fill="x", padx=16, pady=13)
        title_row = tk.Frame(header, bg=CARD_BG)
        title_row.pack(fill="x")
        label(title_row, f"Orçamento #{quote_id}", size=14, bold=True).pack(
            side="left")
        status_pill(title_row, quote["status_label"], quote["status"]).pack(
            side="left", padx=(12, 0), pady=(3, 0))
        vehicle_text = " ".join(part for part in (
            quote["brand"] or "", quote["model"] or "", quote["plate"] or "") if part)
        label(header,
              f"Cliente: {quote['client_name']}   ·   Veículo: {vehicle_text or '—'}"
              f"   ·   Validade: {format_date_br(quote['valid_until'])}",
              fg=TEXT_SECONDARY).pack(anchor="w", pady=(5, 0))
        if quote.get("notes"):
            label(header, quote["notes"], size=9, italic=True,
                  fg=TEXT_MUTED).pack(anchor="w", pady=(3, 0))

        buttons = tk.Frame(body, bg=CONTENT_BG)
        buttons.pack(side="bottom", fill="x", pady=(14, 0))
        options_card = card(body)
        options_card.pack(side="bottom", fill="x", pady=(12, 0))
        options = tk.Frame(options_card, bg=CARD_BG)
        options.pack(fill="x", padx=16, pady=12)
        label(options, "Status:", fg=TEXT_SECONDARY).pack(side="left")
        status_var = tk.StringVar(value=quote["status_label"])
        ttk.Combobox(options, textvariable=status_var, state="readonly", width=18,
                     values=list(QUOTE_STATUS_LABELS.values())).pack(
                         side="left", padx=(8, 20))
        label(options, "Desconto (R$):", fg=TEXT_SECONDARY).pack(side="left")
        discount_var = tk.StringVar(value=money_entry(quote["discount_cents"]))
        discount_widget = EntryField(options, textvariable=discount_var,
                                     width=14)
        discount_widget.pack(side="left", padx=(8, 0))
        total_label = label(options, "", size=12, bold=True, fg=ACCENT_PRESSED)
        total_label.pack(side="right")

        items_card = card(body)
        items_card.pack(fill="both", expand=True, pady=(12, 0))
        items_header = card_header(items_card, "Itens do orçamento")
        holder = tk.Frame(items_card, bg=CARD_BG)
        holder.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        items_tree = make_tree(holder, [
            ("Descrição", 400, "w", True), ("Qtd.", 70, "center"),
            ("Unitário", 124, "e"), ("Subtotal", 134, "e")], height=9)

        def reload_items():
            items_tree.delete(*items_tree.get_children())
            items = self.db.quote_items(quote_id)
            for item in items:
                add_row(items_tree, str(item["id"]), (
                    item["description"], f"{item['qty']:g}",
                    format_brl(item["unit_cents"]),
                    format_brl(round(item["qty"] * item["unit_cents"]))))
            set_empty(items_tree,
                      None if items else "Nenhum item ainda. Adicione serviços "
                                         "do catálogo pelo botão acima.")
            total_label.config(text=f"Total: {format_brl(self.db.quote_total(quote_id))}")
        reload_items()

        def save_quote():
            status = {v: k for k, v in QUOTE_STATUS_LABELS.items()}[status_var.get()]
            self.db.update_quote(
                quote_id, status=status,
                discount_cents=parse_money(discount_var.get(),
                                           "Desconto (R$)",
                                           field_key="discount"))
            reload_items()
            self.refresh_all()

        def add_item():
            services = self.db.list_services()
            if not services:
                messagebox.showinfo(
                    "Orçamento", "Nenhum serviço no catálogo. Cadastre em "
                    "\"Serviços e preços\" primeiro.", parent=dialog)
                return
            mapping = {f"{s['name']} — {format_brl(s['price_cents'])}": s
                       for s in services}

            def submit(data):
                service = mapping.get(data["service"])
                if service is None:
                    raise ValidationError(
                        "Serviço: selecione um serviço da lista.",
                        field="service")
                self.db.add_quote_item(
                    quote_id, service["name"], parse_qty(data["qty"]),
                    service["price_cents"], service["id"])
                reload_items()
                self.refresh_all()

            FormDialog(dialog, "Adicionar item do catálogo", [
                ("service", "Serviço", "combo", list(mapping)),
                ("qty", "Quantidade", "text", None),
            ], {"service": next(iter(mapping), ""), "qty": "1"},
                on_submit=submit)

        def remove_item():
            item_id = selected_id(items_tree)
            if item_id:
                self.db.remove_quote_item(item_id)
                reload_items()
                self.refresh_all()

        ttk.Button(items_header, text="Remover item", style="SmallDanger.TButton",
                   command=remove_item).pack(side="right")
        ttk.Button(items_header, text="Adicionar item",
                   style="SmallSecondary.TButton",
                   command=add_item).pack(side="right", padx=(0, 8))

        def approve():
            def do_approve():
                save_quote()
                os_id = self.db.approve_quote(quote_id)
                messagebox.showinfo("Orçamento aprovado",
                                    f"Ordem de serviço #{os_id} gerada no kanban.",
                                    parent=dialog)
                dialog.destroy()
                self.refresh_all()
                self.show_tab("os")
            self.guard(do_approve, parent=dialog,
                       widgets={"discount": discount_widget})

        ttk.Button(buttons, text="Gerar PDF", style="Primary.TButton",
                   command=lambda: self.generate_quote_pdf(
                       quote_id, parent=dialog, before=save_quote)).pack(
                           side="left")
        ttk.Button(buttons, text="Aprovar (gera OS)", style="Primary.TButton",
                   command=approve).pack(side="right")
        ttk.Button(buttons, text="Salvar", style="Secondary.TButton",
                   command=lambda: self.guard(save_quote, parent=dialog,
                                               widgets={"discount": discount_widget})).pack(
                       side="right", padx=(0, 8))
        ttk.Button(buttons, text="Fechar", style="Secondary.TButton",
                   command=dialog.destroy).pack(side="right", padx=(0, 8))
        center_window(dialog, self.root)
        return dialog

    def generate_service_order_pdf(self, os_id, parent=None, before=None,
                                   widgets=None):
        """Gera o PDF da OS, salvando antes as edições pendentes do detalhe.

        Erro de validação ou de gravação não fecha o detalhe nem descarta
        o que foi digitado: o aviso aparece e o usuário corrige na tela.
        """
        parent = parent or self.root
        order = self.db.get_service_order(os_id)
        if not order:
            messagebox.showwarning("Ordem de serviço",
                                   "Ordem de serviço não encontrada.",
                                   parent=parent)
            return None
        try:
            if before is not None:
                before()
        except ValidationError as exc:
            messagebox.showwarning(
                "Verifique os dados",
                f"{exc}\n\nCorrija o campo e tente gerar o PDF de novo. "
                "Nada do que você digitou foi perdido.", parent=parent)
            widget = (widgets or {}).get(exc.field) if exc.field else None
            if widget is not None:
                widget.focus_set()
            return None
        path = filedialog.asksaveasfilename(
            parent=parent, title="Salvar ordem de serviço em PDF",
            defaultextension=".pdf",
            initialfile=suggested_service_order_pdf_filename(self.db, os_id),
            filetypes=[("PDF", "*.pdf")])
        if not path:
            return None
        try:
            export_service_order_pdf(self.db, os_id, path)
        except (OSError, ValueError) as exc:
            messagebox.showerror(
                "Gerar PDF",
                f"Não consegui gerar o PDF da ordem de serviço:\n{exc}",
                parent=parent)
            return None
        self.refresh_all()
        self.open_generated_file(path, parent=parent)
        return path

    def generate_quote_pdf(self, quote_id=None, parent=None, before=None):
        """Gera o PDF do orçamento selecionado para entregar ao cliente."""
        parent = parent or self.root
        if quote_id is None:
            quote_id = selected_id(self.quotes_tree)
        if not quote_id:
            messagebox.showinfo(
                "Orçamentos",
                "Selecione um orçamento na tabela para gerar o PDF dele.",
                parent=parent)
            return None
        quote = self.db.get_quote(quote_id)
        if not quote:
            messagebox.showwarning("Orçamentos", "Orçamento não encontrado.",
                                   parent=parent)
            return None
        path = filedialog.asksaveasfilename(
            parent=parent, title="Salvar orçamento em PDF",
            defaultextension=".pdf",
            initialfile=suggested_quote_pdf_filename(self.db, quote_id),
            filetypes=[("PDF", "*.pdf")])
        if not path:
            return None
        try:
            if before is not None:
                before()
            export_quote_pdf(self.db, quote_id, path)
        except ValidationError as exc:
            messagebox.showwarning(
                "Verifique os dados",
                f"{exc}\n\nCorrija o campo e tente gerar o PDF de novo. "
                "Nada do que você digitou foi perdido.", parent=parent)
            return None
        except (OSError, ValueError) as exc:
            messagebox.showerror(
                "Gerar PDF",
                f"Não consegui gerar o PDF do orçamento:\n{exc}",
                parent=parent)
            return None
        self.refresh_all()
        self.open_generated_file(path, parent=parent)
        return path

    def approve_selected_quote(self):
        quote_id = selected_id(self.quotes_tree)
        if not quote_id:
            messagebox.showinfo("Orçamentos", "Selecione um orçamento.",
                                parent=self.root)
            return

        def approve():
            os_id = self.db.approve_quote(quote_id)
            messagebox.showinfo("Orçamento aprovado",
                                f"Ordem de serviço #{os_id} gerada no kanban.",
                                parent=self.root)
            self.refresh_all()
            self.show_tab("os")
        self.guard(approve)

    def delete_selected_quote(self):
        quote_id = selected_id(self.quotes_tree)
        if quote_id and messagebox.askyesno("Orçamentos", "Excluir este orçamento?",
                                            parent=self.root):
            self.guard(lambda: (self.db.delete_quote(quote_id), self.refresh_all()))

    # ---------- serviços e preços (tabela) ----------
    def _search_toolbar(self, frame, placeholder, on_search, new_text, on_new):
        toolbar = tk.Frame(frame, bg=CONTENT_BG)
        toolbar.pack(fill="x")
        field = EntryField(toolbar, width=34, placeholder=placeholder)
        field.pack(side="left")
        field.bind_return(on_search)
        field.entry.bind("<KeyRelease>", lambda _e: on_search())
        ttk.Button(toolbar, text=new_text, style="Primary.TButton",
                   command=on_new).pack(side="right")
        return field

    def _build_services(self):
        frame = self.tabs["servicos"]
        self.service_search = self._search_toolbar(
            frame, "Buscar serviço ou categoria…", self.refresh_services,
            "Novo serviço", self.new_service)
        table_card = card(frame)
        table_card.pack(fill="both", expand=True, pady=(14, 0))
        holder = tk.Frame(table_card, bg=CARD_BG)
        holder.pack(fill="both", expand=True, padx=14, pady=14)
        self.services_tree = make_tree(holder, [
            ("Serviço", 252, "w"), ("Categoria", 132, "w"),
            ("Preço", 120, "e"), ("Tempo estimado", 130, "center"),
            ("Descrição", 300, "w", True)], height=16)
        self.services_tree.bind("<Double-Button-1>", lambda _e: self.edit_service())
        actions = tk.Frame(frame, bg=CONTENT_BG)
        actions.pack(fill="x", pady=(12, 0))
        ttk.Button(actions, text="Editar", style="Secondary.TButton",
                   command=self.edit_service).pack(side="left")
        ttk.Button(actions, text="Excluir", style="Danger.TButton",
                   command=self.delete_service).pack(side="left", padx=8)

    def refresh_services(self):
        self.services_tree.delete(*self.services_tree.get_children())
        services = self.db.list_services(self.service_search.value())
        for service in services:
            add_row(self.services_tree, str(service["id"]), (
                service["name"], service["category"],
                format_brl(service["price_cents"]),
                f"{service['duration_min']} min", service["description"]))
        set_empty(self.services_tree,
                  None if services else "Nenhum serviço encontrado para essa busca.")

    def _service_form(self, title, initial, on_values):
        """Formulário de serviço; on_values(valores) grava. Erro de campo
        mantém a tela aberta com tudo digitado."""
        initial = initial or {}

        def submit(data):
            if not data["name"]:
                raise ValidationError(
                    "Nome do serviço: informe o nome, ex.: Troca de óleo.",
                    field="name")
            on_values((
                data["name"], data["category"],
                parse_money(data["price"], "Preço (R$)", field_key="price"),
                parse_int(data["duration"] or "60", "Tempo estimado (min)",
                          minimum=1, field_key="duration"),
                data["description"]))

        return self.ask(title, [
            ("name", "Nome do serviço", "text", None),
            ("category", "Categoria", "text", None),
            ("price", "Preço (R$)", "text", None),
            ("duration", "Tempo estimado (min)", "text", None),
            ("description", "Descrição", "text", None),
        ], {"name": initial.get("name", ""),
            "category": initial.get("category", "Geral"),
            "price": money_entry(initial.get("price_cents", 0)),
            "duration": str(initial.get("duration_min", 60)),
            "description": initial.get("description", "")},
            on_submit=submit)

    def new_service(self):
        self._service_form("Novo serviço", None, lambda values: (
            self.db.create_service(*values), self.refresh_all()))

    def edit_service(self):
        service_id = selected_id(self.services_tree)
        if not service_id:
            return
        self._service_form("Editar serviço", self.db.get_service(service_id),
                           lambda values: (
                               self.db.update_service(service_id, *values),
                               self.refresh_all()))

    def delete_service(self):
        service_id = selected_id(self.services_tree)
        if service_id and messagebox.askyesno(
                "Serviços", "Excluir este serviço do catálogo?", parent=self.root):
            self.db.delete_service(service_id)
            self.refresh_all()

    # ---------- clientes e veículos (tabelas + histórico em tabela) ----------
    def _build_clients(self):
        frame = self.tabs["clientes"]
        self.client_search = self._search_toolbar(
            frame, "Buscar por nome ou placa…", self.refresh_clients,
            "Novo cliente", self.new_client)
        table_card = card(frame)
        table_card.pack(fill="x", pady=(14, 0))
        holder = tk.Frame(table_card, bg=CARD_BG)
        holder.pack(fill="both", expand=True, padx=14, pady=14)
        self.clients_tree = make_tree(holder, [
            ("Cliente", 280, "w", True), ("Telefone", 160, "w"),
            ("Veículos", 90, "center"), ("Visitas", 84, "center"),
            ("Última visita", 130, "center"), ("Total gasto", 140, "e")],
            height=4)
        self.clients_tree.bind("<<TreeviewSelect>>",
                               lambda _e: self._client_selected())
        actions = tk.Frame(frame, bg=CONTENT_BG)
        actions.pack(fill="x", pady=(12, 0))
        for text, command, style_name in [
                ("Editar cliente", self.edit_client, "Secondary.TButton"),
                ("Excluir cliente", self.delete_client, "Danger.TButton"),
                ("Novo veículo", self.new_vehicle, "Secondary.TButton"),
                ("Editar veículo", self.edit_vehicle, "Secondary.TButton"),
                ("Excluir veículo", self.delete_vehicle, "Danger.TButton"),
                ("Exportar dados", self.export_client_data,
                 "Secondary.TButton"),
                ("Anonimizar", self.anonymize_client, "Danger.TButton")]:
            ttk.Button(actions, text=text, style=style_name,
                       command=command).pack(side="left", padx=(0, 8))

        vehicles_card = card(frame)
        vehicles_card.pack(fill="x", pady=(12, 0))
        card_header(vehicles_card, "Veículos do cliente selecionado")
        holder = tk.Frame(vehicles_card, bg=CARD_BG)
        holder.pack(fill="x", padx=14, pady=(0, 14))
        self.vehicles_tree = make_tree(holder, [
            ("Placa", 130, "center"), ("Marca", 190, "w"),
            ("Modelo", 260, "w", True), ("Ano", 80, "center"),
            ("Cor", 140, "w"), ("KM", 120, "e")], height=2)

        history_card = card(frame)
        history_card.pack(fill="both", expand=True, pady=(12, 0))
        history_header = card_header(history_card, "Histórico de atendimentos")
        self.history_label = label(history_header, "", size=9, fg=TEXT_MUTED)
        self.history_label.pack(side="left", padx=(8, 0), pady=(3, 0))
        holder = tk.Frame(history_card, bg=CARD_BG)
        holder.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.history_tree = make_tree(holder, [
            ("Data", 96, "center"), ("OS", 52, "center"),
            ("Placa", 104, "center"), ("Serviços", 260, "w", True),
            ("KM", 72, "e"), ("Mecânico", 118, "w"),
            ("Status", 146, "center"), ("Valor", 112, "e")], height=4)

    def refresh_clients(self):
        if self._refreshing_clients:
            return
        self._refreshing_clients = True
        try:
            current = selected_id(self.clients_tree)
            self.clients_tree.delete(*self.clients_tree.get_children())
            clients = self.db.list_clients(self.client_search.value())
            for client in clients:
                add_row(self.clients_tree, str(client["id"]), (
                    client["name"], client["phone"] or "—",
                    client["vehicles_count"], client["visits"],
                    format_date_br(client["last_visit"]) or "—",
                    format_brl(client["total_spent_cents"])))
            set_empty(self.clients_tree,
                      None if clients else "Nenhum cliente encontrado. "
                                           "Clique em “Novo cliente” para cadastrar.")
            if current and self.clients_tree.exists(str(current)):
                self.clients_tree.selection_set(str(current))
            self._load_client_details(selected_id(self.clients_tree))
        finally:
            self._refreshing_clients = False

    def _select_client(self, client_id):
        if self.clients_tree.exists(str(client_id)):
            self.clients_tree.selection_set(str(client_id))
            self._load_client_details(client_id)

    def _client_selected(self):
        if not self._refreshing_clients:
            self._load_client_details(selected_id(self.clients_tree))

    def _load_client_details(self, client_id):
        self.vehicles_tree.delete(*self.vehicles_tree.get_children())
        self.history_tree.delete(*self.history_tree.get_children())
        if not client_id:
            self.history_label.config(text="selecione um cliente acima")
            set_empty(self.vehicles_tree, "Selecione um cliente para ver os veículos.")
            set_empty(self.history_tree,
                      "Selecione um cliente para ver o histórico de atendimentos.")
            return
        vehicles = self.db.list_vehicles(client_id)
        for vehicle in vehicles:
            add_row(self.vehicles_tree, str(vehicle["id"]), (
                vehicle["plate"], vehicle["brand"], vehicle["model"],
                vehicle["year"] or "—", vehicle["color"], vehicle["km"]))
        set_empty(self.vehicles_tree,
                  None if vehicles else "Este cliente ainda não tem veículo cadastrado.")
        history = self.db.client_history(client_id)
        total = sum(h["total_cents"] for h in history)
        client = self.db.get_client(client_id)
        self.history_label.config(
            text=f"{client['name']} — {len(history)} atendimento(s), "
                 f"total {format_brl(total)}")
        for row in history:
            add_row(self.history_tree, str(row["id"]), (
                format_date_br(row["opened_at"]), f"#{row['id']}",
                row["plate"] or "—", row["services"], row["km"],
                row["mechanic"] or "—", row["status_label"],
                format_brl(row["total_cents"])), status=row["status"])
        set_empty(self.history_tree,
                  None if history else "Nenhum atendimento registrado para este cliente.")

    def _client_form(self, title, initial, on_data):
        initial = initial or {}

        def submit(data):
            if not data["name"]:
                raise ValidationError(
                    "Nome: informe o nome do cliente.", field="name")
            if data["email"] and "@" not in data["email"]:
                raise ValidationError(
                    "E-mail: parece incompleto. Lance no formato "
                    "nome@exemplo.com, ou deixe em branco.", field="email")
            on_data(data)

        return self.ask(title, [
            ("name", "Nome", "text", None),
            ("phone", "Telefone/WhatsApp", "text", None),
            ("email", "E-mail", "text", None),
            ("document", "CPF/CNPJ", "text", None),
            ("address", "Endereço", "text", None),
            ("notes", "Observações", "text", None),
        ], {k: initial.get(k, "") for k in
            ("name", "phone", "email", "document", "address", "notes")},
            on_submit=submit)

    def new_client(self):
        self._client_form("Novo cliente", None, lambda data: (
            self.db.create_client(**data), self.refresh_all()))

    def edit_client(self):
        client_id = selected_id(self.clients_tree)
        if not client_id:
            return
        self._client_form("Editar cliente", self.db.get_client(client_id),
                          lambda data: (
                              self.db.update_client(client_id, **data),
                              self.refresh_all()))

    def delete_client(self):
        client_id = selected_id(self.clients_tree)
        if client_id and messagebox.askyesno("Clientes", "Excluir este cliente?",
                                             parent=self.root):
            self.guard(lambda: (self.db.delete_client(client_id), self.refresh_all()))

    def export_client_data(self):
        client_id = selected_id(self.clients_tree)
        if not client_id:
            messagebox.showinfo("Clientes", "Selecione um cliente primeiro.",
                                parent=self.root)
            return
        path = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=".json",
            initialfile=f"dados-cliente-{client_id}.json",
            filetypes=[("Dados do cliente (JSON)", "*.json")])
        if not path:
            return

        def export():
            data = self.db.export_client_data(client_id)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
            messagebox.showinfo(
                "Exportar dados",
                f"Dados exportados para:\n{path}\n\nO arquivo contém "
                "dados pessoais: guarde com proteção e envie só para "
                "quem tem direito a eles.", parent=self.root)

        self.guard(export)

    def anonymize_client(self):
        client_id = selected_id(self.clients_tree)
        if not client_id:
            messagebox.showinfo("Clientes", "Selecione um cliente primeiro.",
                                parent=self.root)
            return
        if messagebox.askyesno(
                "Anonimizar cliente",
                "Apagar nome, contato, documento, endereço, observações "
                "e placas deste cliente, mantendo datas e valores do "
                "histórico financeiro?\n\nIsso é irreversível. Se "
                "precisar dos dados, exporte antes.", parent=self.root):
            self.guard(lambda: (self.db.anonymize_client(client_id),
                                self.refresh_all()))

    def _vehicle_form(self, title, initial, on_data):
        initial = initial or {}

        def submit(data):
            year = parse_int(data["year"], "Ano", minimum=0,
                             field_key="year") or None
            if year is not None and not (1950 <= year <= date.today().year + 1):
                raise ValidationError(
                    f"Ano: '{data['year']}' não parece um ano de veículo. "
                    f"Lance um ano entre 1950 e {date.today().year + 1}, "
                    "ex.: 2021, ou deixe em branco.", field="year")
            data = dict(data)
            data["year"] = year
            data["km"] = parse_int(data["km"], "KM atual", minimum=0,
                                   field_key="km")
            on_data(data)

        return self.ask(title, [
            ("plate", "Placa", "text", None), ("brand", "Marca", "text", None),
            ("model", "Modelo", "text", None), ("year", "Ano", "text", None),
            ("color", "Cor", "text", None), ("km", "KM atual", "text", None),
        ], {"plate": initial.get("plate", ""), "brand": initial.get("brand", ""),
            "model": initial.get("model", ""),
            "year": str(initial.get("year") or ""),
            "color": initial.get("color", ""),
            "km": str(initial.get("km") or 0)}, on_submit=submit)

    def new_vehicle(self):
        client_id = selected_id(self.clients_tree)
        if not client_id:
            messagebox.showinfo("Veículos", "Selecione um cliente primeiro.",
                                parent=self.root)
            return
        self._vehicle_form("Novo veículo", None, lambda data: (
            self.db.create_vehicle(client_id, **data), self.refresh_all()))

    def edit_vehicle(self):
        vehicle_id = selected_id(self.vehicles_tree)
        if not vehicle_id:
            return
        vehicle = next((v for v in self.db.list_vehicles()
                        if v["id"] == vehicle_id), None)
        self._vehicle_form("Editar veículo", vehicle, lambda data: (
            self.db.update_vehicle(vehicle_id, **data), self.refresh_all()))

    def delete_vehicle(self):
        vehicle_id = selected_id(self.vehicles_tree)
        if vehicle_id and messagebox.askyesno("Veículos", "Excluir este veículo?",
                                              parent=self.root):
            self.guard(lambda: (self.db.delete_vehicle(vehicle_id),
                                self.refresh_all()))

    # ---------- peças e estoque ----------
    def _build_parts(self):
        frame = self.tabs["pecas"]
        self.part_search = self._search_toolbar(
            frame, "Buscar peça ou código…", self.refresh_parts,
            "Nova peça", self.new_part)
        table_card = card(frame)
        table_card.pack(fill="both", expand=True, pady=(14, 0))
        holder = tk.Frame(table_card, bg=CARD_BG)
        holder.pack(fill="both", expand=True, padx=14, pady=14)
        self.parts_tree = make_tree(holder, [
            ("Peça", 340, "w", True), ("Código", 140, "center"),
            ("Custo", 130, "e"), ("Preço de venda", 150, "e"),
            ("Estoque", 110, "center"), ("Estoque mínimo", 140, "center")],
            height=16)
        self.parts_tree.bind("<Double-Button-1>", lambda _e: self.edit_part())
        actions = tk.Frame(frame, bg=CONTENT_BG)
        actions.pack(fill="x", pady=(12, 0))
        ttk.Button(actions, text="Editar", style="Secondary.TButton",
                   command=self.edit_part).pack(side="left")
        ttk.Button(actions, text="Excluir", style="Danger.TButton",
                   command=self.delete_part).pack(side="left", padx=8)
        label(actions, "Peças em vermelho estão no estoque mínimo ou abaixo dele.",
              size=9, fg=TEXT_MUTED, bg=CONTENT_BG).pack(side="right", pady=7)

    def refresh_parts(self):
        self.parts_tree.delete(*self.parts_tree.get_children())
        parts = self.db.list_parts(self.part_search.value())
        for part in parts:
            low = part["stock"] <= part["min_stock"]
            add_row(self.parts_tree, str(part["id"]), (
                part["name"], part["code"] or "—",
                format_brl(part["cost_cents"]), format_brl(part["sale_cents"]),
                format_qty(part["stock"]), format_qty(part["min_stock"])),
                status="estoque_baixo" if low else None)
        set_empty(self.parts_tree,
                  None if parts else "Nenhuma peça encontrada. Clique em "
                                     "“Nova peça” para cadastrar.")

    def _part_form(self, title, initial, on_values):
        initial = initial or {}

        def submit(data):
            if not data["name"]:
                raise ValidationError(
                    "Nome da peça: informe o nome, ex.: Filtro de óleo.",
                    field="name")
            on_values((
                data["name"], data["code"],
                parse_money(data["cost"], "Custo (R$)", field_key="cost"),
                parse_money(data["sale"], "Preço de venda (R$)",
                            field_key="sale"),
                parse_stock(data["stock"], "Estoque atual",
                            field_key="stock"),
                parse_stock(data["min_stock"], "Estoque mínimo",
                            field_key="min_stock")))

        return self.ask(title, [
            ("name", "Nome da peça", "text", None),
            ("code", "Código", "text", None),
            ("cost", "Custo (R$)", "text", None),
            ("sale", "Preço de venda (R$)", "text", None),
            ("stock", "Estoque atual", "text", None),
            ("min_stock", "Estoque mínimo", "text", None),
        ], {"name": initial.get("name", ""), "code": initial.get("code", ""),
            "cost": money_entry(initial.get("cost_cents", 0)),
            "sale": money_entry(initial.get("sale_cents", 0)),
            "stock": format_qty(initial.get("stock", 0)),
            "min_stock": format_qty(initial.get("min_stock", 0))},
            on_submit=submit)

    def new_part(self):
        self._part_form("Nova peça", None, lambda values: (
            self.db.create_part(*values), self.refresh_all()))

    def edit_part(self):
        part_id = selected_id(self.parts_tree)
        if not part_id:
            return
        self._part_form("Editar peça", self.db.get_part(part_id),
                        lambda values: (
                            self.db.update_part(part_id, *values),
                            self.refresh_all()))

    def delete_part(self):
        part_id = selected_id(self.parts_tree)
        if part_id and messagebox.askyesno("Peças", "Excluir esta peça?",
                                           parent=self.root):
            self.db.delete_part(part_id)
            self.refresh_all()

    # ---------- financeiro ----------
    def _build_finance(self):
        frame = self.tabs["financeiro"]
        cards = tk.Frame(frame, bg=CONTENT_BG)
        cards.pack(fill="x")
        self.finance_labels = {}
        self.finance_captions = {}
        for col, (key, title, color) in enumerate([
                ("received", "RECEBIDO NO MÊS", "#16A34A"),
                ("open", "EM ABERTO", "#D97706"),
                ("overdue", "VENCIDO", "#DC2626")]):
            box, value, caption = self._kpi_card(cards, title, color)
            box.grid(row=0, column=col, sticky="nsew",
                     padx=(0 if col == 0 else 6, 0 if col == 2 else 6))
            cards.columnconfigure(col, weight=1, uniform="fin")
            self.finance_labels[key] = value
            self.finance_captions[key] = caption
        self.finance_methods = label(frame, "", size=9, fg=TEXT_SECONDARY,
                                     bg=CONTENT_BG)
        self.finance_methods.pack(anchor="w", pady=(10, 0))
        toolbar = tk.Frame(frame, bg=CONTENT_BG)
        toolbar.pack(fill="x", pady=(12, 0))
        label(toolbar, "Mostrar:", fg=TEXT_SECONDARY, bg=CONTENT_BG).pack(
            side="left", pady=6)
        self.finance_filter = tk.StringVar(value="Todas")
        combo = ttk.Combobox(toolbar, textvariable=self.finance_filter,
                             state="readonly", values=["Todas", "Em aberto", "Pagas"],
                             width=16)
        combo.pack(side="left", padx=8)
        combo.bind("<<ComboboxSelected>>", lambda _e: self.refresh_finance())
        table_card = card(frame)
        table_card.pack(fill="both", expand=True, pady=(12, 0))
        holder = tk.Frame(table_card, bg=CARD_BG)
        holder.pack(fill="both", expand=True, padx=14, pady=14)
        self.receivables_tree = make_tree(holder, [
            ("Nº", 60, "center"), ("Descrição", 320, "w", True),
            ("Valor", 134, "e"), ("Vencimento", 120, "center"),
            ("Status", 122, "center"), ("Pago em", 120, "center"),
            ("Forma", 150, "w")], height=11)
        self.receivables_tree.bind("<Double-Button-1>",
                                   lambda _e: self.register_payment())
        actions = tk.Frame(frame, bg=CONTENT_BG)
        actions.pack(fill="x", pady=(12, 0))
        ttk.Button(actions, text="Registrar pagamento", style="Primary.TButton",
                   command=self.register_payment).pack(side="left")
        ttk.Button(actions, text="Estornar último pagamento",
                   style="Secondary.TButton",
                   command=self.reverse_payment).pack(side="left", padx=8)

    def refresh_finance(self):
        summary = self.db.financial_summary()
        self.finance_labels["received"].config(
            text=format_brl(summary["received_cents"]))
        self.finance_captions["received"].config(
            text=f"{summary['received_count']} pagamento(s) no mês")
        self.finance_labels["open"].config(text=format_brl(summary["open_cents"]))
        self.finance_captions["open"].config(
            text=f"{summary['open_count']} conta(s) a receber")
        self.finance_labels["overdue"].config(
            text=format_brl(summary["overdue_cents"]))
        self.finance_captions["overdue"].config(
            text=f"{summary['overdue_count']} conta(s) vencida(s)")
        by_method = "   ·   ".join(
            f"{m['payment_method'] or 'Outros'}: {format_brl(m['total'])}"
            for m in summary["by_method"]) or "sem recebimentos no mês"
        self.finance_methods.config(
            text=f"Recebido no mês por forma de pagamento:  {by_method}")
        status_map = {"Todas": None, "Em aberto": "aberto", "Pagas": "pago"}
        self.receivables_tree.delete(*self.receivables_tree.get_children())
        receivables = self.db.list_receivables(status_map[self.finance_filter.get()])
        today_iso = date.today().isoformat()
        for rec in receivables:
            if rec["status"] == "pago":
                status, status_text = "pago", "Pago"
            elif rec["due_date"] and rec["due_date"] < today_iso:
                status, status_text = "vencido", "Vencido"
            elif rec["status"] == "parcial":
                status, status_text = "aberto", "Parcial"
            else:
                status, status_text = "aberto", "Em aberto"
            add_row(self.receivables_tree, str(rec["id"]), (
                f"#{rec['id']}", rec["description"],
                format_brl(rec.get("balance_cents",
                                    rec["amount_cents"])),
                format_date_br(rec["due_date"]), status_text,
                format_date_br(rec["paid_at"]) or "—",
                rec["payment_method"] or "—"), status=status)
        set_empty(self.receivables_tree,
                  None if receivables else "Nenhuma conta a receber aqui. "
                                           "Entregue uma OS para gerar a cobrança.")

    def register_payment(self):
        receivable_id = selected_id(self.receivables_tree)
        if not receivable_id:
            messagebox.showinfo("Financeiro", "Selecione uma conta a receber.",
                                parent=self.root)
            return

        rec = next((r for r in self.db.list_receivables()
                    if r["id"] == receivable_id), None)
        balance = rec["balance_cents"] if rec else 0

        def submit(data):
            self.db.register_payment(
                receivable_id, data["method"], data["date"],
                amount_cents=parse_money(
                    data["amount"], "Valor do pagamento (R$)",
                    field_key="amount"))
            self.refresh_all()

        self.ask("Registrar pagamento", [
            ("amount", "Valor do pagamento (R$)", "text", None),
            ("method", "Forma de pagamento", "combo",
             ["Pix", "Cartão de crédito", "Cartão de débito", "Dinheiro",
              "Boleto"]),
            ("date", "Data do pagamento (dd/mm/aaaa)", "text", None),
        ], {"amount": money_entry(balance), "method": "Pix",
            "date": format_date_br(date.today().isoformat())},
            on_submit=submit)

    def reverse_payment(self):
        receivable_id = selected_id(self.receivables_tree)
        if not receivable_id:
            messagebox.showinfo("Financeiro", "Selecione uma conta a receber.",
                                parent=self.root)
            return
        payments = [p for p in self.db.list_payments(receivable_id)
                    if not p["reversed_at"]]
        if not payments:
            messagebox.showinfo(
                "Financeiro", "Esta conta não tem pagamento para estornar.",
                parent=self.root)
            return
        last = payments[-1]
        if messagebox.askyesno(
                "Estornar pagamento",
                f"Estornar o pagamento de {format_brl(last['amount_cents'])}"
                f" de {format_date_br(last['paid_at'])}? O lançamento fica"
                " registrado como estornado e o saldo volta a ficar"
                " em aberto.", parent=self.root):
            self.guard(lambda: (
                self.db.reverse_payment(last["id"]),
                self.refresh_all()))

    def _build_reports(self):
        frame = self.tabs["relatorios"]
        toolbar = tk.Frame(frame, bg=CONTENT_BG)
        toolbar.pack(fill="x")
        label(toolbar, "Período:", fg=TEXT_SECONDARY, bg=CONTENT_BG).pack(
            side="left", pady=6)
        first, last = month_bounds(date.today().isoformat())
        self.report_start_var = tk.StringVar(value=format_date_br(first))
        self.report_start_field = EntryField(
            toolbar, textvariable=self.report_start_var, width=13)
        self.report_start_field.pack(side="left", padx=(8, 6))
        label(toolbar, "até", fg=TEXT_SECONDARY, bg=CONTENT_BG).pack(
            side="left", pady=6)
        self.report_end_var = tk.StringVar(value=format_date_br(last))
        self.report_end_field = EntryField(
            toolbar, textvariable=self.report_end_var, width=13)
        self.report_end_field.pack(side="left", padx=(6, 12))
        ttk.Button(toolbar, text="Atualizar prévia", style="Secondary.TButton",
                   command=self.refresh_reports).pack(side="left")
        ttk.Button(toolbar, text="Gerar relatório", style="Primary.TButton",
                   command=self.generate_report_dialog).pack(
                       side="left", padx=(8, 0))
        label(toolbar, "Escolha o tipo, o período e o formato (PDF ou CSV).",
              size=9, fg=TEXT_MUTED, bg=CONTENT_BG).pack(
                  side="left", padx=(14, 0), pady=6)

        summary_card = card(frame)
        summary_card.pack(fill="x", pady=(14, 0))
        tk.Frame(summary_card, bg="#16A34A", width=4).pack(side="left", fill="y")
        summary_inner = tk.Frame(summary_card, bg=CARD_BG)
        summary_inner.pack(side="left", fill="both", expand=True, padx=16, pady=12)
        label(summary_inner, "FATURAMENTO RECEBIDO NO PERÍODO", size=9, bold=True,
              fg=TEXT_MUTED).pack(anchor="w")
        self.report_summary = label(summary_inner, "—", size=20, bold=True)
        self.report_summary.pack(anchor="w", pady=(2, 0))
        self.report_status_line = label(summary_inner, "", size=9,
                                        fg=TEXT_SECONDARY)
        self.report_status_line.pack(anchor="w")

        tables = tk.Frame(frame, bg=CONTENT_BG)
        tables.pack(fill="both", expand=True, pady=(14, 0))
        tables.rowconfigure(0, weight=1)
        services_card = card(tables)
        services_card.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        tables.columnconfigure(0, weight=1, uniform="reports")
        card_header(services_card, "Serviços mais vendidos")
        holder = tk.Frame(services_card, bg=CARD_BG)
        holder.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.report_services = make_tree(holder, [
            ("Serviço", 250, "w", True), ("Quantidade", 104, "center"),
            ("Total", 130, "e")], height=10)
        clients_card = card(tables)
        clients_card.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        tables.columnconfigure(1, weight=1, uniform="reports")
        card_header(clients_card, "Clientes que mais retornam")
        holder = tk.Frame(clients_card, bg=CARD_BG)
        holder.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.report_clients = make_tree(holder, [
            ("Cliente", 250, "w", True), ("Visitas (OS)", 110, "center"),
            ("Total", 130, "e")], height=10)
        self.refresh_reports()

    def refresh_reports(self):
        def generate():
            start = parse_date(self.report_start_var.get(), "Data inicial",
                               field_key="start")
            end = parse_date(self.report_end_var.get(), "Data final",
                             field_key="end")
            if start > end:
                raise ValidationError(
                    "Período: a data inicial é maior que a data final. "
                    "Lance as datas no formato dd/mm/aaaa, com a inicial "
                    "antes da final.", field="start")
            report = self.db.reports(start, end)
            self.report_summary.config(
                text=f"{format_brl(report['revenue_cents'])}"
                     f"   ·   {report['payments']} pagamento(s)")
            status_counts = {row["status"]: row["n"]
                             for row in report["orders_by_status"]}
            parts = [f"{OS_STATUS_LABELS.get(status, status)}: {count}"
                     for status, count in status_counts.items()]
            self.report_status_line.config(
                text="Ordens de serviço por status:  " + "   ·   ".join(parts)
                if parts else "Nenhuma ordem de serviço registrada ainda.")
            self.report_services.delete(*self.report_services.get_children())
            for row in report["top_services"]:
                add_row(self.report_services, "", (
                    row["description"], f"{row['qty']:g}",
                    format_brl(row["total_cents"])))
            set_empty(self.report_services,
                      None if report["top_services"]
                      else "Nenhum serviço vendido no período.")
            self.report_clients.delete(*self.report_clients.get_children())
            for row in report["top_clients"]:
                add_row(self.report_clients, "", (
                    row["name"], row["visits"], format_brl(row["total_cents"])))
            set_empty(self.report_clients,
                      None if report["top_clients"]
                      else "Nenhum cliente atendido no período.")
        self.guard(generate, widgets={
            "start": self.report_start_field,
            "end": self.report_end_field})

    def generate_report_dialog(self):
        """Diálogo de escolha: qual relatório, período e formato."""
        dialog = tk.Toplevel(self.root)
        dialog.title("Gerar relatório")
        dialog.configure(bg=CARD_BG)
        dialog.geometry("660x700")
        dialog.minsize(600, 640)
        dialog.transient(self.root)
        body = tk.Frame(dialog, bg=CARD_BG)
        body.pack(fill="both", expand=True, padx=24, pady=20)
        label(body, "Gerar relatório", size=15, bold=True).pack(anchor="w")
        label(body, "Escolha qual relatório gerar, o período e o formato "
                    "do arquivo.", size=9, fg=TEXT_MUTED).pack(
                        anchor="w", pady=(2, 14))

        label(body, "Tipo de relatório", size=10, bold=True,
              fg=TEXT_SECONDARY).pack(anchor="w", pady=(0, 6))
        type_var = tk.StringVar(value=REPORT_TYPES[0][0])
        options_frame = tk.Frame(body, bg=CARD_BG, highlightthickness=1,
                                 highlightbackground=BORDER,
                                 highlightcolor=BORDER)
        options_frame.pack(fill="x")
        radio_style = {"bg": CARD_BG, "fg": TEXT, "font": F(10, bold=True),
                       "activebackground": CARD_BG, "selectcolor": CARD_BG,
                       "highlightthickness": 0, "anchor": "w", "cursor": "hand2"}
        for key, title, description, uses_period in REPORT_TYPES:
            row = tk.Frame(options_frame, bg=CARD_BG)
            row.pack(fill="x", padx=12, pady=3)
            tk.Radiobutton(row, text=title, variable=type_var, value=key,
                           **radio_style).pack(anchor="w")
            label(row, description + ("" if uses_period else
                                      "  (situação atual, sem período)"),
                  size=9, fg=TEXT_MUTED).pack(anchor="w", padx=(24, 0))

        period_frame = tk.Frame(body, bg=CARD_BG)
        period_frame.pack(fill="x", pady=(16, 0))
        label(period_frame, "Período", size=10, bold=True,
              fg=TEXT_SECONDARY).pack(side="left", pady=6)
        start_var = tk.StringVar(value=self.report_start_var.get())
        start_field = EntryField(period_frame, textvariable=start_var, width=13)
        start_field.pack(side="left", padx=(12, 6))
        label(period_frame, "até", fg=TEXT_SECONDARY).pack(side="left", pady=6)
        end_var = tk.StringVar(value=self.report_end_var.get())
        end_field = EntryField(period_frame, textvariable=end_var, width=13)
        end_field.pack(side="left", padx=(6, 12))
        period_note = label(period_frame, "", size=9, fg=TEXT_MUTED)
        period_note.pack(side="left", pady=6)

        format_frame = tk.Frame(body, bg=CARD_BG)
        format_frame.pack(fill="x", pady=(14, 0))
        label(format_frame, "Formato", size=10, bold=True,
              fg=TEXT_SECONDARY).pack(side="left", pady=4)
        format_var = tk.StringVar(value="pdf")
        for value, text in (("pdf", "PDF (para imprimir/entregar)"),
                            ("csv", "CSV (planilha, abre no Excel)")):
            tk.Radiobutton(format_frame, text=text, variable=format_var,
                           value=value, **{**radio_style,
                                           "font": F(10)}).pack(
                                               side="left", padx=(12, 0))

        uses_period_by_key = {item[0]: item[3] for item in REPORT_TYPES}

        def sync_period(*_args):
            uses = uses_period_by_key.get(type_var.get(), True)
            state = "normal" if uses else "disabled"
            start_field.entry.configure(state=state)
            end_field.entry.configure(state=state)
            period_note.configure(
                text="" if uses else "Este relatório usa a situação atual.")
        type_var.trace_add("write", sync_period)
        sync_period()

        buttons = tk.Frame(body, bg=CARD_BG)
        buttons.pack(side="bottom", fill="x", pady=(18, 0))

        def generate():
            key = type_var.get()
            fmt = format_var.get()
            try:
                preview = build_report(self.db, key, start_var.get(),
                                       end_var.get())
            except ValidationError as exc:
                messagebox.showwarning(
                    "Verifique os dados",
                    f"{exc}\n\nCorrija o campo e clique em Gerar "
                    "relatório de novo. Nada do que você escolheu foi "
                    "perdido.", parent=dialog)
                widget = {"start": start_field,
                          "end": end_field}.get(exc.field)
                if widget is not None:
                    widget.focus_set()
                return
            path = filedialog.asksaveasfilename(
                parent=dialog, title="Salvar relatório",
                defaultextension=f".{fmt}",
                initialfile=suggested_filename(preview, fmt),
                filetypes=[("PDF", "*.pdf")] if fmt == "pdf"
                else [("Planilha CSV", "*.csv")])
            if not path:
                return
            try:
                generate_report(self.db, key, start_var.get(), end_var.get(),
                                fmt, path)
            except (OSError, ValueError) as exc:
                messagebox.showerror(
                    "Gerar relatório",
                    f"Não consegui gerar o relatório:\n{exc}", parent=dialog)
                return
            # Mantém a prévia da aba coerente com o período gerado.
            if preview["uses_period"]:
                self.report_start_var.set(start_var.get())
                self.report_end_var.set(end_var.get())
                self.refresh_reports()
            dialog.destroy()
            self.open_generated_file(path)

        ttk.Button(buttons, text="Cancelar", style="Secondary.TButton",
                   command=dialog.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="Gerar relatório", style="Primary.TButton",
                   command=generate).pack(side="right")
        dialog.bind("<Escape>", lambda _e: dialog.destroy())
        center_window(dialog, self.root)
        # Referências para testes de fumaça dirigirem o diálogo.
        dialog.report_type_var = type_var
        dialog.report_format_var = format_var
        dialog.report_start_var = start_var
        dialog.report_end_var = end_var
        dialog.generate = generate
        self._report_dialog = dialog
        dialog.grab_set()
        return dialog

    # ---------- configurações ----------
    def _build_settings(self):
        outer = self.tabs["config"]
        # Conteúdo rolável: os cartões não podem ficar cortados em
        # janelas mais baixas.
        canvas = tk.Canvas(outer, bg=CONTENT_BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(outer, orient="vertical",
                                  command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        frame = tk.Frame(canvas, bg=CONTENT_BG)
        window_id = canvas.create_window((0, 0), window=frame, anchor="nw")
        frame.bind("<Configure>", lambda _e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(
            window_id, width=e.width))

        def _wheel(event):
            if getattr(event, "num", None) == 4:
                canvas.yview_scroll(-3, "units")
            elif getattr(event, "num", None) == 5:
                canvas.yview_scroll(3, "units")
            elif getattr(event, "delta", 0):
                canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

        canvas.bind("<Enter>", lambda _e: (
            canvas.bind_all("<MouseWheel>", _wheel),
            canvas.bind_all("<Button-4>", _wheel),
            canvas.bind_all("<Button-5>", _wheel)))
        canvas.bind("<Leave>", lambda _e: (
            canvas.unbind_all("<MouseWheel>"),
            canvas.unbind_all("<Button-4>"),
            canvas.unbind_all("<Button-5>")))
        settings = self.db.get_settings()
        form_card = card(frame)
        form_card.pack(fill="x")
        card_header(form_card, "Dados da oficina",
                    "aparecem no menu lateral e nos documentos exportados")
        form = tk.Frame(form_card, bg=CARD_BG)
        form.pack(fill="x", padx=16, pady=(2, 16))
        form.columnconfigure(1, weight=1)
        self.settings_vars = {}
        self.settings_widgets = {}
        for row, (key, field_label) in enumerate([
                ("workshop_name", "Nome da oficina"), ("workshop_phone", "Telefone"),
                ("workshop_address", "Endereço"), ("workshop_document", "CNPJ")]):
            label(form, field_label, fg=TEXT_SECONDARY).grid(
                row=row, column=0, sticky="e", padx=(0, 12), pady=5)
            var = tk.StringVar(value=settings.get(key, ""))
            self.settings_vars[key] = var
            widget = EntryField(form, textvariable=var, width=56)
            widget.grid(row=row, column=1, sticky="ew", pady=5)
            self.settings_widgets[key] = widget
        ttk.Button(form, text="Salvar dados da oficina", style="Primary.TButton",
                   command=self.save_settings).grid(row=4, column=1, sticky="w",
                                                    pady=(10, 0))

        users_card = card(frame)
        users_card.pack(fill="x", pady=(14, 0))
        card_header(users_card, "Usuários e acesso",
                    "quem pode entrar no sistema — somente administrador")
        users_body = tk.Frame(users_card, bg=CARD_BG)
        users_body.pack(fill="x", padx=16, pady=(2, 16))
        if self.demo:
            label(users_body,
                  "A demonstração abre sem login. No sistema real, o "
                  "administrador cria aqui os usuários e senhas da "
                  "equipe: perfil Usuário acessa os módulos do dia a "
                  "dia; perfil Administrador também vê Configurações.",
                  size=9, fg=TEXT_SECONDARY, wraplength=920).pack(anchor="w")
            self.users_tree = None
        else:
            label(users_body,
                  "Cada pessoa entra com o próprio usuário e senha. "
                  "Perfil Usuário: módulos operacionais, sem "
                  "Configurações. Perfil Administrador: tudo, incluindo "
                  "usuários, licença, atualização e backup. Senhas são "
                  "guardadas só como código seguro (hash), nunca em "
                  "texto puro, e vão junto no backup do banco.",
                  size=9, fg=TEXT_SECONDARY, wraplength=920).pack(
                      anchor="w", pady=(0, 10))
            tree_holder = tk.Frame(users_body, bg=CARD_BG, height=190)
            tree_holder.pack(fill="x")
            tree_holder.pack_propagate(False)
            self.users_tree = make_tree(tree_holder, [
                ("Nome", 240, "w", True), ("Usuário", 150, "w"),
                ("Perfil", 140, "w"), ("Status", 100, "center"),
                ("Último acesso", 150, "center")], height=7)
            self.users_tree.bind(
                "<Double-1>", lambda _e: self.edit_user())
            self.users_tree.bind(
                "<<TreeviewSelect>>",
                lambda _e: self._refresh_user_buttons())
            user_buttons = tk.Frame(users_body, bg=CARD_BG)
            user_buttons.pack(fill="x", pady=(12, 0))
            ttk.Button(user_buttons, text="Novo usuário",
                       style="Primary.TButton",
                       command=self.new_user).pack(side="left")
            ttk.Button(user_buttons, text="Editar",
                       style="Secondary.TButton",
                       command=self.edit_user).pack(side="left", padx=(8, 0))
            ttk.Button(user_buttons, text="Redefinir senha",
                       style="Secondary.TButton",
                       command=self.reset_user_password).pack(
                           side="left", padx=(8, 0))
            self.user_toggle_button = ttk.Button(
                user_buttons, text="Desativar", style="Secondary.TButton",
                command=self.toggle_user_active)
            self.user_toggle_button.pack(side="left", padx=(8, 0))
            ttk.Button(user_buttons, text="Excluir",
                       style="Danger.TButton",
                       command=self.delete_user).pack(side="left", padx=(8, 0))
            self.refresh_users()

        license_card = card(frame)
        license_card.pack(fill="x", pady=(14, 0))
        card_header(license_card, "Licença e ativação")
        license_body = tk.Frame(license_card, bg=CARD_BG)
        license_body.pack(fill="x", padx=16, pady=(2, 16))
        self.license_status_label = label(license_body, "", size=11, bold=True)
        self.license_status_label.pack(anchor="w")
        self.license_detail_label = label(
            license_body, "", size=9, fg=TEXT_SECONDARY, wraplength=920)
        self.license_detail_label.pack(anchor="w", pady=(2, 10))
        license_row = tk.Frame(license_body, bg=CARD_BG)
        license_row.pack(fill="x")
        self.license_install_label = label(license_row, "", size=11, bold=True)
        self.license_install_label.pack(side="left")
        self.license_copy_button = ttk.Button(
            license_row, text="Copiar código da instalação",
            style="Secondary.TButton",
            command=lambda: self.license and self._copy_to_clipboard(
                self.license.install_code))
        self.license_copy_button.pack(side="left", padx=(12, 0))
        self.license_activate_button = ttk.Button(
            license_row, text="Ativar agora", style="Primary.TButton",
            command=self.open_activation_dialog)
        self.license_activate_button.pack(side="left", padx=(8, 0))
        self.refresh_settings_license()

        update_card = card(frame)
        update_card.pack(fill="x", pady=(14, 0))
        card_header(update_card, "Atualização do sistema",
                    "aplique a atualização comprada sem desinstalar")
        update_body = tk.Frame(update_card, bg=CARD_BG)
        update_body.pack(fill="x", padx=16, pady=(2, 16))
        self.update_version_label = label(
            update_body, f"Versão atual: {__version__}", size=11, bold=True)
        self.update_version_label.pack(anchor="w")
        label(update_body,
              "Quando comprar uma atualização, o vendedor envia um arquivo "
              ".c4update (pelo WhatsApp ou acesso remoto). Clique em "
              "\"Aplicar atualização...\", selecione o arquivo e pronto: "
              "o sistema atualiza sem desinstalar e sem perder dados, "
              "configurações nem a ativação. Antes de aplicar, ele faz "
              "backup automático e guarda a versão anterior para reversão.",
              size=9, fg=TEXT_SECONDARY, wraplength=920).pack(
                  anchor="w", pady=(4, 12))
        ttk.Button(update_body, text="Aplicar atualização...",
                   style="Primary.TButton",
                   command=self.apply_update_dialog).pack(anchor="w")

        backup_card = card(frame)
        backup_card.pack(fill="x", pady=(14, 0))
        card_header(backup_card, "Banco de dados e backup")
        backup = tk.Frame(backup_card, bg=CARD_BG)
        backup.pack(fill="x", padx=16, pady=(2, 16))
        path_box = tk.Frame(backup, bg="#F1F5F9", highlightthickness=1,
                            highlightbackground=BORDER, highlightcolor=BORDER)
        path_box.pack(fill="x")
        label(path_box, f"Banco SQLite atual:  {self.db.path}", size=9,
              fg=TEXT_SECONDARY, bg="#F1F5F9", wraplength=920).pack(
                  anchor="w", padx=12, pady=8)
        buttons = tk.Frame(backup, bg=CARD_BG)
        buttons.pack(fill="x", pady=(14, 0))
        ttk.Button(buttons, text="Fazer backup...", style="Primary.TButton",
                   command=self.make_backup).pack(side="left")
        ttk.Button(buttons, text="Restaurar backup...", style="Secondary.TButton",
                   command=self.restore_backup).pack(side="left", padx=8)
        reset_row = tk.Frame(backup, bg=CARD_BG)
        reset_row.pack(fill="x", pady=(16, 0))
        ttk.Button(reset_row, text="Começar do zero...",
                   style="Danger.TButton",
                   command=self.open_reset_dialog).pack(side="left")
        label(reset_row,
              "Apaga clientes, veículos, agenda, ordens, orçamentos, peças "
              "e financeiro (e, se você marcar, também serviços e preços). "
              "Mantém os dados da oficina, os usuários/senhas e a licença/ativação"
              + ("; na demonstração, os exemplos voltam."
                 if self.demo else "."),
              size=9, fg=TEXT_SECONDARY, wraplength=760).pack(
                  side="left", padx=(12, 0))

        label(frame, "Dica: o backup contém dados pessoais dos clientes e os "
              "usuários/senhas de acesso. Faça backup regularmente e "
              "guarde uma cópia fora do computador, em pendrive ou "
              "pasta/nuvem protegida por senha — trate o arquivo como "
              "documento da oficina. A restauração substitui todos os "
              "dados atuais pelos do arquivo escolhido.",
              size=9, fg=TEXT_MUTED, bg=CONTENT_BG, wraplength=960).pack(
                  anchor="w", pady=(16, 0))
        label(frame, f"C4 Auto Center v{__version__} — Python + SQLite, "
              "funciona 100% offline.", size=9, fg=TEXT_MUTED,
              bg=CONTENT_BG).pack(anchor="w", pady=(6, 0))

    # ---------- usuários e acesso (CRUD, só administrador) ----------
    def refresh_users(self):
        tree = getattr(self, "users_tree", None)
        if not tree:
            return
        selected = selected_id(tree)
        for item in tree.get_children():
            tree.delete(item)
        users = self.db.list_users()
        for user in users:
            last = user.get("last_login_at") or ""
            last_text = (f"{format_date_br(last[:10])} {last[11:16]}"
                         if len(last) >= 16 else "Nunca entrou")
            add_row(tree, str(user["id"]), (
                user["name"], user["username"], user["role_label"],
                "Ativo" if user["active"] else "Inativo", last_text),
                status="ativo" if user["active"] else "inativo")
        set_empty(tree, "" if users else "Nenhum usuário cadastrado.")
        if selected and tree.exists(str(selected)):
            tree.selection_set(str(selected))
        self._refresh_user_buttons()

    def _refresh_user_buttons(self):
        button = getattr(self, "user_toggle_button", None)
        tree = getattr(self, "users_tree", None)
        if not button or not tree:
            return
        user_id = selected_id(tree)
        user = self.db.get_user(user_id) if user_id else None
        button.configure(
            text="Ativar" if user and not user["active"] else "Desativar")

    def _selected_user(self, action="esta ação"):
        user_id = selected_id(self.users_tree) if self.users_tree else None
        if not user_id:
            messagebox.showwarning(
                "Usuários e acesso",
                f"Selecione um usuário na tabela para {action}.",
                parent=self.root)
            return None
        return self.db.get_user(user_id)

    _ROLE_BY_LABEL = {"Administrador": "admin", "Usuário": "usuario"}

    def new_user(self):
        def submit(data):
            self.db.create_user(
                self.current_user["id"], data["name"], data["username"],
                data["password"], data["password_confirm"],
                role=self._ROLE_BY_LABEL[data["role"]])
        result = self.ask("Novo usuário", [
            ("name", "Nome da pessoa", "text", None),
            ("username", "Usuário (ex.: carlos.silva)", "text", None),
            ("role", "Perfil", "combo", ["Usuário", "Administrador"]),
            ("password", "Senha (mínimo 6)", "password", None),
            ("password_confirm", "Confirmar senha", "password", None),
        ], initial={"role": "Usuário"}, on_submit=submit)
        if result:
            self.refresh_users()
            messagebox.showinfo(
                "Usuários e acesso",
                "Usuário criado. Ele já pode entrar com o usuário e a "
                "senha definidos.", parent=self.root)

    def edit_user(self):
        user = self._selected_user("editar")
        if not user:
            return

        def submit(data):
            updated = self.db.update_user(
                self.current_user["id"], user["id"], data["name"],
                data["username"], self._ROLE_BY_LABEL[data["role"]])
            if updated["id"] == self.current_user["id"]:
                self.current_user = updated
                self.refresh_user_box()
        result = self.ask("Editar usuário", [
            ("name", "Nome da pessoa", "text", None),
            ("username", "Usuário (ex.: carlos.silva)", "text", None),
            ("role", "Perfil", "combo", ["Usuário", "Administrador"]),
        ], initial={"name": user["name"], "username": user["username"],
                    "role": user["role_label"]}, on_submit=submit)
        if result:
            self.refresh_users()

    def reset_user_password(self):
        user = self._selected_user("redefinir a senha")
        if not user:
            return

        def submit(data):
            self.db.reset_user_password(
                self.current_user["id"], user["id"], data["password"],
                data["password_confirm"])
        result = self.ask(f"Redefinir senha de {user['name']}", [
            ("password", "Nova senha (mínimo 6)", "password", None),
            ("password_confirm", "Confirmar nova senha", "password", None),
        ], on_submit=submit)
        if result:
            messagebox.showinfo(
                "Usuários e acesso",
                f"Senha de {user['name']} redefinida. Avise a pessoa "
                "para entrar com a senha nova.", parent=self.root)

    def toggle_user_active(self):
        user = self._selected_user("ativar ou desativar")
        if not user:
            return
        verb = "desativar" if user["active"] else "ativar"
        if not messagebox.askyesno(
                "Usuários e acesso",
                f"Deseja {verb} o usuário {user['name']} "
                f"({user['username']})?"
                + ("\n\nEle não conseguirá mais entrar até ser reativado."
                   if user["active"] else
                   "\n\nEle voltará a conseguir entrar."),
                parent=self.root):
            return

        def toggle():
            self.db.set_user_active(
                self.current_user["id"], user["id"], not user["active"])
            self.refresh_users()
        self.guard(toggle)

    def delete_user(self):
        user = self._selected_user("excluir")
        if not user:
            return
        if not messagebox.askyesno(
                "Excluir usuário",
                f"Excluir de vez o usuário {user['name']} "
                f"({user['username']})?\n\n"
                "Ele perde o acesso imediatamente. Se a pessoa pode "
                "voltar, prefira Desativar.", parent=self.root):
            return

        def delete():
            self.db.delete_user(self.current_user["id"], user["id"])
            self.refresh_users()
        self.guard(delete)

    def refresh_settings_license(self):
        if not hasattr(self, "license_status_label"):
            return
        if self.demo:
            self.license_status_label.configure(
                text="Demonstração — dados fictícios em banco separado")
            self.license_detail_label.configure(
                text="A demonstração sempre abre e não usa o período de "
                     "teste. Para usar de verdade, abra o sistema pelo "
                     "atalho normal: lá vale o teste de 7 dias e a ativação.")
            self.license_install_label.configure(text="")
            self.license_copy_button.pack_forget()
            self.license_activate_button.pack_forget()
            return
        if self.license is None:
            self.license_status_label.configure(text="Licença não verificada")
            return
        status = self.license.status()
        self.license_install_label.configure(
            text=f"Código desta instalação: {status['install_code']}")
        if status["state"] == "ativado":
            activated = status["activated_at"]
            when = (f" em {format_date_br(activated.date().isoformat())}"
                    if activated else "")
            self.license_status_label.configure(
                text=f"✓ Ativado para {status['workshop']}")
            self.license_detail_label.configure(
                text=f"Ativação permanente neste computador{when}. "
                     "O sistema não trava mais. Se trocar de computador, "
                     "instale lá e peça a transferência ao vendedor: a "
                     "licença não pode ser copiada de um computador "
                     "para outro.")
            self.license_activate_button.configure(
                text="Inserir outro código")
            if not self.license_activate_button.winfo_ismapped():
                self.license_activate_button.pack(side="left", padx=(8, 0))
        else:
            days = status["days_remaining"]
            self.license_status_label.configure(
                text=f"Teste: {_days_text(days)}")
            self.license_detail_label.configure(
                text="Envie o código desta instalação ao vendedor para "
                     "receber o código de ativação. Ao ativar, tudo que "
                     "você cadastrou continua salvo; se preferir a base "
                     "limpa, use \"Começar do zero\" abaixo.")
            self.license_activate_button.configure(text="Ativar agora")
            if not self.license_activate_button.winfo_ismapped():
                self.license_activate_button.pack(side="left", padx=(8, 0))

    def open_reset_dialog(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("Começar do zero")
        dialog.configure(bg=CARD_BG)
        dialog.resizable(False, False)
        dialog.transient(self.root)
        body = tk.Frame(dialog, bg=CARD_BG)
        body.pack(fill="both", expand=True, padx=24, pady=20)
        label(body, "Começar do zero", size=15, bold=True).pack(anchor="w")
        if self.demo:
            explanation = (
                "Isto apaga o que foi mexido na demonstração e traz os "
                "dados de exemplo de volta. O sistema real não é tocado.")
        else:
            explanation = (
                "Isto apaga TODOS os clientes, veículos, agendamentos, "
                "ordens de serviço, orçamentos, peças e contas do "
                "financeiro.\n\n"
                "Continuam salvos: os dados da oficina, os usuários e "
                "senhas de acesso e a sua licença/ativação (o prazo do "
                "teste também não muda).\n\n"
                "Se quiser guardar o que existe hoje, faça um backup antes.")
        label(body, explanation, size=10, fg=TEXT_SECONDARY,
              wraplength=520).pack(anchor="w", pady=(6, 14))
        ttk.Button(body, text="Fazer backup antes...",
                   style="Secondary.TButton",
                   command=lambda: self.make_backup(parent=dialog)).pack(
                       anchor="w")
        delete_services_var = tk.BooleanVar(value=False)
        if not self.demo:
            tk.Checkbutton(
                body,
                text="Também excluir serviços e preços cadastrados "
                     "(o catálogo fica vazio)",
                variable=delete_services_var, bg=CARD_BG, fg=TEXT,
                font=F(10), activebackground=CARD_BG,
                selectcolor=CARD_BG, highlightthickness=0,
                anchor="w", cursor="hand2", wraplength=520,
                justify="left").pack(anchor="w", pady=(14, 0))
            label(body,
                  "Sem marcar: o catálogo padrão de serviços é restaurado.",
                  size=9, fg=TEXT_MUTED).pack(anchor="w", padx=(24, 0))
        label(body, "Para confirmar, digite ZERAR abaixo:", size=10,
              bold=True).pack(anchor="w", pady=(16, 4))
        confirm_var = tk.StringVar()
        EntryField(body, textvariable=confirm_var, width=24).pack(anchor="w")
        buttons = tk.Frame(body, bg=CARD_BG)
        buttons.pack(fill="x", pady=(16, 0))
        ttk.Button(buttons, text="Cancelar", style="Secondary.TButton",
                   command=dialog.destroy).pack(side="right")
        confirm_button = ttk.Button(
            buttons, text="Apagar tudo e começar do zero",
            style="Danger.TButton", state="disabled",
            command=lambda: self._do_reset(dialog))
        confirm_button.pack(side="right", padx=(0, 8))
        confirm_var.trace_add(
            "write",
            lambda *_a: confirm_button.configure(
                state="normal" if confirm_var.get().strip().upper() == "ZERAR"
                else "disabled"))
        dialog.geometry("580x500")
        center_window(dialog, self.root)
        dialog.confirm_var = confirm_var
        dialog.confirm_button = confirm_button
        dialog.delete_services_var = delete_services_var
        self._reset_dialog = dialog
        dialog.grab_set()
        return dialog

    def _do_reset(self, dialog):
        delete_services = bool(
            getattr(dialog, "delete_services_var", None)
            and dialog.delete_services_var.get()) and not self.demo

        def reset():
            self.db.reset_data(delete_services=delete_services)
            if self.demo:
                self.db.seed_demo()
            if self.license is not None:
                self.license.sync_db_mirror()
            dialog.destroy()
            self.refresh_all()
            self.refresh_settings_license()
            messagebox.showinfo(
                "Começar do zero",
                "Pronto: o sistema está limpo para começar de novo."
                if not self.demo else
                "Demonstração restaurada com os dados de exemplo.",
                parent=self.root)
        self.guard(reset)

    def save_settings(self):
        values = {key: var.get().strip()
                  for key, var in self.settings_vars.items()}

        def save():
            if not values.get("workshop_name"):
                raise ValidationError(
                    "Nome da oficina: informe o nome da oficina, ex.: "
                    "Oficina do Carlos. Ele aparece no menu e nos "
                    "documentos.", field="workshop_name")
            self.db.save_settings(values)
            self.sidebar_workshop.config(text=values["workshop_name"])
            messagebox.showinfo("Configurações", "Dados da oficina salvos.",
                                parent=self.root)

        self.guard(save, widgets=self.settings_widgets)

    def apply_update_dialog(self):
        """Aplica pacote .c4update assinado, sem desinstalar."""
        if self.demo or not self.is_admin:
            messagebox.showwarning(
                "Atualização",
                "Somente um administrador pode aplicar atualização"
                + ("; na demonstração ela fica desativada."
                   if self.demo else "."),
                parent=self.root)
            return
        path = filedialog.askopenfilename(
            parent=self.root, title="Selecione o arquivo de atualização",
            filetypes=[("Atualização do C4 Auto Center", "*.c4update"),
                       ("Todos os arquivos", "*.*")])
        if not path:
            return
        try:
            manifest = inspect_package(path, __version__)
        except ValidationError as exc:
            messagebox.showwarning(
                "Atualização não aplicada",
                f"{exc}\n\nO sistema continua na versão {__version__}, "
                "sem nenhuma alteração.", parent=self.root)
            return
        notes = (manifest.get("notes") or "").strip()
        question = (
            f"Atualizar o C4 Auto Center da versão {__version__} para a "
            f"versão {manifest['version']}?\n\n"
            + (f"Novidades: {notes}\n\n" if notes else "")
            + "Seus dados, configurações e ativação são mantidos. "
              "Um backup automático é feito antes de aplicar.")
        if not messagebox.askyesno("Aplicar atualização", question,
                                   parent=self.root):
            return
        progress_lines = []

        def progress(text):
            progress_lines.append(text)

        try:
            result = apply_update(path, self.install_dir,
                                  db_path=self.db.path,
                                  current_version=__version__,
                                  progress=progress)
        except ValidationError as exc:
            messagebox.showerror("Atualização não aplicada", str(exc),
                                 parent=self.root)
            return
        if not result.get("complete", True):
            # Atualização aplicada, registro pendente (Fase 4R): não
            # declarar sucesso integral nem reverter o que já vale.
            messagebox.showwarning(
                "Atualização aplicada com pendência de registro",
                f"O C4 Auto Center foi atualizado para a versão "
                f"{result['version']}, mas o histórico de "
                "atualizações não pôde ser gravado.\n\n"
                f"Detalhe: {result.get('history_error')}\n\n"
                "A atualização está valendo; feche o sistema e abra "
                "de novo pelo ícone. Avise o vendedor sobre a "
                "pendência de registro. Seus dados e a ativação "
                "foram mantidos.", parent=self.root)
            return
        messagebox.showinfo(
            "Atualização concluída",
            f"O C4 Auto Center foi atualizado para a versão "
            f"{result['version']}.\n\nFeche o sistema e abra de novo "
            "pelo ícone para usar a versão nova. Seus dados e a ativação "
            "foram mantidos.", parent=self.root)

    def make_backup(self, parent=None):
        parent = parent or self.root
        path = filedialog.asksaveasfilename(
            parent=parent, defaultextension=".db",
            initialfile=f"c4-auto-center-backup-{date.today().isoformat()}.db",
            filetypes=[("Banco SQLite", "*.db")])
        if path:
            self.guard(lambda: (
                self.db.backup_to(path),
                messagebox.showinfo("Backup", f"Backup salvo em:\n{path}",
                                    parent=parent)))

    def restore_backup(self):
        if self.demo or not self.is_admin:
            messagebox.showwarning(
                "Restaurar backup",
                "Somente um administrador pode restaurar backup"
                + ("; na demonstração a restauração fica desativada "
                   "para não expor dados reais." if self.demo else "."),
                parent=self.root)
            return
        path = filedialog.askopenfilename(
            parent=self.root, filetypes=[("Banco SQLite", "*.db"), ("Todos", "*.*")])
        if not path:
            return
        if not messagebox.askyesno(
                "Restaurar backup",
                "Isso substitui TODOS os dados atuais pelos dados do backup. "
                "Continuar?", parent=self.root):
            return

        def restore():
            try:
                self.db.restore_from(os.path.abspath(path))
            except RestoreAuditPendingError:
                # Dados restaurados, integridade NÃO confirmada
                # (Fase 3R3): atualiza a tela e volta ao login, mas o
                # aviso de pendência sobe — nunca "sucesso".
                try:
                    if self.license is not None:
                        self.license.sync_db_mirror()
                    self.refresh_all()
                finally:
                    if not self.demo:
                        self.logout()
                raise
            if self.license is not None:
                # A licença atual manda: restaurar um backup antigo não
                # reinicia o teste nem desfaz a ativação.
                self.license.sync_db_mirror()
            settings = self.db.get_settings()
            for key, var in self.settings_vars.items():
                var.set(settings.get(key, ""))
            self.sidebar_workshop.config(
                text=settings.get("workshop_name") or "Minha oficina")
            self.refresh_all()
            messagebox.showinfo(
                "Restaurar backup",
                "Backup restaurado com sucesso. Os usuários e senhas "
                "passaram a ser os do backup restaurado.",
                parent=self.root)
            if not self.demo:
                # Restaurar não ressuscita sessões (Fase 3R): volta
                # para o login (ou para criar o administrador, se o
                # backup for anterior aos usuários).
                self.logout()
        self.guard(restore)


def run(db, license_manager=None, demo=False):
    App(db, license_manager=license_manager, demo=demo).run()
