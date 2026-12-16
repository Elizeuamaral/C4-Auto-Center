"""Camada de dados do C4 Auto Center (SQLite, somente biblioteca padrão).

Toda a regra de negócio fica aqui, separada da interface (app.py), para poder
ser testada sem GUI. Valores monetários são guardados em centavos (inteiros).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import shutil
import sqlite3
from datetime import date, datetime, timedelta

from .utils import (
    ValidationError,
    month_bounds,
    normalize_plate,
    parse_date,
    parse_time,
    time_to_minutes,
    today_iso,
)

OS_COLUMNS = ["aguardando", "em_execucao", "aguardando_pecas", "pronto"]
OS_STATUS_LABELS = {
    "aguardando": "Aguardando",
    "em_execucao": "Em execução",
    "aguardando_pecas": "Aguardando peças",
    "pronto": "Pronto p/ retirada",
    "entregue": "Entregue",
    "cancelada": "Cancelada",
}
QUOTE_STATUS_LABELS = {
    "rascunho": "Rascunho",
    "enviado": "Enviado",
    "aprovado": "Aprovado",
    "recusado": "Recusado",
    "vencido": "Vencido",
}
APPOINTMENT_STATUS_LABELS = {
    "agendado": "Agendado",
    "checkin": "Check-in feito",
    "cancelado": "Cancelado",
    "concluido": "Concluído",
}

DEFAULT_SERVICES = [
    # nome, categoria, preço (centavos), tempo estimado (min), descrição
    ("Troca de óleo e filtro", "Manutenção", 18990, 45, "Óleo do motor e filtro de óleo"),
    ("Revisão completa", "Manutenção", 44900, 180, "Inspeção geral com checklist"),
    ("Alinhamento e balanceamento", "Suspensão", 15990, 60, "Alinhamento 3D e balanceamento das 4 rodas"),
    ("Troca de pastilhas de freio", "Freios", 22990, 60, "Jogo de pastilhas dianteiras (mão de obra)"),
    ("Troca de correia dentada", "Motor", 58900, 240, "Correia, tensionador e bomba d'água"),
    ("Diagnóstico eletrônico (scanner)", "Eletrônica", 12990, 40, "Leitura e análise de falhas"),
    ("Troca de amortecedores (par)", "Suspensão", 38900, 150, "Mão de obra do par dianteiro"),
    ("Ar-condicionado: recarga de gás", "Climatização", 24990, 60, "Recarga e teste de vazamento"),
    ("Troca de bateria", "Eletrônica", 4990, 20, "Mão de obra e teste do sistema de carga"),
    ("Higienização interna", "Estética", 17990, 120, "Limpeza completa do interior"),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, phone TEXT DEFAULT '', email TEXT DEFAULT '',
    document TEXT DEFAULT '', address TEXT DEFAULT '', notes TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (date('now'))
);
CREATE TABLE IF NOT EXISTS vehicles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
    plate TEXT NOT NULL UNIQUE, brand TEXT DEFAULT '', model TEXT DEFAULT '',
    year INTEGER, color TEXT DEFAULT '', km INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS services (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, category TEXT DEFAULT 'Geral',
    price_cents INTEGER NOT NULL DEFAULT 0, duration_min INTEGER DEFAULT 60,
    description TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS parts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, code TEXT DEFAULT '',
    cost_cents INTEGER NOT NULL DEFAULT 0, sale_cents INTEGER NOT NULL DEFAULT 0,
    stock INTEGER NOT NULL DEFAULT 0, min_stock INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER NOT NULL REFERENCES clients(id),
    vehicle_id INTEGER REFERENCES vehicles(id),
    service_id INTEGER REFERENCES services(id),
    date TEXT NOT NULL, time TEXT NOT NULL, duration_min INTEGER DEFAULT 60,
    responsible TEXT DEFAULT '', status TEXT NOT NULL DEFAULT 'agendado',
    notes TEXT DEFAULT '', service_order_id INTEGER
);
CREATE TABLE IF NOT EXISTS quotes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER NOT NULL REFERENCES clients(id),
    vehicle_id INTEGER REFERENCES vehicles(id),
    status TEXT NOT NULL DEFAULT 'rascunho',
    valid_until TEXT, discount_cents INTEGER NOT NULL DEFAULT 0,
    notes TEXT DEFAULT '', created_at TEXT NOT NULL DEFAULT (date('now')),
    service_order_id INTEGER
);
CREATE TABLE IF NOT EXISTS quote_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quote_id INTEGER NOT NULL REFERENCES quotes(id) ON DELETE CASCADE,
    service_id INTEGER REFERENCES services(id),
    description TEXT NOT NULL, qty REAL NOT NULL DEFAULT 1,
    unit_cents INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS service_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER NOT NULL REFERENCES clients(id),
    vehicle_id INTEGER REFERENCES vehicles(id),
    status TEXT NOT NULL DEFAULT 'aguardando',
    opened_at TEXT NOT NULL DEFAULT (date('now')), delivered_at TEXT,
    km INTEGER DEFAULT 0, mechanic TEXT DEFAULT '',
    problem TEXT DEFAULT '', diagnosis TEXT DEFAULT '',
    discount_cents INTEGER NOT NULL DEFAULT 0,
    appointment_id INTEGER, quote_id INTEGER
);
CREATE TABLE IF NOT EXISTS os_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    os_id INTEGER NOT NULL REFERENCES service_orders(id) ON DELETE CASCADE,
    kind TEXT NOT NULL DEFAULT 'servico', ref_id INTEGER,
    description TEXT NOT NULL, qty REAL NOT NULL DEFAULT 1,
    unit_cents INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS receivables (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    os_id INTEGER REFERENCES service_orders(id),
    description TEXT NOT NULL, amount_cents INTEGER NOT NULL,
    due_date TEXT, paid_at TEXT, payment_method TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'aberto'
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    username TEXT NOT NULL,
    username_norm TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'usuario' CHECK (role IN ('admin', 'usuario')),
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    last_login_at TEXT
);
"""

USER_ROLE_LABELS = {"admin": "Administrador", "usuario": "Usuário"}
# PBKDF2-HMAC-SHA256: iterações alinhadas à recomendação atual da OWASP
# para esse algoritmo. A senha nunca é guardada em texto puro: só o
# resultado com salt aleatório exclusivo de cada usuário.
PASSWORD_ITERATIONS = 600_000
PASSWORD_MIN_LENGTH = 6
_USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,30}$")


def hash_password(password: str) -> str:
    """Gera o registro seguro da senha (algoritmo$iterações$salt$hash)."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", str(password).encode("utf-8"), salt, PASSWORD_ITERATIONS)
    return "pbkdf2-sha256${}${}${}".format(
        PASSWORD_ITERATIONS,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"))


def verify_password(password: str, stored: str) -> bool:
    """Confere a senha em tempo constante, sem revelar o motivo da falha."""
    try:
        algorithm, iterations, salt_b64, digest_b64 = str(stored).split("$", 3)
        if algorithm != "pbkdf2-sha256":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        candidate = hashlib.pbkdf2_hmac(
            "sha256", str(password).encode("utf-8"), salt, int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, expected)


def data_folder() -> str:
    """Pasta local de dados do usuário (criada se não existir)."""
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        folder = os.path.join(base, "C4AutoCenter")
    else:
        folder = os.path.join(os.path.expanduser("~"), ".c4-auto-center")
    os.makedirs(folder, exist_ok=True)
    return folder


def default_db_path() -> str:
    """Banco real da oficina."""
    return os.path.join(data_folder(), "c4_auto_center.db")


def demo_db_path() -> str:
    """Banco de demonstração, separado do real (nunca contamina a base)."""
    return os.path.join(data_folder(), "c4_auto_center_demo.db")


class Database:
    def __init__(self, path: str | None = None):
        self.path = path or default_db_path()
        if self.path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._init_schema()

    def close(self):
        self.conn.close()

    def _init_schema(self):
        self.conn.executescript(SCHEMA)
        # Catálogo intencionalmente vazio (Começar do zero marcando
        # "também excluir serviços e preços") não volta sozinho.
        empty_catalog = self._one(
            "SELECT value FROM settings WHERE key='services_catalog_empty'")
        count = self.conn.execute("SELECT COUNT(*) FROM services").fetchone()[0]
        if count == 0 and not (empty_catalog and empty_catalog["value"] == "1"):
            self.conn.executemany(
                "INSERT INTO services (name, category, price_cents, duration_min, description)"
                " VALUES (?, ?, ?, ?, ?)",
                DEFAULT_SERVICES,
            )
        defaults = {
            "workshop_name": "Minha Oficina",
            "workshop_phone": "",
            "workshop_address": "",
            "workshop_document": "",
        }
        for key, value in defaults.items():
            self.conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, value)
            )
        self.conn.commit()

    # ---------- helpers ----------
    def _rows(self, sql, params=()):
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def _one(self, sql, params=()):
        row = self.conn.execute(sql, params).fetchone()
        return dict(row) if row else None

    @staticmethod
    def _require(value, field, field_key="name"):
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ValidationError(
                f"Informe {field}. Este campo é obrigatório.",
                field=field_key)
        return value.strip() if isinstance(value, str) else value

    # ---------- configurações ----------
    def get_settings(self) -> dict:
        return {r["key"]: r["value"] for r in self._rows("SELECT * FROM settings")}

    def save_settings(self, values: dict):
        for key, value in values.items():
            self.conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value or "")),
            )
        self.conn.commit()

    # ---------- usuários e acesso (login) ----------
    @staticmethod
    def _public_user(row):
        if not row:
            return None
        user = dict(row)
        user.pop("password_hash", None)
        user.pop("username_norm", None)
        user["active"] = bool(user.get("active"))
        user["role_label"] = USER_ROLE_LABELS.get(user.get("role"), user.get("role"))
        return user

    @staticmethod
    def _validate_user_fields(name, username, role):
        name = Database._require(name, "o nome da pessoa", "name")
        username = Database._require(username, "o nome de usuário", "username")
        if not _USERNAME_RE.match(username):
            raise ValidationError(
                "Usuário: use de 3 a 30 caracteres, só letras, números, "
                "ponto, traço ou sublinhado, sem espaços. Ex.: carlos.silva",
                field="username")
        if role not in USER_ROLE_LABELS:
            raise ValidationError(
                "Perfil: escolha Administrador ou Usuário.", field="role")
        return name, username, role

    @staticmethod
    def _validate_password(password, confirmation):
        password = "" if password is None else str(password)
        confirmation = "" if confirmation is None else str(confirmation)
        if len(password) < PASSWORD_MIN_LENGTH:
            raise ValidationError(
                f"Senha: use pelo menos {PASSWORD_MIN_LENGTH} caracteres. "
                "Ex.: uma palavra conhecida + números.", field="password")
        if password != confirmation:
            raise ValidationError(
                "Confirmar senha: as senhas não conferem. Digite a mesma "
                "senha nos dois campos.", field="password_confirm")
        return password

    def has_users(self) -> bool:
        return bool(self._one("SELECT COUNT(*) AS n FROM users")["n"])

    def list_users(self):
        return [self._public_user(row) for row in self._rows(
            "SELECT * FROM users ORDER BY active DESC, role, name COLLATE NOCASE")]

    def get_user(self, user_id):
        return self._public_user(
            self._one("SELECT * FROM users WHERE id=?", (user_id,)))

    def _require_admin(self, actor_id):
        actor = self._one("SELECT * FROM users WHERE id=?", (actor_id,))
        if not actor or not actor["active"] or actor["role"] != "admin":
            raise ValidationError(
                "Somente um administrador ativo pode gerenciar usuários.")
        return actor

    def _check_username_free(self, username, exclude_id=None):
        row = self._one(
            "SELECT id FROM users WHERE username_norm=?",
            (username.casefold(),))
        if row and row["id"] != exclude_id:
            raise ValidationError(
                f"Usuário: '{username}' já está em uso. Escolha outro nome "
                "de usuário (maiúsculas e minúsculas contam como o mesmo).",
                field="username")

    def _active_admin_count(self):
        return self._one(
            "SELECT COUNT(*) AS n FROM users"
            " WHERE role='admin' AND active=1")["n"]

    def create_first_admin(self, name, username, password, confirmation):
        """Primeira abertura: cria o administrador. Sem senha de fábrica."""
        if self.has_users():
            raise ValidationError(
                "O usuário administrador já foi criado. Entre com usuário "
                "e senha; novos usuários são criados em Configurações.")
        name, username, _role = self._validate_user_fields(
            name, username, "admin")
        password = self._validate_password(password, confirmation)
        cur = self.conn.execute(
            "INSERT INTO users (name, username, username_norm, password_hash,"
            " role, active) VALUES (?, ?, ?, ?, 'admin', 1)",
            (name, username, username.casefold(), hash_password(password)))
        self.conn.commit()
        return self.get_user(cur.lastrowid)

    def authenticate(self, username, password):
        """Login. Erro genérico para usuário inexistente/senha errada."""
        username = str(username or "").strip()
        if not username:
            raise ValidationError("Informe o usuário.", field="username")
        if not password:
            raise ValidationError("Informe a senha.", field="password")
        row = self._one(
            "SELECT * FROM users WHERE username_norm=?",
            (username.casefold(),))
        if not row or not verify_password(password, row["password_hash"]):
            raise ValidationError(
                "Usuário ou senha incorretos. Confira e tente de novo.",
                field="password")
        if not row["active"]:
            raise ValidationError(
                "Este usuário está desativado. Peça a um administrador "
                "para reativar o acesso.", field="username")
        self.conn.execute(
            "UPDATE users SET last_login_at=? WHERE id=?",
            (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), row["id"]))
        self.conn.commit()
        return self.get_user(row["id"])

    def create_user(self, actor_id, name, username, password, confirmation,
                    role="usuario"):
        self._require_admin(actor_id)
        name, username, role = self._validate_user_fields(name, username, role)
        self._check_username_free(username)
        password = self._validate_password(password, confirmation)
        cur = self.conn.execute(
            "INSERT INTO users (name, username, username_norm, password_hash,"
            " role, active) VALUES (?, ?, ?, ?, ?, 1)",
            (name, username, username.casefold(), hash_password(password), role))
        self.conn.commit()
        return self.get_user(cur.lastrowid)

    def update_user(self, actor_id, user_id, name, username, role):
        self._require_admin(actor_id)
        current = self._one("SELECT * FROM users WHERE id=?", (user_id,))
        if not current:
            raise ValidationError("Usuário não encontrado.")
        name, username, role = self._validate_user_fields(name, username, role)
        self._check_username_free(username, exclude_id=user_id)
        if actor_id == user_id and role != current["role"]:
            raise ValidationError(
                "Você não pode mudar o seu próprio perfil. Peça a outro "
                "administrador.", field="role")
        if (current["role"] == "admin" and current["active"]
                and role != "admin" and self._active_admin_count() <= 1):
            raise ValidationError(
                "Este é o último administrador ativo: o perfil não pode "
                "ser rebaixado. Crie ou ative outro administrador antes.",
                field="role")
        self.conn.execute(
            "UPDATE users SET name=?, username=?, username_norm=?, role=?"
            " WHERE id=?",
            (name, username, username.casefold(), role, user_id))
        self.conn.commit()
        return self.get_user(user_id)

    def reset_user_password(self, actor_id, user_id, password, confirmation):
        self._require_admin(actor_id)
        if not self._one("SELECT id FROM users WHERE id=?", (user_id,)):
            raise ValidationError("Usuário não encontrado.")
        password = self._validate_password(password, confirmation)
        self.conn.execute(
            "UPDATE users SET password_hash=? WHERE id=?",
            (hash_password(password), user_id))
        self.conn.commit()
        return self.get_user(user_id)

    def set_user_active(self, actor_id, user_id, active):
        self._require_admin(actor_id)
        current = self._one("SELECT * FROM users WHERE id=?", (user_id,))
        if not current:
            raise ValidationError("Usuário não encontrado.")
        active = bool(active)
        if actor_id == user_id and not active:
            raise ValidationError(
                "Você não pode desativar o seu próprio usuário. Peça a "
                "outro administrador.")
        if (not active and current["role"] == "admin" and current["active"]
                and self._active_admin_count() <= 1):
            raise ValidationError(
                "Este é o último administrador ativo: ele não pode ser "
                "desativado. Crie ou ative outro administrador antes.")
        self.conn.execute(
            "UPDATE users SET active=? WHERE id=?",
            (1 if active else 0, user_id))
        self.conn.commit()
        return self.get_user(user_id)

    def delete_user(self, actor_id, user_id):
        self._require_admin(actor_id)
        current = self._one("SELECT * FROM users WHERE id=?", (user_id,))
        if not current:
            raise ValidationError("Usuário não encontrado.")
        if actor_id == user_id:
            raise ValidationError(
                "Você não pode excluir o seu próprio usuário. Peça a "
                "outro administrador.")
        if (current["role"] == "admin" and current["active"]
                and self._active_admin_count() <= 1):
            raise ValidationError(
                "Este é o último administrador ativo: ele não pode ser "
                "excluído. Crie ou ative outro administrador antes.")
        self.conn.execute("DELETE FROM users WHERE id=?", (user_id,))
        self.conn.commit()

    # ---------- clientes e veículos ----------
    def create_client(self, name, phone="", email="", document="", address="", notes=""):
        name = self._require(name, "o nome do cliente")
        cur = self.conn.execute(
            "INSERT INTO clients (name, phone, email, document, address, notes)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (name, phone.strip(), email.strip(), document.strip(), address.strip(), notes.strip()),
        )
        self.conn.commit()
        return cur.lastrowid

    def update_client(self, client_id, name, phone="", email="", document="", address="", notes=""):
        name = self._require(name, "o nome do cliente")
        self.conn.execute(
            "UPDATE clients SET name=?, phone=?, email=?, document=?, address=?, notes=?"
            " WHERE id=?",
            (name, phone.strip(), email.strip(), document.strip(), address.strip(),
             notes.strip(), client_id),
        )
        self.conn.commit()

    def delete_client(self, client_id):
        used = self._one(
            "SELECT (SELECT COUNT(*) FROM service_orders WHERE client_id=?) +"
            " (SELECT COUNT(*) FROM appointments WHERE client_id=?) +"
            " (SELECT COUNT(*) FROM quotes WHERE client_id=?) AS n",
            (client_id, client_id, client_id),
        )["n"]
        if used:
            raise ValidationError(
                "Este cliente já tem agendamentos, orçamentos ou ordens de serviço"
                " e não pode ser excluído."
            )
        self.conn.execute("DELETE FROM vehicles WHERE client_id=?", (client_id,))
        self.conn.execute("DELETE FROM clients WHERE id=?", (client_id,))
        self.conn.commit()

    def list_clients(self, search=""):
        sql = """
            SELECT c.*,
              (SELECT COUNT(*) FROM vehicles v WHERE v.client_id = c.id) AS vehicles_count,
              (SELECT COUNT(*) FROM service_orders o WHERE o.client_id = c.id) AS visits,
              (SELECT MAX(opened_at) FROM service_orders o WHERE o.client_id = c.id) AS last_visit
            FROM clients c
        """
        params = []
        if search.strip():
            term = f"%{search.strip()}%"
            sql += """ WHERE c.name LIKE ? OR c.phone LIKE ?
                       OR EXISTS (SELECT 1 FROM vehicles v WHERE v.client_id = c.id
                                  AND v.plate LIKE ?)"""
            params = [term, term, term]
        sql += " ORDER BY c.name"
        clients = self._rows(sql, params)
        for client in clients:
            client["total_spent_cents"] = self._one(
                "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM receivables r"
                " JOIN service_orders o ON o.id = r.os_id WHERE o.client_id = ?",
                (client["id"],),
            )["total"]
        return clients

    def get_client(self, client_id):
        return self._one("SELECT * FROM clients WHERE id=?", (client_id,))

    def create_vehicle(self, client_id, plate, brand="", model="", year=None, color="", km=0):
        if not self.get_client(client_id):
            raise ValidationError("Cliente: selecione um cliente da lista.", field="client")
        plate = normalize_plate(plate)
        existing = self._one("SELECT id FROM vehicles WHERE plate=?", (plate,))
        if existing:
            raise ValidationError(f"A placa {plate} já está cadastrada.")
        cur = self.conn.execute(
            "INSERT INTO vehicles (client_id, plate, brand, model, year, color, km)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (client_id, plate, brand.strip(), model.strip(), year or None,
             color.strip(), int(km or 0)),
        )
        self.conn.commit()
        return cur.lastrowid

    def update_vehicle(self, vehicle_id, plate, brand="", model="", year=None, color="", km=0):
        plate = normalize_plate(plate)
        existing = self._one(
            "SELECT id FROM vehicles WHERE plate=? AND id<>?", (plate, vehicle_id)
        )
        if existing:
            raise ValidationError(f"A placa {plate} já está cadastrada.")
        self.conn.execute(
            "UPDATE vehicles SET plate=?, brand=?, model=?, year=?, color=?, km=? WHERE id=?",
            (plate, brand.strip(), model.strip(), year or None, color.strip(),
             int(km or 0), vehicle_id),
        )
        self.conn.commit()

    def delete_vehicle(self, vehicle_id):
        used = self._one(
            "SELECT (SELECT COUNT(*) FROM service_orders WHERE vehicle_id=?) +"
            " (SELECT COUNT(*) FROM appointments WHERE vehicle_id=?) AS n",
            (vehicle_id, vehicle_id),
        )["n"]
        if used:
            raise ValidationError(
                "Este veículo já tem agendamentos ou ordens de serviço e não pode ser excluído."
            )
        self.conn.execute("DELETE FROM vehicles WHERE id=?", (vehicle_id,))
        self.conn.commit()

    def list_vehicles(self, client_id=None):
        sql = ("SELECT v.*, c.name AS client_name FROM vehicles v"
               " JOIN clients c ON c.id = v.client_id")
        params = []
        if client_id:
            sql += " WHERE v.client_id=?"
            params.append(client_id)
        return self._rows(sql + " ORDER BY c.name, v.plate", params)

    def client_history(self, client_id):
        """Histórico de atendimentos em linhas de tabela (data, OS, serviço...)."""
        orders = self._rows(
            """SELECT o.id, o.opened_at, o.km, o.mechanic, o.status, o.discount_cents,
                      v.plate
               FROM service_orders o LEFT JOIN vehicles v ON v.id = o.vehicle_id
               WHERE o.client_id=? ORDER BY o.opened_at DESC, o.id DESC""",
            (client_id,),
        )
        for order in orders:
            items = self.os_items(order["id"])
            order["services"] = "; ".join(i["description"] for i in items) or "—"
            order["total_cents"] = self.os_total(order["id"])
            order["status_label"] = OS_STATUS_LABELS.get(order["status"], order["status"])
        return orders

    # ---------- serviços e peças ----------
    def create_service(self, name, category="Geral", price_cents=0, duration_min=60, description=""):
        name = self._require(name, "o nome do serviço")
        if price_cents < 0:
            raise ValidationError("Preço: não pode ser negativo. Lance um valor em reais, ex.: 180,00.", field="price")
        cur = self.conn.execute(
            "INSERT INTO services (name, category, price_cents, duration_min, description)"
            " VALUES (?, ?, ?, ?, ?)",
            (name, category.strip() or "Geral", int(price_cents), int(duration_min or 60),
             description.strip()),
        )
        self.conn.commit()
        return cur.lastrowid

    def update_service(self, service_id, name, category="Geral", price_cents=0,
                       duration_min=60, description=""):
        name = self._require(name, "o nome do serviço")
        if price_cents < 0:
            raise ValidationError("Preço: não pode ser negativo. Lance um valor em reais, ex.: 180,00.", field="price")
        self.conn.execute(
            "UPDATE services SET name=?, category=?, price_cents=?, duration_min=?,"
            " description=? WHERE id=?",
            (name, category.strip() or "Geral", int(price_cents), int(duration_min or 60),
             description.strip(), service_id),
        )
        self.conn.commit()

    def delete_service(self, service_id):
        self.conn.execute("UPDATE services SET active=0 WHERE id=?", (service_id,))
        self.conn.commit()

    def list_services(self, search=""):
        sql = "SELECT * FROM services WHERE active=1"
        params = []
        if search.strip():
            sql += " AND (name LIKE ? OR category LIKE ?)"
            term = f"%{search.strip()}%"
            params = [term, term]
        return self._rows(sql + " ORDER BY category, name", params)

    def get_service(self, service_id):
        return self._one("SELECT * FROM services WHERE id=?", (service_id,))

    def service_duration(self, service_id, default=60):
        """Tempo estimado do serviço (min) para preencher o agendamento.

        Sem serviço, serviço inexistente ou tempo inválido, devolve o padrão.
        """
        if not service_id:
            return int(default or 60)
        service = self.get_service(service_id)
        duration = (service or {}).get("duration_min")
        try:
            duration = int(duration)
        except (TypeError, ValueError):
            return int(default or 60)
        return duration if duration > 0 else int(default or 60)

    def create_part(self, name, code="", cost_cents=0, sale_cents=0, stock=0, min_stock=0):
        name = self._require(name, "o nome da peça")
        if min(cost_cents, sale_cents, stock, min_stock) < 0:
            raise ValidationError(
                "Preços e quantidades não podem ser negativos. Confira "
                "custo, preço de venda, estoque e estoque mínimo.")
        cur = self.conn.execute(
            "INSERT INTO parts (name, code, cost_cents, sale_cents, stock, min_stock)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (name, code.strip(), int(cost_cents), int(sale_cents), int(stock), int(min_stock)),
        )
        self.conn.commit()
        return cur.lastrowid

    def update_part(self, part_id, name, code="", cost_cents=0, sale_cents=0, stock=0, min_stock=0):
        name = self._require(name, "o nome da peça")
        if min(cost_cents, sale_cents, stock, min_stock) < 0:
            raise ValidationError(
                "Preços e quantidades não podem ser negativos. Confira "
                "custo, preço de venda, estoque e estoque mínimo.")
        self.conn.execute(
            "UPDATE parts SET name=?, code=?, cost_cents=?, sale_cents=?, stock=?,"
            " min_stock=? WHERE id=?",
            (name, code.strip(), int(cost_cents), int(sale_cents), int(stock),
             int(min_stock), part_id),
        )
        self.conn.commit()

    def delete_part(self, part_id):
        self.conn.execute("DELETE FROM parts WHERE id=?", (part_id,))
        self.conn.commit()

    def list_parts(self, search=""):
        sql = "SELECT * FROM parts"
        params = []
        if search.strip():
            sql += " WHERE name LIKE ? OR code LIKE ?"
            term = f"%{search.strip()}%"
            params = [term, term]
        return self._rows(sql + " ORDER BY name", params)

    def get_part(self, part_id):
        return self._one("SELECT * FROM parts WHERE id=?", (part_id,))

    # ---------- agenda ----------
    def _check_conflict(self, date_iso, time_hhmm, duration_min, responsible, vehicle_id,
                        ignore_id=None):
        start = time_to_minutes(time_hhmm)
        end = start + int(duration_min or 60)
        others = self._rows(
            "SELECT * FROM appointments WHERE date=? AND status='agendado'", (date_iso,)
        )
        for other in others:
            if ignore_id and other["id"] == ignore_id:
                continue
            o_start = time_to_minutes(other["time"])
            o_end = o_start + int(other["duration_min"] or 60)
            if start >= o_end or o_start >= end:
                continue
            same_responsible = (other["responsible"] or "").strip().lower() == \
                (responsible or "").strip().lower()
            same_vehicle = vehicle_id and other["vehicle_id"] == vehicle_id
            if same_responsible or same_vehicle:
                client = self.get_client(other["client_id"])
                who = client["name"] if client else "outro cliente"
                raise ValidationError(
                    f"Horário: já existe agendamento às {other['time']}"
                    f" ({who}) neste período. Escolha outro horário ou "
                    "responsável.", field="time")

    def _validate_vehicle_belongs_to_client(self, client_id, vehicle_id):
        """Veículo (quando informado) tem de ser do cliente selecionado."""
        if vehicle_id is None:
            return
        vehicle = self._one("SELECT * FROM vehicles WHERE id=?", (vehicle_id,))
        if not vehicle:
            raise ValidationError(
                "Veículo: selecione um veículo cadastrado para o cliente.",
                field="vehicle")
        if vehicle["client_id"] != client_id:
            raise ValidationError(
                "Veículo: o veículo selecionado pertence a outro cliente. "
                "Selecione um dos veículos cadastrados para o cliente "
                "escolhido.", field="vehicle")

    def create_appointment(self, client_id, vehicle_id=None, service_id=None, date_text=None,
                           time_text=None, duration_min=60, responsible="", notes=""):
        if not self.get_client(client_id):
            raise ValidationError("Cliente: selecione um cliente da lista.", field="client")
        self._validate_vehicle_belongs_to_client(client_id, vehicle_id)
        date_iso = parse_date(date_text, "Data", field_key="date")
        time_hhmm = parse_time(time_text, "Hora", field_key="time")
        duration_min = int(duration_min or 60)
        if duration_min <= 0:
            raise ValidationError(
                "Duração (min): deve ser maior que zero, ex.: 60.",
                field="duration")
        self._check_conflict(date_iso, time_hhmm, duration_min, responsible, vehicle_id)
        cur = self.conn.execute(
            "INSERT INTO appointments (client_id, vehicle_id, service_id, date, time,"
            " duration_min, responsible, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (client_id, vehicle_id, service_id, date_iso, time_hhmm, duration_min,
             responsible.strip(), notes.strip()),
        )
        self.conn.commit()
        return cur.lastrowid

    def cancel_appointment(self, appointment_id):
        self.conn.execute(
            "UPDATE appointments SET status='cancelado' WHERE id=? AND status='agendado'",
            (appointment_id,),
        )
        self.conn.commit()

    def list_appointments(self, start_iso=None, end_iso=None):
        sql = """SELECT a.*, c.name AS client_name, v.plate, s.name AS service_name
                 FROM appointments a JOIN clients c ON c.id = a.client_id
                 LEFT JOIN vehicles v ON v.id = a.vehicle_id
                 LEFT JOIN services s ON s.id = a.service_id WHERE 1=1"""
        params = []
        if start_iso:
            sql += " AND a.date >= ?"
            params.append(start_iso)
        if end_iso:
            sql += " AND a.date <= ?"
            params.append(end_iso)
        rows = self._rows(sql + " ORDER BY a.date, a.time", params)
        for row in rows:
            row["status_label"] = APPOINTMENT_STATUS_LABELS.get(row["status"], row["status"])
        return rows

    def checkin_appointment(self, appointment_id):
        """Check-in do agendamento gera a ordem de serviço (coluna Aguardando)."""
        appt = self._one("SELECT * FROM appointments WHERE id=?", (appointment_id,))
        if not appt:
            raise ValidationError("Agendamento não encontrado.")
        if appt["service_order_id"]:
            return appt["service_order_id"]
        if appt["status"] == "cancelado":
            raise ValidationError("Agendamento cancelado não pode fazer check-in.")
        os_id = self.create_service_order(
            appt["client_id"], appt["vehicle_id"], mechanic=appt["responsible"],
            problem=appt["notes"], appointment_id=appointment_id,
            _validate_vehicle=False,  # registro antigo: não travar o check-in
        )
        if appt["service_id"]:
            service = self.get_service(appt["service_id"])
            if service:
                self.add_os_item(os_id, "servico", service["id"], service["name"], 1,
                                 service["price_cents"])
        self.conn.execute(
            "UPDATE appointments SET status='checkin', service_order_id=? WHERE id=?",
            (os_id, appointment_id),
        )
        self.conn.commit()
        return os_id

    # ---------- ordens de serviço ----------
    def create_service_order(self, client_id, vehicle_id=None, mechanic="", problem="",
                             km=0, appointment_id=None, quote_id=None,
                             _validate_vehicle=True):
        if not self.get_client(client_id):
            raise ValidationError("Cliente: selecione um cliente da lista.", field="client")
        if _validate_vehicle:
            self._validate_vehicle_belongs_to_client(client_id, vehicle_id)
        cur = self.conn.execute(
            "INSERT INTO service_orders (client_id, vehicle_id, mechanic, problem, km,"
            " appointment_id, quote_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (client_id, vehicle_id, mechanic.strip(), problem.strip(), int(km or 0),
             appointment_id, quote_id),
        )
        self.conn.commit()
        return cur.lastrowid

    def get_service_order(self, os_id):
        order = self._one(
            """SELECT o.*, c.name AS client_name, c.phone AS client_phone, v.plate,
                      v.brand, v.model
               FROM service_orders o JOIN clients c ON c.id = o.client_id
               LEFT JOIN vehicles v ON v.id = o.vehicle_id WHERE o.id=?""",
            (os_id,),
        )
        if order:
            order["status_label"] = OS_STATUS_LABELS.get(order["status"], order["status"])
            order["total_cents"] = self.os_total(os_id)
        return order

    def list_service_orders(self, status=None):
        sql = """SELECT o.*, c.name AS client_name, v.plate
                 FROM service_orders o JOIN clients c ON c.id = o.client_id
                 LEFT JOIN vehicles v ON v.id = o.vehicle_id WHERE 1=1"""
        params = []
        if status:
            sql += " AND o.status=?"
            params.append(status)
        orders = self._rows(sql + " ORDER BY o.opened_at, o.id", params)
        for order in orders:
            order["status_label"] = OS_STATUS_LABELS.get(order["status"], order["status"])
            order["total_cents"] = self.os_total(order["id"])
        return orders

    def update_service_order(self, os_id, mechanic=None, problem=None, diagnosis=None,
                             km=None, discount_cents=None):
        if discount_cents is not None and int(discount_cents) < 0:
            raise ValidationError(
                "Desconto (R$): não pode ser negativo. Lance 0 ou um "
                "valor em reais, ex.: 20,00.", field="discount")
        order = self.get_service_order(os_id)
        if not order:
            raise ValidationError("Ordem de serviço não encontrada.")
        self.conn.execute(
            "UPDATE service_orders SET mechanic=?, problem=?, diagnosis=?, km=?,"
            " discount_cents=? WHERE id=?",
            (
                order["mechanic"] if mechanic is None else mechanic.strip(),
                order["problem"] if problem is None else problem.strip(),
                order["diagnosis"] if diagnosis is None else diagnosis.strip(),
                order["km"] if km is None else int(km or 0),
                order["discount_cents"] if discount_cents is None else int(discount_cents),
                os_id,
            ),
        )
        self.conn.commit()

    def move_service_order(self, os_id, new_status):
        if new_status not in OS_COLUMNS:
            raise ValidationError(f"Coluna inválida do kanban: {new_status}.")
        order = self.get_service_order(os_id)
        if not order:
            raise ValidationError("Ordem de serviço não encontrada.")
        if order["status"] in ("entregue", "cancelada"):
            raise ValidationError("OS entregue/cancelada não volta para o kanban.")
        self.conn.execute(
            "UPDATE service_orders SET status=? WHERE id=?", (new_status, os_id)
        )
        self.conn.commit()
        return new_status

    def advance_service_order(self, os_id, direction=1):
        order = self.get_service_order(os_id)
        if not order or order["status"] not in OS_COLUMNS:
            raise ValidationError("Esta OS não está no fluxo do kanban.")
        index = OS_COLUMNS.index(order["status"]) + (1 if direction > 0 else -1)
        if index < 0:
            raise ValidationError("A OS já está na primeira coluna.")
        if index >= len(OS_COLUMNS):
            raise ValidationError(
                "A OS já está em 'Pronto p/ retirada'. Use Entregar para finalizar."
            )
        return self.move_service_order(os_id, OS_COLUMNS[index])

    def os_items(self, os_id):
        return self._rows(
            "SELECT * FROM os_items WHERE os_id=? ORDER BY kind, id", (os_id,)
        )

    def os_subtotal(self, os_id):
        return self._one(
            "SELECT COALESCE(SUM(qty * unit_cents), 0) AS total FROM os_items WHERE os_id=?",
            (os_id,),
        )["total"]

    def os_total(self, os_id):
        order = self._one(
            "SELECT discount_cents FROM service_orders WHERE id=?", (os_id,)
        )
        discount = order["discount_cents"] if order else 0
        return max(0, int(round(self.os_subtotal(os_id))) - int(discount or 0))

    def add_os_item(self, os_id, kind, ref_id, description, qty=1, unit_cents=0):
        order = self.get_service_order(os_id)
        if not order:
            raise ValidationError("Ordem de serviço não encontrada.")
        if order["status"] in ("entregue", "cancelada"):
            raise ValidationError("Não é possível alterar itens de OS entregue/cancelada.")
        description = self._require(description, "a descrição do item")
        qty = float(qty or 0)
        if qty <= 0:
            raise ValidationError(
                "Quantidade: deve ser maior que zero, ex.: 1 ou 0,5.",
                field="qty")
        if kind == "peca" and ref_id:
            part = self.get_part(ref_id)
            if not part:
                raise ValidationError("Peça não encontrada.")
            if part["stock"] < qty:
                raise ValidationError(
                    f"Estoque insuficiente de '{part['name']}':"
                    f" {part['stock']} unidade(s) disponível(is)."
                )
            self.conn.execute(
                "UPDATE parts SET stock = stock - ? WHERE id=?", (int(qty), ref_id)
            )
        cur = self.conn.execute(
            "INSERT INTO os_items (os_id, kind, ref_id, description, qty, unit_cents)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (os_id, kind, ref_id, description, qty, int(unit_cents)),
        )
        self.conn.commit()
        return cur.lastrowid

    def remove_os_item(self, item_id):
        item = self._one("SELECT * FROM os_items WHERE id=?", (item_id,))
        if not item:
            return
        if item["kind"] == "peca" and item["ref_id"]:
            self.conn.execute(
                "UPDATE parts SET stock = stock + ? WHERE id=?",
                (int(item["qty"]), item["ref_id"]),
            )
        self.conn.execute("DELETE FROM os_items WHERE id=?", (item_id,))
        self.conn.commit()

    def deliver_service_order(self, os_id, due_days=0):
        """Entrega a OS e gera a conta a receber com o total."""
        order = self.get_service_order(os_id)
        if not order:
            raise ValidationError("Ordem de serviço não encontrada.")
        if order["status"] == "entregue":
            existing = self._one(
                "SELECT id FROM receivables WHERE os_id=?", (os_id,)
            )
            return existing["id"] if existing else None
        if order["status"] != "pronto":
            raise ValidationError(
                "Só é possível entregar uma OS em 'Pronto p/ retirada'."
                " Avance o cartão no kanban primeiro."
            )
        total = self.os_total(os_id)
        due = (date.today() + timedelta(days=int(due_days or 0))).isoformat()
        cur = self.conn.execute(
            "INSERT INTO receivables (os_id, description, amount_cents, due_date)"
            " VALUES (?, ?, ?, ?)",
            (os_id, f"OS #{os_id} — {order['client_name']}", total, due),
        )
        self.conn.execute(
            "UPDATE service_orders SET status='entregue', delivered_at=? WHERE id=?",
            (today_iso(), os_id),
        )
        if order["appointment_id"]:
            self.conn.execute(
                "UPDATE appointments SET status='concluido' WHERE id=?",
                (order["appointment_id"],),
            )
        self.conn.commit()
        return cur.lastrowid

    # ---------- orçamentos ----------
    def create_quote(self, client_id, vehicle_id=None, valid_until=None,
                     discount_cents=0, notes=""):
        if int(discount_cents or 0) < 0:
            raise ValidationError(
                "Desconto (R$): não pode ser negativo. Lance 0 ou um "
                "valor em reais, ex.: 20,00.", field="discount")
        if not self.get_client(client_id):
            raise ValidationError("Cliente: selecione um cliente da lista.", field="client")
        self._validate_vehicle_belongs_to_client(client_id, vehicle_id)
        valid_iso = parse_date(valid_until, "Validade", field_key="valid_until") if valid_until else \
            (date.today() + timedelta(days=15)).isoformat()
        cur = self.conn.execute(
            "INSERT INTO quotes (client_id, vehicle_id, valid_until, discount_cents, notes)"
            " VALUES (?, ?, ?, ?, ?)",
            (client_id, vehicle_id, valid_iso, int(discount_cents or 0), notes.strip()),
        )
        self.conn.commit()
        return cur.lastrowid

    def update_quote(self, quote_id, status=None, valid_until=None, discount_cents=None,
                     notes=None):
        if discount_cents is not None and int(discount_cents) < 0:
            raise ValidationError(
                "Desconto (R$): não pode ser negativo. Lance 0 ou um "
                "valor em reais, ex.: 20,00.", field="discount")
        quote = self.get_quote(quote_id)
        if not quote:
            raise ValidationError("Orçamento não encontrado.")
        if status and status not in QUOTE_STATUS_LABELS:
            raise ValidationError(f"Status de orçamento inválido: {status}.")
        self.conn.execute(
            "UPDATE quotes SET status=?, valid_until=?, discount_cents=?, notes=? WHERE id=?",
            (
                status or quote["status"],
                parse_date(valid_until, "Validade", field_key="valid_until") if valid_until else quote["valid_until"],
                quote["discount_cents"] if discount_cents is None else int(discount_cents),
                quote["notes"] if notes is None else notes.strip(),
                quote_id,
            ),
        )
        self.conn.commit()

    def delete_quote(self, quote_id):
        quote = self.get_quote(quote_id)
        if quote and quote["service_order_id"]:
            raise ValidationError("Orçamento já convertido em OS não pode ser excluído.")
        self.conn.execute("DELETE FROM quotes WHERE id=?", (quote_id,))
        self.conn.commit()

    def get_quote(self, quote_id):
        quote = self._one(
            """SELECT q.*, c.name AS client_name, c.phone AS client_phone, v.plate,
                      v.brand, v.model
               FROM quotes q JOIN clients c ON c.id = q.client_id
               LEFT JOIN vehicles v ON v.id = q.vehicle_id WHERE q.id=?""",
            (quote_id,),
        )
        if quote:
            quote["status_label"] = QUOTE_STATUS_LABELS.get(quote["status"], quote["status"])
            quote["total_cents"] = self.quote_total(quote_id)
        return quote

    def list_quotes(self, status=None):
        sql = """SELECT q.*, c.name AS client_name, v.plate FROM quotes q
                 JOIN clients c ON c.id = q.client_id
                 LEFT JOIN vehicles v ON v.id = q.vehicle_id WHERE 1=1"""
        params = []
        if status:
            sql += " AND q.status=?"
            params.append(status)
        quotes = self._rows(sql + " ORDER BY q.created_at DESC, q.id DESC", params)
        for quote in quotes:
            quote["status_label"] = QUOTE_STATUS_LABELS.get(quote["status"], quote["status"])
            quote["total_cents"] = self.quote_total(quote["id"])
        return quotes

    def quote_items(self, quote_id):
        return self._rows(
            "SELECT * FROM quote_items WHERE quote_id=? ORDER BY id", (quote_id,)
        )

    def quote_total(self, quote_id):
        quote = self._one("SELECT discount_cents FROM quotes WHERE id=?", (quote_id,))
        subtotal = self._one(
            "SELECT COALESCE(SUM(qty * unit_cents), 0) AS total FROM quote_items"
            " WHERE quote_id=?",
            (quote_id,),
        )["total"]
        discount = quote["discount_cents"] if quote else 0
        return max(0, int(round(subtotal)) - int(discount or 0))

    def add_quote_item(self, quote_id, description, qty=1, unit_cents=0, service_id=None):
        if not self.get_quote(quote_id):
            raise ValidationError("Orçamento não encontrado.")
        description = self._require(description, "a descrição do item")
        if float(qty or 0) <= 0:
            raise ValidationError(
                "Quantidade: deve ser maior que zero, ex.: 1 ou 0,5.",
                field="qty")
        cur = self.conn.execute(
            "INSERT INTO quote_items (quote_id, service_id, description, qty, unit_cents)"
            " VALUES (?, ?, ?, ?, ?)",
            (quote_id, service_id, description, float(qty), int(unit_cents)),
        )
        self.conn.commit()
        return cur.lastrowid

    def remove_quote_item(self, item_id):
        self.conn.execute("DELETE FROM quote_items WHERE id=?", (item_id,))
        self.conn.commit()

    def approve_quote(self, quote_id):
        """Aprovar o orçamento converte em ordem de serviço (kanban: Aguardando)."""
        quote = self.get_quote(quote_id)
        if not quote:
            raise ValidationError("Orçamento não encontrado.")
        if quote["service_order_id"]:
            return quote["service_order_id"]
        items = self.quote_items(quote_id)
        if not items:
            raise ValidationError("Adicione ao menos um item antes de aprovar o orçamento.")
        os_id = self.create_service_order(
            quote["client_id"], quote["vehicle_id"], problem=quote["notes"],
            quote_id=quote_id, _validate_vehicle=False,
        )
        for item in items:
            self.conn.execute(
                "INSERT INTO os_items (os_id, kind, ref_id, description, qty, unit_cents)"
                " VALUES (?, 'servico', ?, ?, ?, ?)",
                (os_id, item["service_id"], item["description"], item["qty"],
                 item["unit_cents"]),
            )
        self.conn.execute(
            "UPDATE service_orders SET discount_cents=? WHERE id=?",
            (quote["discount_cents"], os_id),
        )
        self.conn.execute(
            "UPDATE quotes SET status='aprovado', service_order_id=? WHERE id=?",
            (os_id, quote_id),
        )
        self.conn.commit()
        return os_id

    # ---------- financeiro ----------
    def list_receivables(self, status=None):
        sql = "SELECT * FROM receivables WHERE 1=1"
        params = []
        if status:
            sql += " AND status=?"
            params.append(status)
        return self._rows(sql + " ORDER BY COALESCE(paid_at, due_date), id", params)

    def register_payment(self, receivable_id, payment_method="Pix", paid_date=None):
        rec = self._one("SELECT * FROM receivables WHERE id=?", (receivable_id,))
        if not rec:
            raise ValidationError("Conta a receber não encontrada.")
        if rec["status"] == "pago":
            raise ValidationError("Esta conta já está paga.")
        self.conn.execute(
            "UPDATE receivables SET status='pago', paid_at=?, payment_method=? WHERE id=?",
            (parse_date(paid_date, "Data do pagamento", field_key="date") if paid_date else today_iso(),
             (payment_method or "Pix").strip(), receivable_id),
        )
        self.conn.commit()

    def financial_summary(self, start_iso=None, end_iso=None):
        first, last = month_bounds(today_iso())
        start_iso = start_iso or first
        end_iso = end_iso or last
        received = self._one(
            "SELECT COALESCE(SUM(amount_cents),0) AS total, COUNT(*) AS n FROM receivables"
            " WHERE status='pago' AND paid_at BETWEEN ? AND ?",
            (start_iso, end_iso),
        )
        open_rec = self._one(
            "SELECT COALESCE(SUM(amount_cents),0) AS total, COUNT(*) AS n FROM receivables"
            " WHERE status='aberto'"
        )
        overdue = self._one(
            "SELECT COALESCE(SUM(amount_cents),0) AS total, COUNT(*) AS n FROM receivables"
            " WHERE status='aberto' AND due_date < ?",
            (today_iso(),),
        )
        by_method = self._rows(
            "SELECT payment_method, COALESCE(SUM(amount_cents),0) AS total"
            " FROM receivables WHERE status='pago' AND paid_at BETWEEN ? AND ?"
            " GROUP BY payment_method ORDER BY total DESC",
            (start_iso, end_iso),
        )
        return {
            "start": start_iso, "end": end_iso,
            "received_cents": received["total"], "received_count": received["n"],
            "open_cents": open_rec["total"], "open_count": open_rec["n"],
            "overdue_cents": overdue["total"], "overdue_count": overdue["n"],
            "by_method": by_method,
        }

    # ---------- painel, relatórios e busca ----------
    def dashboard(self, day_iso=None):
        day_iso = day_iso or today_iso()
        first, last = month_bounds(day_iso)
        appointments = self.list_appointments(day_iso, day_iso)
        open_orders = [o for o in self.list_service_orders() if o["status"] in OS_COLUMNS]
        pending_quotes = [q for q in self.list_quotes()
                          if q["status"] in ("rascunho", "enviado")]
        revenue = self._one(
            "SELECT COALESCE(SUM(amount_cents),0) AS total FROM receivables"
            " WHERE status='pago' AND paid_at BETWEEN ? AND ?",
            (first, last),
        )["total"]
        delivered_month = self._one(
            "SELECT COUNT(*) AS n FROM service_orders WHERE status='entregue'"
            " AND delivered_at BETWEEN ? AND ?",
            (first, last),
        )["n"]
        low_stock = self._rows(
            "SELECT * FROM parts WHERE stock <= min_stock ORDER BY stock, name"
        )
        return {
            "date": day_iso,
            "appointments_today": [a for a in appointments if a["status"] != "cancelado"],
            "appointments_count": len([a for a in appointments
                                       if a["status"] == "agendado"]),
            "open_orders": open_orders,
            "open_orders_count": len(open_orders),
            "pending_quotes": pending_quotes,
            "pending_quotes_count": len(pending_quotes),
            "revenue_month_cents": revenue,
            "delivered_month": delivered_month,
            "low_stock": low_stock,
        }

    def reports(self, start_iso, end_iso):
        start_iso, end_iso = parse_date(start_iso), parse_date(end_iso)
        revenue = self._one(
            "SELECT COALESCE(SUM(amount_cents),0) AS total, COUNT(*) AS n FROM receivables"
            " WHERE status='pago' AND paid_at BETWEEN ? AND ?",
            (start_iso, end_iso),
        )
        top_services = self._rows(
            """SELECT i.description, SUM(i.qty) AS qty,
                      SUM(i.qty * i.unit_cents) AS total_cents
               FROM os_items i JOIN service_orders o ON o.id = i.os_id
               WHERE i.kind='servico' AND o.opened_at BETWEEN ? AND ?
               GROUP BY i.description ORDER BY qty DESC, total_cents DESC LIMIT 10""",
            (start_iso, end_iso),
        )
        # Total em ordens (itens menos desconto), coerente com o relatório
        # "Clientes que mais retornam" gerado em PDF/CSV.
        top_clients = self._rows(
            """SELECT c.name, COUNT(o.id) AS visits,
                      COALESCE((SELECT SUM(i.qty * i.unit_cents)
                                FROM os_items i
                                JOIN service_orders o2 ON o2.id = i.os_id
                                WHERE o2.client_id = c.id
                                  AND o2.opened_at BETWEEN ? AND ?), 0)
                      - COALESCE(SUM(o.discount_cents), 0) AS total_cents
               FROM clients c JOIN service_orders o ON o.client_id = c.id
               WHERE o.opened_at BETWEEN ? AND ?
               GROUP BY c.id ORDER BY visits DESC, total_cents DESC LIMIT 10""",
            (start_iso, end_iso, start_iso, end_iso),
        )
        orders_by_status = self._rows(
            "SELECT status, COUNT(*) AS n FROM service_orders GROUP BY status"
        )
        return {
            "start": start_iso, "end": end_iso,
            "revenue_cents": revenue["total"], "payments": revenue["n"],
            "top_services": top_services, "top_clients": top_clients,
            "orders_by_status": orders_by_status,
        }

    def global_search(self, term):
        term = (term or "").strip()
        if not term:
            return []
        like = f"%{term}%"
        results = []
        for client in self._rows(
            "SELECT id, name, phone FROM clients WHERE name LIKE ? OR phone LIKE ?"
            " ORDER BY name LIMIT 10", (like, like)
        ):
            results.append({"kind": "Cliente", "id": client["id"],
                            "label": f"{client['name']} — {client['phone'] or 'sem telefone'}"})
        for vehicle in self._rows(
            "SELECT v.id, v.plate, v.brand, v.model, c.name AS client_name FROM vehicles v"
            " JOIN clients c ON c.id=v.client_id WHERE v.plate LIKE ? LIMIT 10", (like,)
        ):
            results.append({"kind": "Veículo", "id": vehicle["id"],
                            "label": f"{vehicle['plate']} {vehicle['brand']} {vehicle['model']}"
                                     f" — {vehicle['client_name']}"})
        os_term = term.lstrip("#").strip()
        if os_term.isdigit():
            order = self.get_service_order(int(os_term))
            if order:
                results.append({"kind": "OS", "id": order["id"],
                                "label": f"OS #{order['id']} — {order['client_name']}"
                                         f" ({order['status_label']})"})
        for order in self._rows(
            "SELECT o.id, c.name AS client_name, o.status FROM service_orders o"
            " JOIN clients c ON c.id=o.client_id WHERE c.name LIKE ?"
            " ORDER BY o.id DESC LIMIT 10", (like,)
        ):
            if not any(r["kind"] == "OS" and r["id"] == order["id"] for r in results):
                results.append({"kind": "OS", "id": order["id"],
                                "label": f"OS #{order['id']} — {order['client_name']}"
                                         f" ({OS_STATUS_LABELS.get(order['status'], order['status'])})"})
        return results

    # ---------- backup / restauração / demonstração ----------
    def backup_to(self, destination: str):
        if self.path == ":memory:":
            raise ValidationError("Banco em memória não pode gerar backup em arquivo.")
        folder = os.path.dirname(os.path.abspath(destination))
        os.makedirs(folder, exist_ok=True)
        dest = sqlite3.connect(destination)
        try:
            self.conn.backup(dest)
        finally:
            dest.close()
        return destination

    def restore_from(self, source: str):
        if not os.path.isfile(source):
            raise ValidationError("Arquivo de backup não encontrado.")
        try:
            check = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
            tables = {r[0] for r in check.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            check.close()
        except sqlite3.Error:
            raise ValidationError("O arquivo selecionado não é um backup válido do sistema.")
        required = {"clients", "vehicles", "service_orders", "settings"}
        if not required.issubset(tables):
            raise ValidationError("O arquivo selecionado não é um backup válido do sistema.")
        if self.path == ":memory:":
            raise ValidationError("Banco em memória não pode ser restaurado de arquivo.")
        self.conn.close()
        shutil.copyfile(source, self.path)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._init_schema()

    def reset_data(self, delete_services=False):
        """Começar do zero: apaga os cadastros e movimentos, mantém as
        configurações (dados da oficina e espelho da licença).

        delete_services=False restaura o catálogo padrão de serviços;
        True exclui também serviços e preços e o catálogo fica vazio
        (não volta sozinho ao reabrir). Não mexe no teste/ativação nem
        nos usuários/senhas de acesso (decisão v0.6.0: zerar é da base
        da oficina, não de quem pode entrar no sistema).
        """
        tables = ["receivables", "os_items", "service_orders", "quote_items",
                  "quotes", "appointments", "vehicles", "clients", "parts",
                  "services"]
        self.conn.execute("PRAGMA foreign_keys = OFF")
        try:
            for table in tables:
                self.conn.execute(f"DELETE FROM {table}")
            self.conn.execute(
                "DELETE FROM sqlite_sequence WHERE name IN (%s)"
                % ",".join("?" * len(tables)), tables)
            if delete_services:
                self.conn.execute(
                    "INSERT INTO settings (key, value) VALUES"
                    " ('services_catalog_empty', '1')"
                    " ON CONFLICT(key) DO UPDATE SET value='1'")
            else:
                self.conn.execute(
                    "INSERT INTO settings (key, value) VALUES"
                    " ('services_catalog_empty', '0')"
                    " ON CONFLICT(key) DO UPDATE SET value='0'")
                self.conn.executemany(
                    "INSERT INTO services (name, category, price_cents,"
                    " duration_min, description) VALUES (?, ?, ?, ?, ?)",
                    DEFAULT_SERVICES)
            self.conn.commit()
        finally:
            self.conn.execute("PRAGMA foreign_keys = ON")

    def seed_demo(self):
        """Dados de demonstração (somente se ainda não houver clientes)."""
        if self._one("SELECT COUNT(*) AS n FROM clients")["n"]:
            return False
        today = date.today()
        ana = self.create_client("Ana Beatriz Souza", "(11) 98765-4321", "ana@email.com")
        marcos = self.create_client("Marcos Silva", "(11) 97654-3210", "marcos@email.com")
        juliana = self.create_client("Juliana Costa", "(11) 96543-2109", "ju@email.com")
        v_ana = self.create_vehicle(ana, "BRA2E19", "Toyota", "Corolla", 2021, "Prata", 48200)
        v_marcos = self.create_vehicle(marcos, "ABC-1234", "Volkswagen", "Gol", 2018,
                                       "Branco", 91300)
        v_ju = self.create_vehicle(juliana, "XYZ9K87", "Honda", "Civic", 2020, "Preto", 35600)
        services = {s["name"]: s for s in self.list_services()}
        oil = services["Troca de óleo e filtro"]
        brake = services["Troca de pastilhas de freio"]
        align = services["Alinhamento e balanceamento"]
        part = self.create_part("Pastilha de freio dianteira", "PF-101", 8990, 14990, 8, 2)
        self.create_part("Filtro de óleo", "FO-55", 1990, 3990, 20, 5)
        self.create_appointment(ana, v_ana, oil["id"], today.isoformat(), "09:00", 45, "Carlos")
        self.create_appointment(marcos, v_marcos, align["id"],
                                (today + timedelta(days=1)).isoformat(), "10:30", 60, "Carlos")
        self.create_appointment(juliana, v_ju, brake["id"],
                                (today + timedelta(days=2)).isoformat(), "14:00", 60, "Rafael")
        os1 = self.create_service_order(marcos, v_marcos, mechanic="Carlos",
                                        problem="Ruído ao frear", km=91300)
        self.add_os_item(os1, "servico", brake["id"], brake["name"], 1, brake["price_cents"])
        self.add_os_item(os1, "peca", part, "Pastilha de freio dianteira", 1, 14990)
        self.move_service_order(os1, "em_execucao")
        os2 = self.create_service_order(ana, v_ana, mechanic="Rafael",
                                        problem="Revisão programada", km=48200)
        self.add_os_item(os2, "servico", oil["id"], oil["name"], 1, oil["price_cents"])
        quote = self.create_quote(juliana, v_ju, notes="Cliente pediu orçamento do freio")
        self.add_quote_item(quote, brake["name"], 1, brake["price_cents"], brake["id"])
        self.update_quote(quote, status="enviado")
        return True
