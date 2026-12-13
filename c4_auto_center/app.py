"""Interface desktop (Tkinter) do C4 Auto Center — somente biblioteca padrão."""
from __future__ import annotations

import calendar as calendar_module
import os
import tkinter as tk
from datetime import date, timedelta
from tkinter import filedialog, messagebox, ttk

from . import __version__
from .database import OS_COLUMNS, OS_STATUS_LABELS, QUOTE_STATUS_LABELS
from .exporter import export_quote_html, export_service_order_html
from .utils import (
    ValidationError,
    format_brl,
    format_date_br,
    month_bounds,
    parse_int,
    parse_money,
)

WEEKDAYS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
          "agosto", "setembro", "outubro", "novembro", "dezembro"]


def money_entry(cents) -> str:
    return f"{(cents or 0) / 100:.2f}".replace(".", ",")


class FormDialog(tk.Toplevel):
    """Diálogo de formulário genérico. fields: (chave, rótulo, tipo, opções)."""

    def __init__(self, parent, title, fields, initial=None):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.result = None
        self.vars = {}
        initial = initial or {}
        for row, (key, label, kind, options) in enumerate(fields):
            ttk.Label(self, text=label).grid(row=row, column=0, sticky="e", padx=8, pady=4)
            var = tk.StringVar(value=str(initial.get(key, "") or ""))
            self.vars[key] = var
            if kind == "combo":
                widget = ttk.Combobox(self, textvariable=var, values=options or [],
                                      width=42, state="readonly")
            else:
                widget = ttk.Entry(self, textvariable=var, width=44)
            widget.grid(row=row, column=1, sticky="w", padx=8, pady=4)
            if row == 0:
                widget.focus_set()
        buttons = ttk.Frame(self)
        buttons.grid(row=len(fields), column=0, columnspan=2, pady=10)
        ttk.Button(buttons, text="Salvar", command=self._save).pack(side="left", padx=4)
        ttk.Button(buttons, text="Cancelar", command=self.destroy).pack(side="left", padx=4)
        self.bind("<Return>", lambda _e: self._save())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.transient(parent)
        self.grab_set()
        self.wait_window()

    def _save(self):
        self.result = {key: var.get().strip() for key, var in self.vars.items()}
        self.destroy()


def make_tree(parent, columns, widths, height=12):
    tree = ttk.Treeview(parent, columns=columns, show="headings", height=height)
    for column, width in zip(columns, widths):
        tree.heading(column, text=column)
        tree.column(column, width=width, anchor="w")
    scroll = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    return tree


def selected_id(tree):
    selection = tree.selection()
    return int(selection[0]) if selection else None


class App:
    def __init__(self, db):
        self.db = db
        self.root = tk.Tk()
        self.root.title(f"C4 Auto Center v{__version__}")
        self.root.geometry("1240x780")
        self.root.minsize(1024, 640)
        self.agenda_mode = "semana"
        self.agenda_anchor = date.today()
        self.selected_day = date.today()
        self._refreshing_clients = False
        self._drag_os_id = None
        self._build_header()
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=8)
        self.tabs = {}
        for key, label in [
            ("painel", "Painel do dia"), ("agenda", "Agenda"),
            ("os", "Ordens de serviço"), ("orcamentos", "Orçamentos"),
            ("servicos", "Serviços e preços"), ("clientes", "Clientes e veículos"),
            ("pecas", "Peças e estoque"), ("financeiro", "Financeiro"),
            ("relatorios", "Relatórios"), ("config", "Configurações"),
        ]:
            frame = ttk.Frame(self.notebook)
            self.notebook.add(frame, text=label)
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
        self.notebook.bind("<<NotebookTabChanged>>", lambda _e: self.refresh_all())
        self.refresh_all()

    # ---------- utilidades de UI ----------
    def run(self):
        self.root.mainloop()

    def show_tab(self, key):
        self.notebook.select(self.tabs[key])

    def guard(self, func):
        """Executa ação mostrando erros de validação em mensagem clara."""
        try:
            return func()
        except ValidationError as exc:
            messagebox.showwarning("Verifique os dados", str(exc), parent=self.root)
        except Exception as exc:  # pragma: no cover - proteção da UI
            messagebox.showerror("Erro inesperado", str(exc), parent=self.root)
        return None

    def ask(self, title, fields, initial=None):
        return FormDialog(self.root, title, fields, initial).result

    def client_options(self):
        clients = self.db.list_clients()
        return clients, {f"{c['name']} (#{c['id']})": c["id"] for c in clients}

    def vehicle_options(self, client_id=None):
        vehicles = self.db.list_vehicles(client_id)
        labels = {}
        for v in vehicles:
            label = f"{v['plate']} — {v['brand']} {v['model']} ({v['client_name']})"
            labels[label] = v["id"]
        return vehicles, labels

    def refresh_all(self):
        self.refresh_dashboard()
        self.refresh_agenda()
        self.refresh_kanban()
        self.refresh_quotes()
        self.refresh_services()
        self.refresh_clients()
        self.refresh_parts()
        self.refresh_finance()

    def _build_header(self):
        header = ttk.Frame(self.root)
        header.pack(fill="x", padx=8, pady=(8, 0))
        settings = self.db.get_settings()
        self.header_title = ttk.Label(
            header, text=f"C4 Auto Center — {settings.get('workshop_name', '')}",
            font=("TkDefaultFont", 14, "bold"))
        self.header_title.pack(side="left")
        ttk.Label(header, text="Busca global (cliente, placa ou OS):").pack(
            side="left", padx=(24, 4))
        self.search_var = tk.StringVar()
        entry = ttk.Entry(header, textvariable=self.search_var, width=32)
        entry.pack(side="left")
        entry.bind("<Return>", lambda _e: self.global_search())
        ttk.Button(header, text="Buscar", command=self.global_search).pack(side="left", padx=4)
        ttk.Button(header, text="Atualizar", command=self.refresh_all).pack(side="left")

    def global_search(self):
        term = self.search_var.get().strip()
        if not term:
            return
        results = self.db.global_search(term)
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Resultados para '{term}'")
        dialog.geometry("560x360")
        if not results:
            ttk.Label(dialog, text="Nada encontrado.").pack(padx=16, pady=16)
            return
        listbox = tk.Listbox(dialog, width=80, height=16)
        listbox.pack(fill="both", expand=True, padx=10, pady=10)
        for result in results:
            listbox.insert("end", f"[{result['kind']}] {result['label']}")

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
        ttk.Button(dialog, text="Abrir selecionado", command=open_result).pack(pady=6)

    # ---------- painel do dia ----------
    def _build_dashboard(self):
        frame = self.tabs["painel"]
        cards = ttk.Frame(frame)
        cards.pack(fill="x", padx=8, pady=8)
        self.dash_labels = {}
        for key, title in [
            ("appointments", "Agendamentos hoje"),
            ("orders", "Veículos na oficina (OS abertas)"),
            ("quotes", "Orçamentos aguardando"),
            ("revenue", "Faturamento recebido no mês"),
        ]:
            box = ttk.LabelFrame(cards, text=title)
            box.pack(side="left", fill="x", expand=True, padx=4)
            label = ttk.Label(box, text="—", font=("TkDefaultFont", 16, "bold"))
            label.pack(padx=10, pady=8)
            self.dash_labels[key] = label
        ttk.Label(frame, text="Agenda de hoje", font=("TkDefaultFont", 11, "bold")).pack(
            anchor="w", padx=8)
        holder = ttk.Frame(frame)
        holder.pack(fill="both", expand=True, padx=8, pady=4)
        self.dash_agenda = make_tree(
            holder, ["Hora", "Cliente", "Placa", "Serviço", "Responsável", "Status"],
            [70, 220, 110, 240, 140, 140], height=7)
        ttk.Label(frame, text="Ordens de serviço abertas",
                  font=("TkDefaultFont", 11, "bold")).pack(anchor="w", padx=8)
        holder2 = ttk.Frame(frame)
        holder2.pack(fill="both", expand=True, padx=8, pady=4)
        self.dash_orders = make_tree(
            holder2, ["OS", "Cliente", "Placa", "Status", "Mecânico", "Total"],
            [70, 240, 110, 180, 140, 120], height=7)
        self.dash_stock = ttk.Label(frame, text="")
        self.dash_stock.pack(anchor="w", padx=8, pady=4)

    def refresh_dashboard(self):
        data = self.db.dashboard()
        self.dash_labels["appointments"].config(text=str(data["appointments_count"]))
        self.dash_labels["orders"].config(text=str(data["open_orders_count"]))
        self.dash_labels["quotes"].config(text=str(data["pending_quotes_count"]))
        self.dash_labels["revenue"].config(text=format_brl(data["revenue_month_cents"]))
        self.dash_agenda.delete(*self.dash_agenda.get_children())
        for appt in data["appointments_today"]:
            self.dash_agenda.insert("", "end", iid=str(appt["id"]), values=(
                appt["time"], appt["client_name"], appt["plate"] or "—",
                appt["service_name"] or "—", appt["responsible"] or "—",
                appt["status_label"]))
        self.dash_orders.delete(*self.dash_orders.get_children())
        for order in data["open_orders"]:
            self.dash_orders.insert("", "end", iid=str(order["id"]), values=(
                f"#{order['id']}", order["client_name"], order["plate"] or "—",
                order["status_label"], order["mechanic"] or "—",
                format_brl(order["total_cents"])))
        if data["low_stock"]:
            names = ", ".join(f"{p['name']} ({p['stock']})" for p in data["low_stock"])
            self.dash_stock.config(text=f"Estoque baixo: {names}")
        else:
            self.dash_stock.config(text="")

    # ---------- agenda (calendário semana/mês) ----------
    def _build_agenda(self):
        frame = self.tabs["agenda"]
        toolbar = ttk.Frame(frame)
        toolbar.pack(fill="x", padx=8, pady=8)
        self.agenda_mode_var = tk.StringVar(value="semana")
        ttk.Radiobutton(toolbar, text="Semana", value="semana",
                        variable=self.agenda_mode_var,
                        command=self._agenda_mode_changed).pack(side="left")
        ttk.Radiobutton(toolbar, text="Mês", value="mes",
                        variable=self.agenda_mode_var,
                        command=self._agenda_mode_changed).pack(side="left", padx=4)
        ttk.Button(toolbar, text="◀ Anterior", command=lambda: self._agenda_move(-1)).pack(
            side="left", padx=(16, 4))
        ttk.Button(toolbar, text="Hoje", command=self._agenda_today).pack(side="left")
        ttk.Button(toolbar, text="Próximo ▶", command=lambda: self._agenda_move(1)).pack(
            side="left", padx=4)
        self.agenda_title = ttk.Label(toolbar, text="", font=("TkDefaultFont", 12, "bold"))
        self.agenda_title.pack(side="left", padx=16)
        ttk.Button(toolbar, text="Novo agendamento", command=self.new_appointment).pack(
            side="right")
        self.calendar_frame = ttk.Frame(frame)
        self.calendar_frame.pack(fill="x", padx=8)
        self.agenda_day_label = ttk.Label(frame, text="", font=("TkDefaultFont", 11, "bold"))
        self.agenda_day_label.pack(anchor="w", padx=8, pady=(10, 2))
        holder = ttk.Frame(frame)
        holder.pack(fill="both", expand=True, padx=8, pady=4)
        self.agenda_tree = make_tree(
            holder, ["Hora", "Cliente", "Placa", "Serviço", "Duração", "Responsável", "Status"],
            [70, 220, 110, 240, 80, 140, 140], height=8)
        actions = ttk.Frame(frame)
        actions.pack(fill="x", padx=8, pady=6)
        ttk.Button(actions, text="Check-in (gera OS)", command=self.checkin_selected).pack(
            side="left", padx=4)
        ttk.Button(actions, text="Cancelar agendamento",
                   command=self.cancel_selected_appointment).pack(side="left", padx=4)

    def _agenda_mode_changed(self):
        self.agenda_mode = self.agenda_mode_var.get()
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
            self.agenda_title.config(
                text=f"{MONTHS[anchor.month - 1].capitalize()} de {anchor.year}")
            weeks = calendar_module.Calendar(firstweekday=0).monthdatescalendar(
                anchor.year, anchor.month)
        else:
            monday = self.agenda_anchor - timedelta(days=self.agenda_anchor.weekday())
            sunday = monday + timedelta(days=6)
            appointments = self.db.list_appointments(monday.isoformat(), sunday.isoformat())
            self.agenda_title.config(
                text=f"Semana de {format_date_br(monday.isoformat())}"
                     f" a {format_date_br(sunday.isoformat())}")
            weeks = [[monday + timedelta(days=i) for i in range(7)]]
        counts = {}
        for appt in appointments:
            if appt["status"] != "cancelado":
                counts[appt["date"]] = counts.get(appt["date"], 0) + 1
        for col, name in enumerate(WEEKDAYS):
            ttk.Label(self.calendar_frame, text=name,
                      font=("TkDefaultFont", 10, "bold")).grid(row=0, column=col, padx=2)
            self.calendar_frame.columnconfigure(col, weight=1)
        for row, week in enumerate(weeks, start=1):
            for col, day in enumerate(week):
                count = counts.get(day.isoformat(), 0)
                text = f"{day.day}" + (f"\n{count} agend." if count else "")
                if day == today:
                    text += "\n(hoje)"
                style = "Accent.TButton" if day == self.selected_day else "TButton"
                try:
                    button = ttk.Button(self.calendar_frame, text=text, style=style,
                                        command=lambda d=day: self._select_day(d))
                except tk.TclError:
                    button = ttk.Button(self.calendar_frame, text=text,
                                        command=lambda d=day: self._select_day(d))
                button.grid(row=row, column=col, sticky="nsew", padx=2, pady=2, ipady=6)
        self.agenda_day_label.config(
            text=f"Horários de {format_date_br(self.selected_day.isoformat())}")
        self.agenda_tree.delete(*self.agenda_tree.get_children())
        day_iso = self.selected_day.isoformat()
        for appt in self.db.list_appointments(day_iso, day_iso):
            self.agenda_tree.insert("", "end", iid=str(appt["id"]), values=(
                appt["time"], appt["client_name"], appt["plate"] or "—",
                appt["service_name"] or "—", f"{appt['duration_min']} min",
                appt["responsible"] or "—", appt["status_label"]))

    def new_appointment(self):
        clients, client_map = self.client_options()
        if not clients:
            messagebox.showinfo("Agenda", "Cadastre um cliente primeiro.", parent=self.root)
            self.show_tab("clientes")
            return
        _vehicles, vehicle_map = self.vehicle_options()
        services = self.db.list_services()
        service_map = {"(nenhum)": None}
        for service in services:
            service_map[f"{service['name']} — {format_brl(service['price_cents'])}"] = \
                service["id"]
        data = self.ask("Novo agendamento", [
            ("client", "Cliente", "combo", list(client_map)),
            ("vehicle", "Veículo", "combo", ["(nenhum)"] + list(vehicle_map)),
            ("service", "Serviço", "combo", list(service_map)),
            ("date", "Data (dd/mm/aaaa)", "text", None),
            ("time", "Hora (HH:MM)", "text", None),
            ("duration", "Duração (min)", "text", None),
            ("responsible", "Responsável", "text", None),
            ("notes", "Observações", "text", None),
        ], {"client": next(iter(client_map)), "vehicle": "(nenhum)",
            "service": "(nenhum)",
            "date": format_date_br(self.selected_day.isoformat()),
            "time": "09:00", "duration": "60"})
        if not data:
            return

        def create():
            appt_id = self.db.create_appointment(
                client_map[data["client"]], vehicle_map.get(data["vehicle"]),
                service_map.get(data["service"]), data["date"], data["time"],
                parse_int(data["duration"] or "60", "A duração", minimum=1),
                data["responsible"], data["notes"])
            messagebox.showinfo("Agenda", f"Agendamento #{appt_id} criado.",
                                parent=self.root)
            self.refresh_all()
        self.guard(create)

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
        if messagebox.askyesno("Agenda", "Cancelar este agendamento?", parent=self.root):
            self.db.cancel_appointment(appt_id)
            self.refresh_all()

    # ---------- ordens de serviço (kanban) ----------
    def _build_kanban(self):
        frame = self.tabs["os"]
        toolbar = ttk.Frame(frame)
        toolbar.pack(fill="x", padx=8, pady=8)
        ttk.Label(toolbar, text="Arraste o cartão ou use ◀ ▶ para mudar de coluna.",
                  font=("TkDefaultFont", 10, "italic")).pack(side="left")
        ttk.Button(toolbar, text="Nova ordem de serviço", command=self.new_service_order).pack(
            side="right")
        board = ttk.Frame(frame)
        board.pack(fill="both", expand=True, padx=8, pady=4)
        self.kanban_columns = {}
        for col, status in enumerate(OS_COLUMNS):
            column = ttk.LabelFrame(board, text=OS_STATUS_LABELS[status])
            column.grid(row=0, column=col, sticky="nsew", padx=4)
            board.columnconfigure(col, weight=1)
            board.rowconfigure(0, weight=1)
            canvas = tk.Canvas(column, highlightthickness=0)
            scroll = ttk.Scrollbar(column, orient="vertical", command=canvas.yview)
            inner = ttk.Frame(canvas)
            inner.bind("<Configure>",
                       lambda _e, c=canvas: c.configure(scrollregion=c.bbox("all")))
            canvas.create_window((0, 0), window=inner, anchor="nw")
            canvas.configure(yscrollcommand=scroll.set)
            canvas.pack(side="left", fill="both", expand=True)
            scroll.pack(side="right", fill="y")
            self.kanban_columns[status] = (column, inner)

    def refresh_kanban(self):
        orders = self.db.list_service_orders()
        for status, (_column, inner) in self.kanban_columns.items():
            for child in inner.winfo_children():
                child.destroy()
            column_orders = [o for o in orders if o["status"] == status]
            if not column_orders:
                ttk.Label(inner, text="(vazio)", foreground="#777").pack(padx=8, pady=8)
            for order in column_orders:
                self._kanban_card(inner, order)

    def _kanban_card(self, parent, order):
        card = tk.Frame(parent, relief="solid", borderwidth=1, bg="white", padx=8, pady=6)
        card.pack(fill="x", padx=6, pady=5)
        lines = [
            f"OS #{order['id']} — {order['client_name']}",
            f"{order['plate'] or 'sem placa'} · {format_brl(order['total_cents'])}",
            f"Mecânico: {order['mechanic'] or '—'}",
        ]
        for line in lines:
            label = tk.Label(card, text=line, bg="white", anchor="w", justify="left")
            label.pack(fill="x")
            label.bind("<ButtonPress-1>",
                       lambda _e, oid=order["id"]: self._drag_start(oid))
            label.bind("<ButtonRelease-1>", self._drag_end)
        card.bind("<ButtonPress-1>", lambda _e, oid=order["id"]: self._drag_start(oid))
        card.bind("<ButtonRelease-1>", self._drag_end)
        buttons = tk.Frame(card, bg="white")
        buttons.pack(fill="x", pady=(4, 0))
        ttk.Button(buttons, text="◀ Voltar", width=9,
                   command=lambda oid=order["id"]: self._move_os(oid, -1)).pack(side="left")
        ttk.Button(buttons, text="Avançar ▶", width=10,
                   command=lambda oid=order["id"]: self._move_os(oid, 1)).pack(
                       side="left", padx=3)
        ttk.Button(buttons, text="Detalhes", width=9,
                   command=lambda oid=order["id"]: self.os_detail(oid)).pack(side="left")

    def _drag_start(self, os_id):
        self._drag_os_id = os_id

    def _drag_end(self, event):
        os_id, self._drag_os_id = self._drag_os_id, None
        if not os_id:
            return
        for status, (column, _inner) in self.kanban_columns.items():
            x0 = column.winfo_rootx()
            if x0 <= event.x_root < x0 + column.winfo_width():
                order = self.db.get_service_order(os_id)
                if order and order["status"] != status:
                    self.guard(lambda: (self.db.move_service_order(os_id, status),
                                        self.refresh_all()))
                return

    def _move_os(self, os_id, direction):
        def move():
            self.db.advance_service_order(os_id, direction)
            self.refresh_all()
        self.guard(move)

    def new_service_order(self):
        clients, client_map = self.client_options()
        if not clients:
            messagebox.showinfo("OS", "Cadastre um cliente primeiro.", parent=self.root)
            self.show_tab("clientes")
            return
        _vehicles, vehicle_map = self.vehicle_options()
        data = self.ask("Nova ordem de serviço", [
            ("client", "Cliente", "combo", list(client_map)),
            ("vehicle", "Veículo", "combo", ["(nenhum)"] + list(vehicle_map)),
            ("mechanic", "Mecânico", "text", None),
            ("problem", "Problema relatado", "text", None),
            ("km", "KM atual", "text", None),
        ], {"client": next(iter(client_map)), "vehicle": "(nenhum)"})
        if not data:
            return

        def create():
            os_id = self.db.create_service_order(
                client_map[data["client"]], vehicle_map.get(data["vehicle"]),
                mechanic=data["mechanic"], problem=data["problem"],
                km=parse_int(data["km"], "O KM", minimum=0))
            self.refresh_all()
            self.os_detail(os_id)
        self.guard(create)

    def os_detail(self, os_id):
        order = self.db.get_service_order(os_id)
        if not order:
            return
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Ordem de Serviço #{os_id} — {order['status_label']}")
        dialog.geometry("820x620")
        dialog.transient(self.root)
        info = ttk.Label(
            dialog,
            text=f"Cliente: {order['client_name']}  ·  Veículo: {order['brand'] or ''}"
                 f" {order['model'] or ''} {order['plate'] or ''}"
                 f"  ·  Abertura: {format_date_br(order['opened_at'])}")
        info.pack(anchor="w", padx=10, pady=8)
        fields_frame = ttk.Frame(dialog)
        fields_frame.pack(fill="x", padx=10)
        vars_ = {}
        for row, (key, label) in enumerate([
                ("mechanic", "Mecânico"), ("problem", "Problema relatado"),
                ("diagnosis", "Diagnóstico"), ("km", "KM"),
                ("discount", "Desconto (R$)")]):
            ttk.Label(fields_frame, text=label).grid(row=row, column=0, sticky="e",
                                                     padx=4, pady=2)
            initial = money_entry(order["discount_cents"]) if key == "discount" \
                else str(order.get(key) or "")
            var = tk.StringVar(value=initial)
            vars_[key] = var
            ttk.Entry(fields_frame, textvariable=var, width=60).grid(
                row=row, column=1, sticky="w", padx=4, pady=2)
        holder = ttk.Frame(dialog)
        holder.pack(fill="both", expand=True, padx=10, pady=8)
        items_tree = make_tree(holder, ["Tipo", "Descrição", "Qtd.", "Unitário", "Subtotal"],
                               [90, 340, 70, 110, 110], height=8)
        total_label = ttk.Label(dialog, text="", font=("TkDefaultFont", 12, "bold"))
        total_label.pack(anchor="e", padx=12)

        def reload_items():
            items_tree.delete(*items_tree.get_children())
            for item in self.db.os_items(os_id):
                items_tree.insert("", "end", iid=str(item["id"]), values=(
                    "Serviço" if item["kind"] == "servico" else "Peça",
                    item["description"], f"{item['qty']:g}",
                    format_brl(item["unit_cents"]),
                    format_brl(round(item["qty"] * item["unit_cents"]))))
            total_label.config(
                text=f"Subtotal: {format_brl(self.db.os_subtotal(os_id))}"
                     f"   Total: {format_brl(self.db.os_total(os_id))}")
        reload_items()

        def save_fields():
            self.db.update_service_order(
                os_id, mechanic=vars_["mechanic"].get(), problem=vars_["problem"].get(),
                diagnosis=vars_["diagnosis"].get(),
                km=parse_int(vars_["km"].get(), "O KM", minimum=0),
                discount_cents=parse_money(vars_["discount"].get()))
            reload_items()
            self.refresh_all()

        def add_service():
            services = self.db.list_services()
            mapping = {f"{s['name']} — {format_brl(s['price_cents'])}": s
                       for s in services}
            data = FormDialog(dialog, "Adicionar serviço", [
                ("service", "Serviço", "combo", list(mapping)),
                ("qty", "Quantidade", "text", None),
            ], {"service": next(iter(mapping), ""), "qty": "1"}).result
            if not data:
                return
            service = mapping[data["service"]]
            self.guard(lambda: (
                self.db.add_os_item(os_id, "servico", service["id"], service["name"],
                                    float(data["qty"].replace(",", ".") or 1),
                                    service["price_cents"]),
                reload_items(), self.refresh_all()))

        def add_part():
            parts = self.db.list_parts()
            if not parts:
                messagebox.showinfo("OS", "Nenhuma peça cadastrada.", parent=dialog)
                return
            mapping = {f"{p['name']} — {format_brl(p['sale_cents'])}"
                       f" (estoque {p['stock']})": p for p in parts}
            data = FormDialog(dialog, "Adicionar peça", [
                ("part", "Peça", "combo", list(mapping)),
                ("qty", "Quantidade", "text", None),
            ], {"part": next(iter(mapping)), "qty": "1"}).result
            if not data:
                return
            part = mapping[data["part"]]
            self.guard(lambda: (
                self.db.add_os_item(os_id, "peca", part["id"], part["name"],
                                    float(data["qty"].replace(",", ".") or 1),
                                    part["sale_cents"]),
                reload_items(), self.refresh_all()))

        def remove_item():
            item_id = selected_id(items_tree)
            if item_id:
                self.guard(lambda: (self.db.remove_os_item(item_id), reload_items(),
                                    self.refresh_all()))

        def export():
            path = filedialog.asksaveasfilename(
                parent=dialog, defaultextension=".html",
                initialfile=f"os-{os_id}.html", filetypes=[("HTML", "*.html")])
            if path:
                self.guard(lambda: save_fields())
                export_service_order_html(self.db, os_id, path)
                messagebox.showinfo("Exportar", f"Arquivo gerado:\n{path}\n"
                                    "Abra no navegador para imprimir.", parent=dialog)

        def deliver():
            def do_deliver():
                save_fields()
                receivable_id = self.db.deliver_service_order(os_id)
                messagebox.showinfo(
                    "Entrega", f"OS #{os_id} entregue. Conta a receber"
                    f" #{receivable_id} gerada no Financeiro.", parent=dialog)
                dialog.destroy()
                self.refresh_all()
            self.guard(do_deliver)

        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", padx=10, pady=8)
        for text, command in [
                ("Adicionar serviço", add_service), ("Adicionar peça", add_part),
                ("Remover item", remove_item), ("Salvar dados", lambda: self.guard(save_fields)),
                ("Exportar/imprimir (HTML)", export),
                ("Entregar e gerar cobrança", deliver), ("Fechar", dialog.destroy)]:
            ttk.Button(buttons, text=text, command=command).pack(side="left", padx=3)

    # ---------- orçamentos ----------
    def _build_quotes(self):
        frame = self.tabs["orcamentos"]
        toolbar = ttk.Frame(frame)
        toolbar.pack(fill="x", padx=8, pady=8)
        ttk.Button(toolbar, text="Novo orçamento", command=self.new_quote).pack(side="left")
        holder = ttk.Frame(frame)
        holder.pack(fill="both", expand=True, padx=8, pady=4)
        self.quotes_tree = make_tree(
            holder, ["Nº", "Cliente", "Placa", "Criado em", "Validade", "Status", "Total", "OS"],
            [60, 240, 110, 110, 110, 120, 120, 80], height=16)
        self.quotes_tree.bind("<Double-Button-1>", lambda _e: self.quote_detail_selected())
        actions = ttk.Frame(frame)
        actions.pack(fill="x", padx=8, pady=6)
        ttk.Button(actions, text="Detalhes / itens", command=self.quote_detail_selected).pack(
            side="left", padx=4)
        ttk.Button(actions, text="Aprovar (gera OS)", command=self.approve_selected_quote).pack(
            side="left", padx=4)
        ttk.Button(actions, text="Excluir", command=self.delete_selected_quote).pack(
            side="left", padx=4)

    def refresh_quotes(self):
        self.quotes_tree.delete(*self.quotes_tree.get_children())
        for quote in self.db.list_quotes():
            self.quotes_tree.insert("", "end", iid=str(quote["id"]), values=(
                f"#{quote['id']}", quote["client_name"], quote["plate"] or "—",
                format_date_br(quote["created_at"]), format_date_br(quote["valid_until"]),
                quote["status_label"], format_brl(quote["total_cents"]),
                f"#{quote['service_order_id']}" if quote["service_order_id"] else "—"))

    def new_quote(self):
        clients, client_map = self.client_options()
        if not clients:
            messagebox.showinfo("Orçamentos", "Cadastre um cliente primeiro.",
                                parent=self.root)
            self.show_tab("clientes")
            return
        _vehicles, vehicle_map = self.vehicle_options()
        data = self.ask("Novo orçamento", [
            ("client", "Cliente", "combo", list(client_map)),
            ("vehicle", "Veículo", "combo", ["(nenhum)"] + list(vehicle_map)),
            ("valid_until", "Validade (dd/mm/aaaa)", "text", None),
            ("discount", "Desconto (R$)", "text", None),
            ("notes", "Observações", "text", None),
        ], {"client": next(iter(client_map)), "vehicle": "(nenhum)",
            "valid_until": format_date_br((date.today() + timedelta(days=15)).isoformat()),
            "discount": "0,00"})
        if not data:
            return

        def create():
            quote_id = self.db.create_quote(
                client_map[data["client"]], vehicle_map.get(data["vehicle"]),
                data["valid_until"], parse_money(data["discount"]), data["notes"])
            self.refresh_all()
            self.quote_detail(quote_id)
        self.guard(create)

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
        dialog.geometry("760x540")
        dialog.transient(self.root)
        ttk.Label(dialog, text=f"Cliente: {quote['client_name']}  ·  Veículo:"
                  f" {quote['brand'] or ''} {quote['model'] or ''} {quote['plate'] or ''}"
                  f"  ·  Validade: {format_date_br(quote['valid_until'])}").pack(
                      anchor="w", padx=10, pady=8)
        holder = ttk.Frame(dialog)
        holder.pack(fill="both", expand=True, padx=10, pady=4)
        items_tree = make_tree(holder, ["Descrição", "Qtd.", "Unitário", "Subtotal"],
                               [360, 70, 120, 120], height=10)
        total_label = ttk.Label(dialog, text="", font=("TkDefaultFont", 12, "bold"))
        total_label.pack(anchor="e", padx=12)
        status_row = ttk.Frame(dialog)
        status_row.pack(fill="x", padx=10, pady=4)
        ttk.Label(status_row, text="Status:").pack(side="left")
        status_var = tk.StringVar(value=quote["status_label"])
        ttk.Combobox(status_row, textvariable=status_var, state="readonly", width=18,
                     values=list(QUOTE_STATUS_LABELS.values())).pack(side="left", padx=4)
        ttk.Label(status_row, text="Desconto (R$):").pack(side="left", padx=(12, 0))
        discount_var = tk.StringVar(value=money_entry(quote["discount_cents"]))
        ttk.Entry(status_row, textvariable=discount_var, width=12).pack(side="left", padx=4)

        def reload_items():
            items_tree.delete(*items_tree.get_children())
            for item in self.db.quote_items(quote_id):
                items_tree.insert("", "end", iid=str(item["id"]), values=(
                    item["description"], f"{item['qty']:g}",
                    format_brl(item["unit_cents"]),
                    format_brl(round(item["qty"] * item["unit_cents"]))))
            total_label.config(text=f"Total: {format_brl(self.db.quote_total(quote_id))}")
        reload_items()

        def save_quote():
            status = {v: k for k, v in QUOTE_STATUS_LABELS.items()}[status_var.get()]
            self.db.update_quote(quote_id, status=status,
                                 discount_cents=parse_money(discount_var.get()))
            reload_items()
            self.refresh_all()

        def add_item():
            services = self.db.list_services()
            mapping = {f"{s['name']} — {format_brl(s['price_cents'])}": s for s in services}
            data = FormDialog(dialog, "Adicionar item do catálogo", [
                ("service", "Serviço", "combo", list(mapping)),
                ("qty", "Quantidade", "text", None),
            ], {"service": next(iter(mapping), ""), "qty": "1"}).result
            if not data:
                return
            service = mapping[data["service"]]
            self.guard(lambda: (
                self.db.add_quote_item(quote_id, service["name"],
                                       float(data["qty"].replace(",", ".") or 1),
                                       service["price_cents"], service["id"]),
                reload_items(), self.refresh_all()))

        def remove_item():
            item_id = selected_id(items_tree)
            if item_id:
                self.db.remove_quote_item(item_id)
                reload_items()
                self.refresh_all()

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
            self.guard(do_approve)

        def export():
            path = filedialog.asksaveasfilename(
                parent=dialog, defaultextension=".html",
                initialfile=f"orcamento-{quote_id}.html", filetypes=[("HTML", "*.html")])
            if path:
                self.guard(save_quote)
                export_quote_html(self.db, quote_id, path)
                messagebox.showinfo("Exportar", f"Arquivo gerado:\n{path}", parent=dialog)

        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", padx=10, pady=8)
        for text, command in [
                ("Adicionar item", add_item), ("Remover item", remove_item),
                ("Salvar", lambda: self.guard(save_quote)),
                ("Aprovar (gera OS)", approve), ("Exportar/imprimir (HTML)", export),
                ("Fechar", dialog.destroy)]:
            ttk.Button(buttons, text=text, command=command).pack(side="left", padx=3)

    def approve_selected_quote(self):
        quote_id = selected_id(self.quotes_tree)
        if not quote_id:
            messagebox.showinfo("Orçamentos", "Selecione um orçamento.", parent=self.root)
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
    def _build_services(self):
        frame = self.tabs["servicos"]
        toolbar = ttk.Frame(frame)
        toolbar.pack(fill="x", padx=8, pady=8)
        ttk.Label(toolbar, text="Buscar:").pack(side="left")
        self.service_search = tk.StringVar()
        entry = ttk.Entry(toolbar, textvariable=self.service_search, width=28)
        entry.pack(side="left", padx=4)
        entry.bind("<Return>", lambda _e: self.refresh_services())
        ttk.Button(toolbar, text="Buscar", command=self.refresh_services).pack(side="left")
        ttk.Button(toolbar, text="Novo serviço", command=self.new_service).pack(
            side="right")
        holder = ttk.Frame(frame)
        holder.pack(fill="both", expand=True, padx=8, pady=4)
        self.services_tree = make_tree(
            holder, ["Serviço", "Categoria", "Preço", "Tempo estimado", "Descrição"],
            [300, 160, 120, 130, 380], height=18)
        self.services_tree.bind("<Double-Button-1>", lambda _e: self.edit_service())
        actions = ttk.Frame(frame)
        actions.pack(fill="x", padx=8, pady=6)
        ttk.Button(actions, text="Editar", command=self.edit_service).pack(side="left", padx=4)
        ttk.Button(actions, text="Excluir", command=self.delete_service).pack(side="left", padx=4)

    def refresh_services(self):
        self.services_tree.delete(*self.services_tree.get_children())
        for service in self.db.list_services(self.service_search.get()):
            self.services_tree.insert("", "end", iid=str(service["id"]), values=(
                service["name"], service["category"], format_brl(service["price_cents"]),
                f"{service['duration_min']} min", service["description"]))

    def _service_form(self, title, initial=None):
        initial = initial or {}
        data = self.ask(title, [
            ("name", "Nome do serviço", "text", None),
            ("category", "Categoria", "text", None),
            ("price", "Preço (R$)", "text", None),
            ("duration", "Tempo estimado (min)", "text", None),
            ("description", "Descrição", "text", None),
        ], {"name": initial.get("name", ""), "category": initial.get("category", "Geral"),
            "price": money_entry(initial.get("price_cents", 0)),
            "duration": str(initial.get("duration_min", 60)),
            "description": initial.get("description", "")})
        if not data:
            return None
        return (data["name"], data["category"], parse_money(data["price"]),
                parse_int(data["duration"] or "60", "O tempo estimado", minimum=1),
                data["description"])

    def new_service(self):
        def create():
            values = self._service_form("Novo serviço")
            if values:
                self.db.create_service(*values)
                self.refresh_all()
        self.guard(create)

    def edit_service(self):
        service_id = selected_id(self.services_tree)
        if not service_id:
            return
        service = self.db.get_service(service_id)

        def edit():
            values = self._service_form("Editar serviço", service)
            if values:
                self.db.update_service(service_id, *values)
                self.refresh_all()
        self.guard(edit)

    def delete_service(self):
        service_id = selected_id(self.services_tree)
        if service_id and messagebox.askyesno("Serviços", "Excluir este serviço do catálogo?",
                                              parent=self.root):
            self.db.delete_service(service_id)
            self.refresh_all()

    # ---------- clientes e veículos (tabelas + histórico em tabela) ----------
    def _build_clients(self):
        frame = self.tabs["clientes"]
        toolbar = ttk.Frame(frame)
        toolbar.pack(fill="x", padx=8, pady=8)
        ttk.Label(toolbar, text="Buscar por nome ou placa:").pack(side="left")
        self.client_search = tk.StringVar()
        entry = ttk.Entry(toolbar, textvariable=self.client_search, width=30)
        entry.pack(side="left", padx=4)
        entry.bind("<Return>", lambda _e: self.refresh_clients())
        ttk.Button(toolbar, text="Buscar", command=self.refresh_clients).pack(side="left")
        ttk.Button(toolbar, text="Novo cliente", command=self.new_client).pack(side="right")
        holder = ttk.Frame(frame)
        holder.pack(fill="both", expand=True, padx=8, pady=4)
        self.clients_tree = make_tree(
            holder, ["Cliente", "Telefone", "Veículos", "Visitas", "Última visita",
                     "Total gasto"],
            [280, 160, 90, 80, 130, 140], height=9)
        self.clients_tree.bind("<<TreeviewSelect>>", lambda _e: self._client_selected())
        actions = ttk.Frame(frame)
        actions.pack(fill="x", padx=8, pady=4)
        for text, command in [("Editar cliente", self.edit_client),
                              ("Excluir cliente", self.delete_client),
                              ("Novo veículo", self.new_vehicle),
                              ("Editar veículo", self.edit_vehicle),
                              ("Excluir veículo", self.delete_vehicle)]:
            ttk.Button(actions, text=text, command=command).pack(side="left", padx=3)
        ttk.Label(frame, text="Veículos do cliente selecionado",
                  font=("TkDefaultFont", 11, "bold")).pack(anchor="w", padx=8)
        holder2 = ttk.Frame(frame)
        holder2.pack(fill="x", padx=8, pady=2)
        self.vehicles_tree = make_tree(
            holder2, ["Placa", "Marca", "Modelo", "Ano", "Cor", "KM"],
            [130, 180, 220, 80, 130, 110], height=4)
        self.history_label = ttk.Label(frame, text="Histórico de atendimentos",
                                       font=("TkDefaultFont", 11, "bold"))
        self.history_label.pack(anchor="w", padx=8, pady=(6, 0))
        holder3 = ttk.Frame(frame)
        holder3.pack(fill="both", expand=True, padx=8, pady=2)
        self.history_tree = make_tree(
            holder3, ["Data", "OS", "Placa", "Serviços", "KM", "Mecânico", "Status", "Valor"],
            [100, 60, 110, 380, 90, 130, 150, 110], height=7)

    def refresh_clients(self):
        if self._refreshing_clients:
            return
        self._refreshing_clients = True
        try:
            current = selected_id(self.clients_tree)
            self.clients_tree.delete(*self.clients_tree.get_children())
            for client in self.db.list_clients(self.client_search.get()):
                self.clients_tree.insert("", "end", iid=str(client["id"]), values=(
                    client["name"], client["phone"] or "—", client["vehicles_count"],
                    client["visits"], format_date_br(client["last_visit"]) or "—",
                    format_brl(client["total_spent_cents"])))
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
            self.history_label.config(text="Histórico de atendimentos")
            return
        for vehicle in self.db.list_vehicles(client_id):
            self.vehicles_tree.insert("", "end", iid=str(vehicle["id"]), values=(
                vehicle["plate"], vehicle["brand"], vehicle["model"],
                vehicle["year"] or "—", vehicle["color"], vehicle["km"]))
        history = self.db.client_history(client_id)
        total = sum(h["total_cents"] for h in history)
        client = self.db.get_client(client_id)
        self.history_label.config(
            text=f"Histórico de {client['name']} — {len(history)} atendimento(s),"
                 f" total {format_brl(total)}")
        for row in history:
            self.history_tree.insert("", "end", iid=str(row["id"]), values=(
                format_date_br(row["opened_at"]), f"#{row['id']}", row["plate"] or "—",
                row["services"], row["km"], row["mechanic"] or "—",
                row["status_label"], format_brl(row["total_cents"])))

    def _client_form(self, title, initial=None):
        initial = initial or {}
        return self.ask(title, [
            ("name", "Nome", "text", None), ("phone", "Telefone/WhatsApp", "text", None),
            ("email", "E-mail", "text", None), ("document", "CPF/CNPJ", "text", None),
            ("address", "Endereço", "text", None), ("notes", "Observações", "text", None),
        ], {k: initial.get(k, "") for k in
            ("name", "phone", "email", "document", "address", "notes")})

    def new_client(self):
        data = self._client_form("Novo cliente")
        if data:
            self.guard(lambda: (self.db.create_client(**data), self.refresh_all()))

    def edit_client(self):
        client_id = selected_id(self.clients_tree)
        if not client_id:
            return
        data = self._client_form("Editar cliente", self.db.get_client(client_id))
        if data:
            self.guard(lambda: (self.db.update_client(client_id, **data),
                                self.refresh_all()))

    def delete_client(self):
        client_id = selected_id(self.clients_tree)
        if client_id and messagebox.askyesno("Clientes", "Excluir este cliente?",
                                             parent=self.root):
            self.guard(lambda: (self.db.delete_client(client_id), self.refresh_all()))

    def _vehicle_form(self, title, initial=None):
        initial = initial or {}
        data = self.ask(title, [
            ("plate", "Placa", "text", None), ("brand", "Marca", "text", None),
            ("model", "Modelo", "text", None), ("year", "Ano", "text", None),
            ("color", "Cor", "text", None), ("km", "KM atual", "text", None),
        ], {"plate": initial.get("plate", ""), "brand": initial.get("brand", ""),
            "model": initial.get("model", ""), "year": str(initial.get("year") or ""),
            "color": initial.get("color", ""), "km": str(initial.get("km") or 0)})
        if not data:
            return None
        data["year"] = parse_int(data["year"], "O ano", minimum=0) or None
        data["km"] = parse_int(data["km"], "O KM", minimum=0)
        return data

    def new_vehicle(self):
        client_id = selected_id(self.clients_tree)
        if not client_id:
            messagebox.showinfo("Veículos", "Selecione um cliente primeiro.",
                                parent=self.root)
            return

        def create():
            data = self._vehicle_form("Novo veículo")
            if data:
                self.db.create_vehicle(client_id, **data)
                self.refresh_all()
        self.guard(create)

    def edit_vehicle(self):
        vehicle_id = selected_id(self.vehicles_tree)
        if not vehicle_id:
            return
        vehicle = next((v for v in self.db.list_vehicles() if v["id"] == vehicle_id), None)

        def edit():
            data = self._vehicle_form("Editar veículo", vehicle)
            if data:
                self.db.update_vehicle(vehicle_id, **data)
                self.refresh_all()
        self.guard(edit)

    def delete_vehicle(self):
        vehicle_id = selected_id(self.vehicles_tree)
        if vehicle_id and messagebox.askyesno("Veículos", "Excluir este veículo?",
                                              parent=self.root):
            self.guard(lambda: (self.db.delete_vehicle(vehicle_id), self.refresh_all()))

    # ---------- peças e estoque ----------
    def _build_parts(self):
        frame = self.tabs["pecas"]
        toolbar = ttk.Frame(frame)
        toolbar.pack(fill="x", padx=8, pady=8)
        ttk.Label(toolbar, text="Buscar:").pack(side="left")
        self.part_search = tk.StringVar()
        entry = ttk.Entry(toolbar, textvariable=self.part_search, width=28)
        entry.pack(side="left", padx=4)
        entry.bind("<Return>", lambda _e: self.refresh_parts())
        ttk.Button(toolbar, text="Buscar", command=self.refresh_parts).pack(side="left")
        ttk.Button(toolbar, text="Nova peça", command=self.new_part).pack(side="right")
        holder = ttk.Frame(frame)
        holder.pack(fill="both", expand=True, padx=8, pady=4)
        self.parts_tree = make_tree(
            holder, ["Peça", "Código", "Custo", "Preço de venda", "Estoque", "Estoque mínimo"],
            [340, 140, 130, 150, 110, 140], height=18)
        self.parts_tree.bind("<Double-Button-1>", lambda _e: self.edit_part())
        actions = ttk.Frame(frame)
        actions.pack(fill="x", padx=8, pady=6)
        ttk.Button(actions, text="Editar", command=self.edit_part).pack(side="left", padx=4)
        ttk.Button(actions, text="Excluir", command=self.delete_part).pack(side="left", padx=4)

    def refresh_parts(self):
        self.parts_tree.delete(*self.parts_tree.get_children())
        for part in self.db.list_parts(self.part_search.get()):
            self.parts_tree.insert("", "end", iid=str(part["id"]), values=(
                part["name"], part["code"] or "—", format_brl(part["cost_cents"]),
                format_brl(part["sale_cents"]), part["stock"], part["min_stock"]))

    def _part_form(self, title, initial=None):
        initial = initial or {}
        data = self.ask(title, [
            ("name", "Nome da peça", "text", None), ("code", "Código", "text", None),
            ("cost", "Custo (R$)", "text", None), ("sale", "Preço de venda (R$)", "text", None),
            ("stock", "Estoque atual", "text", None),
            ("min_stock", "Estoque mínimo", "text", None),
        ], {"name": initial.get("name", ""), "code": initial.get("code", ""),
            "cost": money_entry(initial.get("cost_cents", 0)),
            "sale": money_entry(initial.get("sale_cents", 0)),
            "stock": str(initial.get("stock", 0)),
            "min_stock": str(initial.get("min_stock", 0))})
        if not data:
            return None
        return (data["name"], data["code"], parse_money(data["cost"]),
                parse_money(data["sale"]),
                parse_int(data["stock"], "O estoque", minimum=0),
                parse_int(data["min_stock"], "O estoque mínimo", minimum=0))

    def new_part(self):
        def create():
            values = self._part_form("Nova peça")
            if values:
                self.db.create_part(*values)
                self.refresh_all()
        self.guard(create)

    def edit_part(self):
        part_id = selected_id(self.parts_tree)
        if not part_id:
            return

        def edit():
            values = self._part_form("Editar peça", self.db.get_part(part_id))
            if values:
                self.db.update_part(part_id, *values)
                self.refresh_all()
        self.guard(edit)

    def delete_part(self):
        part_id = selected_id(self.parts_tree)
        if part_id and messagebox.askyesno("Peças", "Excluir esta peça?", parent=self.root):
            self.db.delete_part(part_id)
            self.refresh_all()

    # ---------- financeiro ----------
    def _build_finance(self):
        frame = self.tabs["financeiro"]
        self.finance_summary = ttk.Label(frame, text="", font=("TkDefaultFont", 11))
        self.finance_summary.pack(anchor="w", padx=8, pady=8)
        toolbar = ttk.Frame(frame)
        toolbar.pack(fill="x", padx=8)
        ttk.Label(toolbar, text="Mostrar:").pack(side="left")
        self.finance_filter = tk.StringVar(value="Todas")
        combo = ttk.Combobox(toolbar, textvariable=self.finance_filter, state="readonly",
                             values=["Todas", "Em aberto", "Pagas"], width=14)
        combo.pack(side="left", padx=4)
        combo.bind("<<ComboboxSelected>>", lambda _e: self.refresh_finance())
        holder = ttk.Frame(frame)
        holder.pack(fill="both", expand=True, padx=8, pady=4)
        self.receivables_tree = make_tree(
            holder, ["Nº", "Descrição", "Valor", "Vencimento", "Status", "Pago em", "Forma"],
            [60, 380, 130, 120, 110, 120, 140], height=16)
        actions = ttk.Frame(frame)
        actions.pack(fill="x", padx=8, pady=6)
        ttk.Button(actions, text="Registrar pagamento",
                   command=self.register_payment).pack(side="left", padx=4)

    def refresh_finance(self):
        summary = self.db.financial_summary()
        by_method = " · ".join(
            f"{m['payment_method'] or 'Outros'}: {format_brl(m['total'])}"
            for m in summary["by_method"]) or "sem recebimentos no mês"
        self.finance_summary.config(
            text=f"Recebido no mês: {format_brl(summary['received_cents'])}"
                 f" ({summary['received_count']} pagamento(s))   |   "
                 f"Em aberto: {format_brl(summary['open_cents'])}"
                 f" ({summary['open_count']})   |   "
                 f"Vencido: {format_brl(summary['overdue_cents'])}"
                 f" ({summary['overdue_count']})\nPor forma de pagamento: {by_method}")
        status_map = {"Todas": None, "Em aberto": "aberto", "Pagas": "pago"}
        self.receivables_tree.delete(*self.receivables_tree.get_children())
        for rec in self.db.list_receivables(status_map[self.finance_filter.get()]):
            self.receivables_tree.insert("", "end", iid=str(rec["id"]), values=(
                f"#{rec['id']}", rec["description"], format_brl(rec["amount_cents"]),
                format_date_br(rec["due_date"]),
                "Pago" if rec["status"] == "pago" else "Em aberto",
                format_date_br(rec["paid_at"]) or "—", rec["payment_method"] or "—"))

    def register_payment(self):
        receivable_id = selected_id(self.receivables_tree)
        if not receivable_id:
            messagebox.showinfo("Financeiro", "Selecione uma conta a receber.",
                                parent=self.root)
            return
        data = self.ask("Registrar pagamento", [
            ("method", "Forma de pagamento", "combo",
             ["Pix", "Cartão de crédito", "Cartão de débito", "Dinheiro", "Boleto"]),
            ("date", "Data do pagamento (dd/mm/aaaa)", "text", None),
        ], {"method": "Pix", "date": format_date_br(date.today().isoformat())})
        if not data:
            return
        self.guard(lambda: (
            self.db.register_payment(receivable_id, data["method"], data["date"]),
            self.refresh_all()))

    # ---------- relatórios ----------
    def _build_reports(self):
        frame = self.tabs["relatorios"]
        toolbar = ttk.Frame(frame)
        toolbar.pack(fill="x", padx=8, pady=8)
        first, last = month_bounds(date.today().isoformat())
        ttk.Label(toolbar, text="De:").pack(side="left")
        self.report_start = tk.StringVar(value=format_date_br(first))
        ttk.Entry(toolbar, textvariable=self.report_start, width=12).pack(side="left", padx=4)
        ttk.Label(toolbar, text="Até:").pack(side="left")
        self.report_end = tk.StringVar(value=format_date_br(last))
        ttk.Entry(toolbar, textvariable=self.report_end, width=12).pack(side="left", padx=4)
        ttk.Button(toolbar, text="Gerar relatório", command=self.refresh_reports).pack(
            side="left", padx=6)
        self.report_summary = ttk.Label(frame, text="", font=("TkDefaultFont", 11, "bold"))
        self.report_summary.pack(anchor="w", padx=8, pady=4)
        ttk.Label(frame, text="Serviços mais vendidos",
                  font=("TkDefaultFont", 11, "bold")).pack(anchor="w", padx=8)
        holder = ttk.Frame(frame)
        holder.pack(fill="both", expand=True, padx=8, pady=2)
        self.report_services = make_tree(holder, ["Serviço", "Quantidade", "Total"],
                                         [420, 140, 160], height=8)
        ttk.Label(frame, text="Clientes que mais retornam",
                  font=("TkDefaultFont", 11, "bold")).pack(anchor="w", padx=8)
        holder2 = ttk.Frame(frame)
        holder2.pack(fill="both", expand=True, padx=8, pady=2)
        self.report_clients = make_tree(holder2, ["Cliente", "Visitas (OS)", "Total"],
                                        [420, 140, 160], height=8)
        self.refresh_reports()

    def refresh_reports(self):
        def generate():
            report = self.db.reports(self.report_start.get(), self.report_end.get())
            self.report_summary.config(
                text=f"Faturamento recebido no período:"
                     f" {format_brl(report['revenue_cents'])}"
                     f" ({report['payments']} pagamento(s))")
            self.report_services.delete(*self.report_services.get_children())
            for row in report["top_services"]:
                self.report_services.insert("", "end", values=(
                    row["description"], f"{row['qty']:g}",
                    format_brl(row["total_cents"])))
            self.report_clients.delete(*self.report_clients.get_children())
            for row in report["top_clients"]:
                self.report_clients.insert("", "end", values=(
                    row["name"], row["visits"], format_brl(row["total_cents"])))
        self.guard(generate)

    # ---------- configurações ----------
    def _build_settings(self):
        frame = self.tabs["config"]
        settings = self.db.get_settings()
        form = ttk.LabelFrame(frame, text="Dados da oficina")
        form.pack(fill="x", padx=8, pady=8)
        self.settings_vars = {}
        for row, (key, label) in enumerate([
                ("workshop_name", "Nome da oficina"), ("workshop_phone", "Telefone"),
                ("workshop_address", "Endereço"), ("workshop_document", "CNPJ")]):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="e", padx=8, pady=4)
            var = tk.StringVar(value=settings.get(key, ""))
            self.settings_vars[key] = var
            ttk.Entry(form, textvariable=var, width=60).grid(
                row=row, column=1, sticky="w", padx=8, pady=4)
        ttk.Button(form, text="Salvar dados da oficina",
                   command=self.save_settings).grid(row=4, column=1, sticky="w",
                                                    padx=8, pady=8)
        backup = ttk.LabelFrame(frame, text="Banco de dados e backup")
        backup.pack(fill="x", padx=8, pady=8)
        ttk.Label(backup, text=f"Banco SQLite atual: {self.db.path}").pack(
            anchor="w", padx=8, pady=4)
        buttons = ttk.Frame(backup)
        buttons.pack(fill="x", padx=8, pady=6)
        ttk.Button(buttons, text="Fazer backup...", command=self.make_backup).pack(
            side="left", padx=4)
        ttk.Button(buttons, text="Restaurar backup...", command=self.restore_backup).pack(
            side="left", padx=4)
        ttk.Label(frame, text="Dica: faça backup regularmente e guarde uma cópia fora"
                  " do computador (pendrive ou nuvem). A restauração substitui todos"
                  " os dados atuais pelos do arquivo escolhido.",
                  wraplength=900).pack(anchor="w", padx=8, pady=6)
        ttk.Label(frame, text=f"C4 Auto Center v{__version__} — Python + SQLite,"
                  " funciona 100% offline.").pack(anchor="w", padx=8)

    def save_settings(self):
        values = {key: var.get().strip() for key, var in self.settings_vars.items()}
        self.db.save_settings(values)
        self.header_title.config(
            text=f"C4 Auto Center — {values.get('workshop_name', '')}")
        messagebox.showinfo("Configurações", "Dados da oficina salvos.", parent=self.root)

    def make_backup(self):
        path = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=".db",
            initialfile=f"c4-auto-center-backup-{date.today().isoformat()}.db",
            filetypes=[("Banco SQLite", "*.db")])
        if path:
            self.guard(lambda: (
                self.db.backup_to(path),
                messagebox.showinfo("Backup", f"Backup salvo em:\n{path}",
                                    parent=self.root)))

    def restore_backup(self):
        path = filedialog.askopenfilename(
            parent=self.root, filetypes=[("Banco SQLite", "*.db"), ("Todos", "*.*")])
        if not path:
            return
        if not messagebox.askyesno(
                "Restaurar backup",
                "Isso substitui TODOS os dados atuais pelos dados do backup."
                " Continuar?", parent=self.root):
            return

        def restore():
            self.db.restore_from(os.path.abspath(path))
            settings = self.db.get_settings()
            for key, var in self.settings_vars.items():
                var.set(settings.get(key, ""))
            self.refresh_all()
            messagebox.showinfo("Restaurar backup", "Backup restaurado com sucesso.",
                                parent=self.root)
        self.guard(restore)


def run(db):
    App(db).run()
