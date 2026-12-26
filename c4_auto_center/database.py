"""Camada de dados do C4 Auto Center (SQLite, somente biblioteca padrão).

Toda a regra de negócio fica aqui, separada da interface (app.py), para poder
ser testada sem GUI. Valores monetários são guardados em centavos (inteiros).
"""
from __future__ import annotations

import base64
import json
import contextlib
import hashlib
import hmac
import math
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import unicodedata
from urllib.parse import quote as _url_quote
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

class RestoreAuditPendingError(ValidationError):
    """Banco restaurado, mas trilha/âncora de auditoria pendentes (3R3).

    Os dados restaurados e a cópia de segurança anterior foram
    preservados; o que não se confirma é a integridade da trilha.
    ``safety_path`` é a cópia de segurança da base anterior.
    """

    def __init__(self, message, safety_path=None):
        super().__init__(message)
        self.safety_path = safety_path


# Versão controlada do schema (Fase 4). Banco legado tem
# user_version=0 e é migrado na abertura, com backup prévio; banco de
# versão futura é recusado em vez de aberto e danificado.
SCHEMA_VERSION = 1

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
    stock REAL NOT NULL DEFAULT 0, min_stock REAL NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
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
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    receivable_id INTEGER NOT NULL REFERENCES receivables(id),
    amount_cents INTEGER NOT NULL,
    payment_method TEXT DEFAULT '',
    paid_at TEXT NOT NULL,
    reversed_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS stock_movements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    part_id INTEGER NOT NULL REFERENCES parts(id),
    delta REAL NOT NULL,
    balance_after REAL NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    os_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER,
    action TEXT NOT NULL,
    entity TEXT NOT NULL DEFAULT '',
    entity_id INTEGER,
    detail TEXT DEFAULT '',
    prev_hash TEXT NOT NULL DEFAULT '',
    entry_hash TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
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
    last_login_at TEXT,
    failed_login_count INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    password_changed_at TEXT,
    session_version INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""


# Estrutura obrigatória de um backup restaurável (C1): tabela ->
# {coluna: tipo declarado}. A tabela users é opcional na leitura porque
# backups anteriores à v0.6.0 não a têm; nesse caso ela é criada na
# restauração e o sistema pede a criação do administrador, como já
# acontecia. Se users existir, precisa estar completa.
_BACKUP_SCHEMA = {
    "settings": {"key": "TEXT", "value": "TEXT"},
    "clients": {"id": "INTEGER", "name": "TEXT", "phone": "TEXT",
                "email": "TEXT", "document": "TEXT", "address": "TEXT",
                "notes": "TEXT", "created_at": "TEXT"},
    "vehicles": {"id": "INTEGER", "client_id": "INTEGER", "plate": "TEXT",
                 "brand": "TEXT", "model": "TEXT", "year": "INTEGER",
                 "color": "TEXT", "km": "INTEGER"},
    "services": {"id": "INTEGER", "name": "TEXT", "category": "TEXT",
                 "price_cents": "INTEGER", "duration_min": "INTEGER",
                 "description": "TEXT", "active": "INTEGER"},
    "parts": {"id": "INTEGER", "name": "TEXT", "code": "TEXT",
              "cost_cents": "INTEGER", "sale_cents": "INTEGER",
              "stock": "REAL", "min_stock": "REAL", "active": "INTEGER"},
    "appointments": {"id": "INTEGER", "client_id": "INTEGER",
                     "vehicle_id": "INTEGER", "service_id": "INTEGER",
                     "date": "TEXT", "time": "TEXT",
                     "duration_min": "INTEGER", "responsible": "TEXT",
                     "status": "TEXT", "notes": "TEXT",
                     "service_order_id": "INTEGER"},
    "quotes": {"id": "INTEGER", "client_id": "INTEGER",
               "vehicle_id": "INTEGER", "status": "TEXT",
               "valid_until": "TEXT", "discount_cents": "INTEGER",
               "notes": "TEXT", "created_at": "TEXT",
               "service_order_id": "INTEGER"},
    "quote_items": {"id": "INTEGER", "quote_id": "INTEGER",
                    "service_id": "INTEGER", "description": "TEXT",
                    "qty": "REAL", "unit_cents": "INTEGER"},
    "service_orders": {"id": "INTEGER", "client_id": "INTEGER",
                       "vehicle_id": "INTEGER", "status": "TEXT",
                       "opened_at": "TEXT", "delivered_at": "TEXT",
                       "km": "INTEGER", "mechanic": "TEXT",
                       "problem": "TEXT", "diagnosis": "TEXT",
                       "discount_cents": "INTEGER",
                       "appointment_id": "INTEGER", "quote_id": "INTEGER"},
    "os_items": {"id": "INTEGER", "os_id": "INTEGER", "kind": "TEXT",
                 "ref_id": "INTEGER", "description": "TEXT",
                 "qty": "REAL", "unit_cents": "INTEGER"},
    "receivables": {"id": "INTEGER", "os_id": "INTEGER",
                    "description": "TEXT", "amount_cents": "INTEGER",
                    "due_date": "TEXT", "paid_at": "TEXT",
                    "payment_method": "TEXT", "status": "TEXT"},
    "payments": {"id": "INTEGER", "receivable_id": "INTEGER",
                 "amount_cents": "INTEGER", "payment_method": "TEXT",
                 "paid_at": "TEXT", "reversed_at": "TEXT",
                 "created_at": "TEXT"},
    "stock_movements": {"id": "INTEGER", "part_id": "INTEGER",
                        "delta": "REAL", "balance_after": "REAL",
                        "reason": "TEXT", "os_id": "INTEGER",
                        "created_at": "TEXT"},
    "audit_log": {"id": "INTEGER", "actor_id": "INTEGER",
                  "action": "TEXT", "entity": "TEXT",
                  "entity_id": "INTEGER", "detail": "TEXT",
                  "prev_hash": "TEXT", "entry_hash": "TEXT",
                  "created_at": "TEXT"},
    "users": {"id": "INTEGER", "name": "TEXT", "username": "TEXT",
              "username_norm": "TEXT", "password_hash": "TEXT",
              "role": "TEXT", "active": "INTEGER", "created_at": "TEXT",
              "last_login_at": "TEXT",
              "failed_login_count": "INTEGER", "locked_until": "TEXT",
              "password_changed_at": "TEXT",
              "session_version": "INTEGER"},
    "sessions": {"token_hash": "TEXT", "user_id": "INTEGER",
                 "session_version": "INTEGER", "created_at": "TEXT",
                 "last_seen_at": "TEXT", "expires_at": "TEXT"},
}
_BACKUP_OPTIONAL_TABLES = {"users", "payments", "stock_movements",
                          "audit_log", "sessions"}
# Colunas acrescentadas por migrações aditivas: backup antigo sem elas
# continua restaurável e ganha os padrões na preparação da cópia.
_BACKUP_OPTIONAL_COLUMNS = {
    ("parts", "active"),
    ("audit_log", "prev_hash"), ("audit_log", "entry_hash"),
    ("users", "failed_login_count"), ("users", "locked_until"),
    ("users", "password_changed_at"), ("users", "session_version"),
}
# Chaves estrangeiras obrigatórias: tabela -> {(coluna, tabela_destino)}.
_BACKUP_FOREIGN_KEYS = {
    "vehicles": {("client_id", "clients")},
    "appointments": {("client_id", "clients"), ("vehicle_id", "vehicles"),
                     ("service_id", "services")},
    "quotes": {("client_id", "clients"), ("vehicle_id", "vehicles")},
    "quote_items": {("quote_id", "quotes"), ("service_id", "services")},
    "service_orders": {("client_id", "clients"),
                       ("vehicle_id", "vehicles")},
    "os_items": {("os_id", "service_orders")},
    "receivables": {("os_id", "service_orders")},
    "payments": {("receivable_id", "receivables")},
    "stock_movements": {("part_id", "parts")},
}
# Colunas que precisam de índice único (placa e usuário sem duplicar).
_BACKUP_UNIQUE_COLUMNS = {"vehicles": "plate", "users": "username_norm"}
# Backup legítimo tem user_version entre 0 (legado, pré-Fase 4) e
# SCHEMA_VERSION. Acima disso é banco de versão mais nova.
_BACKUP_USER_VERSION = 0

USER_ROLE_LABELS = {"admin": "Administrador", "usuario": "Usuário"}


def _normalize_text(value) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(c for c in text if not unicodedata.combining(c)
                   ).strip().casefold()


def format_qty(value) -> str:
    """Quantidade para exibição: 2.0 -> '2', 1.5 -> '1,5', 0.25 -> '0,25'."""
    qty = round(float(value or 0), 3)
    text = f"{qty:.3f}".rstrip("0").rstrip(".")
    return (text or "0").replace(".", ",")
# PBKDF2-HMAC-SHA256: iterações alinhadas à recomendação atual da OWASP
# para esse algoritmo. A senha nunca é guardada em texto puro: só o
# resultado com salt aleatório exclusivo de cada usuário.
PASSWORD_ITERATIONS = 600_000
PASSWORD_MIN_LENGTH = 10
PASSWORD_MAX_LENGTH = 128
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_MINUTES = 15
# Sessão autenticada (Fase 3R): inatividade e duração máxima pensadas
# para um turno de oficina, sem deixar acesso aberto indefinidamente.
SESSION_IDLE_MINUTES = 60
SESSION_MAX_HOURS = 12
_USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,30}$")
# Senhas óbvias recusadas na criação/redefinição (senhas antigas já
# cadastradas continuam entrando; a regra nova não tranca ninguém).
_COMMON_PASSWORDS = {
    "1234567890", "123456789a", "abcdefghij", "senha12345",
    "senha123456", "password123", "qwerty1234", "admin12345",
    "oficina123", "c4autocenter", "mudar12345", "trocar1234",
    "1111111111", "0000000000", "abc1234567", "1q2w3e4r5t",
}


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
        iterations = int(iterations)
        if not 100_000 <= iterations <= 2_000_000:
            return False
        salt = base64.b64decode(salt_b64, validate=True)
        expected = base64.b64decode(digest_b64, validate=True)
        if not 8 <= len(salt) <= 64 or len(expected) != 32:
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", str(password).encode("utf-8"), salt, iterations)
    except Exception:
        return False
    return hmac.compare_digest(candidate, expected)


# Hash fictício com o mesmo custo do real: usuário inexistente passa
# pela mesma verificação, sem denunciar existência pelo tempo (M5).
_DUMMY_PASSWORD_HASH = (
    "pbkdf2-sha256$600000$"
    "AAAAAAAAAAAAAAAAAAAAAA==$"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")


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
    def __init__(self, path: str | None = None, now_fn=None):
        self._now_fn = now_fn or datetime.now
        self._actor_id = None
        self._session_token_hash = None
        self._audit_anchor_dirty = False
        # Fase 3R2: âncora que deveria existir e sumiu, ou gravação
        # que falhou — nunca tratados como sucesso silencioso.
        self._audit_anchor_missing = False
        self._audit_anchor_error = None
        self._audit_anchor_expected = False
        self._tx_depth = 0
        self._tx_counter = 0
        self.path = path or default_db_path()
        if self.path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._prepare_schema_migration()
        try:
            self._init_schema()
        except BaseException as exc:
            # Migração que falha no meio não vira abertura "ok": a
            # conexão fecha, o erro sobe claro e a cópia pré-migração
            # (quando houve) fica preservada para recuperação.
            backup = getattr(self, "pre_migration_backup", None)
            try:
                self.conn.rollback()
            except sqlite3.Error:
                pass
            self.conn.close()
            if backup:
                raise ValidationError(
                    "A atualização da estrutura do banco não foi "
                    "concluída e o sistema não foi aberto. A cópia "
                    f"de segurança anterior à migração foi preservada "
                    f"em '{backup}'. Não apague esse arquivo; fale "
                    f"com o vendedor. Detalhe: {exc}") from exc
            raise

    def close(self):
        self.conn.close()

    def _commit(self):
        """Confirma a gravação, exceto dentro de operação composta.

        Dentro de _atomic(), quem confirma é a operação de fora, no
        final: um commit interno confirmaria gravações parciais e
        impediria o rollback se uma etapa seguinte falhasse (A1).
        """
        if self._tx_depth == 0:
            self.conn.commit()
            self._write_audit_anchor()

    @contextlib.contextmanager
    def _atomic(self):
        """Transação única e reentrante para operações compostas (A1).

        A operação de fora abre BEGIN IMMEDIATE e só confirma no fim;
        qualquer exceção desfaz tudo (rollback). Operações compostas
        chamadas por dentro usam SAVEPOINT: se a de dentro falhar, só
        ela é desfeita, e a de fora decide se continua ou aborta.
        """
        if self._tx_depth > 0:
            self._tx_counter += 1
            savepoint = f"c4_sp_{self._tx_counter}"
            self.conn.execute(f"SAVEPOINT {savepoint}")
            self._tx_depth += 1
            try:
                yield
            except BaseException:
                self.conn.execute(f"ROLLBACK TO {savepoint}")
                self.conn.execute(f"RELEASE {savepoint}")
                raise
            else:
                self.conn.execute(f"RELEASE {savepoint}")
            finally:
                self._tx_depth -= 1
            return
        if self.conn.in_transaction:
            # Transação esquecida por uma gravação simples que falhou no
            # meio: descartar, para ela não ser confirmada junto com a
            # operação composta seguinte.
            self.conn.rollback()
        self.conn.execute("BEGIN IMMEDIATE")
        self._tx_depth = 1
        try:
            yield
        except BaseException:
            self.conn.rollback()
            raise
        else:
            try:
                self.conn.commit()
            except BaseException:
                self.conn.rollback()
                raise
            self._write_audit_anchor()
        finally:
            self._tx_depth = 0

    def _prepare_schema_migration(self):
        """Backup antes de alteração estrutural (Fase 4).

        Banco existente com user_version menor que a atual ganha uma
        cópia de segurança datada ao lado (backups/) antes de qualquer
        migração; banco de versão futura é recusado sem ser tocado.
        """
        self.pre_migration_backup = None
        if self.path == ":memory:":
            return
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION or version < 0:
            self.conn.close()
            raise ValidationError(
                "Este banco é de uma versão mais nova do sistema "
                f"(schema {version}) e não pode ser aberto por esta "
                "versão sem risco de perda. Atualize o programa; "
                "nada foi alterado." if version > SCHEMA_VERSION else
                "Este banco tem uma versão de schema inválida "
                f"({version}) e não foi aberto nem alterado. "
                "Restaure um backup válido ou fale com o vendedor.")
        has_tables = self.conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table'"
        ).fetchone()[0]
        if version < SCHEMA_VERSION and has_tables:
            stamp = self._now_fn().strftime("%Y%m%d-%H%M%S")
            backup_dir = os.path.join(
                os.path.dirname(os.path.abspath(self.path)), "backups")
            try:
                os.makedirs(backup_dir, exist_ok=True)
                # Nome único: nunca sobrescrever uma cópia anterior.
                destination = os.path.join(
                    backup_dir,
                    f"c4-auto-center-antes-da-migracao-{stamp}.db")
                suffix = 2
                while os.path.exists(destination):
                    destination = os.path.join(
                        backup_dir,
                        f"c4-auto-center-antes-da-migracao-{stamp}"
                        f"-{suffix}.db")
                    suffix += 1
                dest = sqlite3.connect(destination)
                try:
                    self.conn.backup(dest)
                finally:
                    dest.close()
                # Integridade do backup conferida antes de migrar:
                # cópia que não confere não serve de rede de segurança.
                check = sqlite3.connect(
                    f"file:{destination}?mode=ro", uri=True)
                try:
                    integrity = check.execute(
                        "PRAGMA integrity_check").fetchone()[0]
                    backed_version = check.execute(
                        "PRAGMA user_version").fetchone()[0]
                finally:
                    check.close()
                if integrity != "ok" or backed_version != version:
                    raise OSError(
                        "a cópia de segurança não passou na "
                        f"verificação (integridade: {integrity})")
            except (OSError, sqlite3.Error) as exc:
                # Sem backup íntegro, nenhuma migração começa e o
                # banco original fica exatamente como estava.
                self.conn.close()
                raise ValidationError(
                    "Não foi possível criar e verificar a cópia de "
                    "segurança antes da atualização do banco, então "
                    "nenhuma migração foi feita e os dados não "
                    f"foram alterados. Detalhe: {exc}") from exc
            self.pre_migration_backup = destination

    def _init_schema(self):
        # Tabelas existentes ANTES do SCHEMA: banco da Fase 3R já tem
        # `sessions` (e deveria ter âncora); banco legado anterior à
        # âncora, não. É o que diferencia migração de âncora apagada.
        existing_tables = {row[0] for row in self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        self._audit_anchor_expected = "sessions" in existing_tables
        self.conn.executescript(SCHEMA)
        self._migrate()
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
        self._commit()
        self._init_audit_anchor()

    def _audit_anchor_marker(self) -> bool:
        row = self._one(
            "SELECT value FROM settings"
            " WHERE key='audit_anchor_initialized'")
        return bool(row and row["value"] == "1")

    def _set_audit_anchor_marker(self):
        # Chamado sempre fora de transação composta (após commit ou
        # na inicialização): confirma na hora para não deixar escrita
        # aberta travando backup/restauração.
        self.conn.execute(
            "INSERT OR REPLACE INTO settings (key, value)"
            " VALUES ('audit_anchor_initialized', '1')")
        self.conn.commit()

    def _audit_anchor_pending(self):
        """Pendência persistente da âncora (Fase 3R3) ou None.

        'restauracao': banco restaurado sem trilha/âncora confirmadas
        — só o procedimento administrativo autorizado resolve.
        'gravacao': gravação da âncora falhou após commit comum — a
        próxima gravação bem-sucedida resolve. Persistir a pendência
        faz a próxima abertura identificá-la em vez de apresentar a
        trilha como íntegra.
        """
        row = self._one(
            "SELECT value FROM settings"
            " WHERE key='audit_anchor_pending'")
        value = row["value"] if row else None
        return value if value in ("restauracao", "gravacao") else None

    def _set_audit_anchor_pending(self, value, commit=True):
        if value:
            self.conn.execute(
                "INSERT OR REPLACE INTO settings (key, value)"
                " VALUES ('audit_anchor_pending', ?)", (value,))
        else:
            self.conn.execute(
                "DELETE FROM settings"
                " WHERE key='audit_anchor_pending'")
        if commit:
            self.conn.commit()

    def _init_audit_anchor(self):
        """Migração da âncora sem encobrir adulteração (Fase 3R2).

        - Âncora presente: adota o marcador (banco 3R) sem tocá-la.
        - Âncora ilegível: registra falha, não sobrescreve.
        - Âncora ausente com marcador ou banco 3R: foi apagada —
          divergência registrada, NUNCA recriada automaticamente.
        - Âncora ausente em banco novo/legado: migração legítima,
          ancora a ponta atual se a cadeia conferir.
        """
        if not self._audit_anchor_path:
            return
        if self._audit_anchor_pending():
            # Pendência registrada (restauração ou gravação): não
            # recriar/regravar a âncora na abertura — isso encobriria
            # a divergência. A verificação reporta 'pendente' até o
            # procedimento administrativo autorizado resolver.
            self._audit_anchor_error = (
                "Há uma pendência registrada na âncora da trilha de "
                "auditoria (restauração ou gravação não confirmada). "
                "A trilha não é apresentada como íntegra; um "
                "administrador deve investigar e recuperar a âncora.")
            return
        state, _anchor = self._audit_anchor_state()
        if state == "confere_arquivo":
            if not self._audit_anchor_marker():
                self._set_audit_anchor_marker()
            return
        if state == "invalida":
            self._audit_anchor_error = (
                "O arquivo da âncora da trilha de auditoria existe, "
                "mas está ilegível. Ele não foi sobrescrito; um "
                "administrador deve investigar e recuperar a âncora.")
            return
        # ausente
        if self._audit_anchor_marker() or self._audit_anchor_expected:
            self._audit_anchor_missing = True
            return
        if self.verify_audit_log()["chain_ok"]:
            # Migração legítima: falha de gravação aqui é erro claro,
            # não sucesso silencioso.
            self._write_audit_anchor(force=True, raise_on_error=True)
        else:
            self._audit_anchor_error = (
                "A cadeia da trilha de auditoria não confere e a "
                "âncora não foi criada sobre registros divergentes.")

    def _migrate(self):
        """Migrações aditivas e idempotentes (Fase 2), sem apagar dados.

        Banco antigo ganha a coluna parts.active e as tabelas novas
        (criadas pelo SCHEMA); contas já pagas ganham o lançamento de
        pagamento equivalente, para o saldo derivado fechar com o
        histórico. Nada é removido nem reescrito.
        """
        columns = {row[1] for row in
                   self.conn.execute("PRAGMA table_info(parts)")}
        if "active" not in columns:
            self.conn.execute(
                "ALTER TABLE parts ADD COLUMN active"
                " INTEGER NOT NULL DEFAULT 1")
        # Fase 3: bloqueio de login/sessão e cadeia de auditoria.
        user_columns = {row[1] for row in
                        self.conn.execute("PRAGMA table_info(users)")}
        for column, declaration in (
                ("failed_login_count", "INTEGER NOT NULL DEFAULT 0"),
                ("locked_until", "TEXT"),
                ("password_changed_at", "TEXT"),
                ("session_version", "INTEGER NOT NULL DEFAULT 1")):
            if column not in user_columns:
                self.conn.execute(
                    f"ALTER TABLE users ADD COLUMN {column} {declaration}")
        audit_columns = {row[1] for row in
                         self.conn.execute("PRAGMA table_info(audit_log)")}
        for column in ("prev_hash", "entry_hash"):
            if column not in audit_columns:
                self.conn.execute(
                    f"ALTER TABLE audit_log ADD COLUMN {column}"
                    " TEXT NOT NULL DEFAULT ''")
        self._backfill_audit_chain()
        # Backfill: conta paga legada sem lançamento vira um pagamento.
        self.conn.execute(
            "INSERT INTO payments (receivable_id, amount_cents,"
            " payment_method, paid_at)"
            " SELECT r.id, r.amount_cents, r.payment_method,"
            " COALESCE(r.paid_at, date('now')) FROM receivables r"
            " WHERE r.status='pago' AND NOT EXISTS"
            " (SELECT 1 FROM payments p WHERE p.receivable_id=r.id)")
        # Uma cobrança por OS: índice único parcial, só se a base
        # legada não tiver duplicidade que o impeça.
        dup = self.conn.execute(
            "SELECT COUNT(*) FROM (SELECT os_id FROM receivables"
            " WHERE os_id IS NOT NULL GROUP BY os_id"
            " HAVING COUNT(*) > 1)").fetchone()[0]
        if not dup:
            self.conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS"
                " idx_receivables_os_unique ON receivables(os_id)"
                " WHERE os_id IS NOT NULL")
        self.conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        self._commit()

    # ---------- sessão autenticada e permissões (A8 + Fase 3R) ----------
    @staticmethod
    def _hash_session_token(token) -> str:
        return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()

    def _fmt_dt(self, value):
        return value.strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _parse_dt(value):
        try:
            return datetime.fromisoformat(str(value))
        except (TypeError, ValueError):
            return None

    def _start_session(self, user_id, session_version=1):
        """Emite token de sessão; só o hash fica gravado no banco."""
        now = self._now_fn()
        token = secrets.token_urlsafe(32)
        token_hash = self._hash_session_token(token)
        self.conn.execute(
            "DELETE FROM sessions WHERE expires_at <= ?",
            (self._fmt_dt(now),))
        self.conn.execute(
            "INSERT INTO sessions (token_hash, user_id, session_version,"
            " created_at, last_seen_at, expires_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (token_hash, user_id, int(session_version or 1),
             self._fmt_dt(now), self._fmt_dt(now),
             self._fmt_dt(now + timedelta(hours=SESSION_MAX_HOURS))))
        self._session_token_hash = token_hash
        self._actor_id = user_id
        return token

    def set_session(self, token):
        """Adota um token emitido no login, se ele ainda for válido."""
        self._session_token_hash = (
            self._hash_session_token(token) if token else None)
        user = self._current_session_user()
        self._actor_id = user["id"] if user else None
        return user

    def clear_session(self, revoke=True):
        """Logout: revoga a sessão no banco e limpa o ator."""
        if revoke and self._session_token_hash:
            try:
                self.conn.execute(
                    "DELETE FROM sessions WHERE token_hash=?",
                    (self._session_token_hash,))
                self._commit()
            except sqlite3.Error:
                pass
        self._session_token_hash = None
        self._actor_id = None

    def logout(self):
        actor_id = self._actor_id
        if actor_id is not None:
            try:
                self._audit("logout", "users", actor_id,
                            actor_id=actor_id)
            except sqlite3.Error:
                pass
        self.clear_session(revoke=True)

    def set_actor(self, user_id):
        """Compatibilidade sem poder de autenticação (Fase 3R).

        Informar um id NÃO autentica ninguém: sem token de sessão
        emitido no login, nenhuma operação administrativa é liberada.
        ``set_actor(None)`` encerra a sessão atual (logout/troca).
        """
        if user_id is None:
            self.clear_session(revoke=True)
        # id informado é ignorado de propósito: ator é quem a sessão
        # autenticada diz ser, nunca quem o chamador declara.

    @property
    def actor_id(self):
        user = self._current_session_user(touch=False)
        return user["id"] if user else None

    def _current_session_user(self, touch=True):
        """Usuário da sessão atual, revalidado contra o banco.

        Expira por inatividade (60 min) e duração máxima (12 h);
        desativação, exclusão, troca de senha/perfil (session_version)
        invalidam. Uso normal renova o último uso.
        """
        if not self._session_token_hash:
            self._actor_id = None
            return None
        row = self._one(
            "SELECT s.*, u.active AS user_active, u.role AS user_role,"
            " u.session_version AS user_session_version"
            " FROM sessions s JOIN users u ON u.id = s.user_id"
            " WHERE s.token_hash=?", (self._session_token_hash,))
        now = self._now_fn()
        valid = bool(row) and bool(row["user_active"]) and int(
            row["session_version"] or 1) == int(
            row["user_session_version"] or 1)
        if valid:
            created = self._parse_dt(row["created_at"])
            last_seen = self._parse_dt(row["last_seen_at"])
            expires = self._parse_dt(row["expires_at"])
            valid = bool(created and last_seen and expires) and \
                now <= expires and \
                now <= created + timedelta(hours=SESSION_MAX_HOURS) and \
                now - last_seen <= timedelta(
                    minutes=SESSION_IDLE_MINUTES)
        if not valid:
            try:
                self.conn.execute(
                    "DELETE FROM sessions WHERE token_hash=?",
                    (self._session_token_hash,))
                if self._tx_depth == 0:
                    self.conn.commit()
            except sqlite3.Error:
                pass
            self._session_token_hash = None
            self._actor_id = None
            return None
        if touch and now - self._parse_dt(row["last_seen_at"]) >= \
                timedelta(seconds=60):
            try:
                self.conn.execute(
                    "UPDATE sessions SET last_seen_at=?"
                    " WHERE token_hash=?",
                    (self._fmt_dt(now), self._session_token_hash))
                if self._tx_depth == 0:
                    self.conn.commit()
            except sqlite3.Error:
                pass
        self._actor_id = row["user_id"]
        return self.get_user(row["user_id"])

    def validate_current_session(self):
        """Revalida a sessão aberta (interface, a cada navegação)."""
        return self._current_session_user()

    def _require_admin_actor(self, action="esta operação"):
        """Operação restrita: sessão autenticada de administrador.

        Enquanto não há usuários (primeira abertura, demonstração,
        banco anterior ao login) não há quem conferir e a operação
        segue; havendo usuários, sem sessão válida de administrador
        ativo a operação é recusada aqui, na camada de dados —
        declarar um id de administrador não basta (Fase 3R).
        """
        if not self.has_users():
            return None
        actor = self._current_session_user()
        if not actor or not actor["active"] or actor["role"] != "admin":
            raise ValidationError(
                f"Somente um administrador pode executar {action}. "
                "Entre com um usuário administrador do sistema.")
        return actor

    # ---------- trilha de auditoria encadeada (LGPD) ----------
    @staticmethod
    def _sanitize_audit_detail(detail) -> str:
        """Detalhe de trilha sem senha/token/código nem contato pessoal."""
        text = re.sub(r"[\x00-\x1f\x7f]+", " ", str(detail or ""))
        text = re.sub(
            r"(?i)\b(senha|password|token|chave(?:\s+privada)?|"
            r"c[oó]digo(?:\s+de\s+ativa[cç][aã]o)?|segredo)"
            r"\s*[:=]?\s*\S+",
            r"\1=[mascarado]", text)
        text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[e-mail mascarado]",
                      text)
        text = re.sub(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b",
                      "[documento mascarado]", text)
        text = re.sub(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b",
                      "[documento mascarado]", text)
        text = re.sub(r"(?<!\d)(?:\+?55\s*)?\(?\d{2}\)?\s*"
                      r"9?\d{4}[- ]\d{4}(?!\d)",
                      "[telefone mascarado]", text)
        return " ".join(text.split())[:500]

    @staticmethod
    def _audit_entry_hash(prev_hash, actor_id, action, entity,
                          entity_id, detail, created_at) -> str:
        canonical = "\x1f".join([
            prev_hash or "", "" if actor_id is None else str(actor_id),
            str(action or ""), str(entity or ""),
            "" if entity_id is None else str(entity_id),
            str(detail or ""), str(created_at or "")])
        return hashlib.sha256(
            ("C4AutoCenter-auditoria-v1\x1f" + canonical).encode("utf-8")
        ).hexdigest()

    def _backfill_audit_chain(self):
        """Encadeia registros antigos (migração aditiva, idempotente)."""
        rows = self.conn.execute(
            "SELECT id, actor_id, action, entity, entity_id, detail,"
            " prev_hash, entry_hash, created_at FROM audit_log"
            " ORDER BY id").fetchall()
        prev_hash = ""
        for row in rows:
            if row[7]:
                prev_hash = row[7]
                continue
            entry_hash = self._audit_entry_hash(
                prev_hash, row[1], row[2], row[3], row[4], row[5], row[8])
            self.conn.execute(
                "UPDATE audit_log SET prev_hash=?, entry_hash=?"
                " WHERE id=?", (prev_hash, entry_hash, row[0]))
            prev_hash = entry_hash

    def _audit(self, action, entity="", entity_id=None, detail="",
               actor_id=None):
        """Registra operação relevante com usuário e elo da cadeia.

        Nunca recebe senha/token: o detalhe é sanitizado e truncado.
        Quem chama confirma na mesma transação da operação auditada.
        """
        detail = self._sanitize_audit_detail(detail)
        actor = self.actor_id if actor_id is None else actor_id
        created_at = self._now_fn().strftime("%Y-%m-%d %H:%M:%S")
        last = self.conn.execute(
            "SELECT entry_hash FROM audit_log ORDER BY id DESC"
            " LIMIT 1").fetchone()
        prev_hash = last[0] if last else ""
        entry_hash = self._audit_entry_hash(
            prev_hash, actor, action, entity, entity_id, detail,
            created_at)
        self.conn.execute(
            "INSERT INTO audit_log (actor_id, action, entity,"
            " entity_id, detail, prev_hash, entry_hash, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (actor, action, entity, entity_id, detail, prev_hash,
             entry_hash, created_at))
        self._audit_anchor_dirty = True
        return entry_hash

    def audit_log_entries(self, limit=200):
        """Registros recentes da trilha (somente administrador)."""
        self._require_admin_actor("consultar a trilha de auditoria")
        return self._rows(
            "SELECT a.*, u.name AS actor_name, u.username AS"
            " actor_username FROM audit_log a"
            " LEFT JOIN users u ON u.id = a.actor_id"
            " ORDER BY a.id DESC LIMIT ?", (int(limit),))

    # Âncora externa da trilha (Fase 3R): arquivo ao lado do banco
    # com a ponta da cadeia. Hashes encadeados sozinhos detectam
    # edição pontual, mas quem tem escrita no banco pode reconstruir
    # a cadeia; a âncora faz essa reconstrução divergir. Quem escreve
    # no banco E na âncora ainda pode reconstruir os dois — a âncora
    # não é assinatura e não é apresentada como tal.
    @property
    def _audit_anchor_path(self):
        if self.path == ":memory:":
            return None
        return os.path.abspath(self.path) + ".audit-anchor.json"

    def _audit_head(self):
        row = self.conn.execute(
            "SELECT COUNT(*), COALESCE(MAX(id), 0) FROM audit_log"
        ).fetchone()
        last = self.conn.execute(
            "SELECT entry_hash FROM audit_log ORDER BY id DESC"
            " LIMIT 1").fetchone()
        return {"entries": int(row[0]), "last_id": int(row[1]),
                "head_hash": last[0] if last else ""}

    def _write_audit_anchor(self, force=False, raise_on_error=False):
        """Grava a âncora; falha nunca é sucesso silencioso (3R2).

        Com raise_on_error (migração, restauração, recuperação) a
        falha sobe como erro claro. Após commit comum ela fica
        registrada em ``_audit_anchor_error`` com a pendência mantida
        para nova tentativa no próximo commit, e verify_audit_log()
        reporta ``erro_gravacao`` com ok=False enquanto persistir.
        """
        path = self._audit_anchor_path
        if not path or not (force or self._audit_anchor_dirty):
            return True
        if self._audit_anchor_missing and not force:
            # Âncora apagada não é recriada por commit comum: isso
            # encobriria a divergência. Só recuperação administrativa
            # registrada (force) a regrava.
            return False
        if not force and self._audit_anchor_pending() == "restauracao":
            # Pendência de restauração: commit comum não regrava a
            # âncora por cima. Só a restauração completa ou a
            # recuperação administrativa autorizada (force) resolvem.
            self._audit_anchor_error = (
                "A âncora da trilha de auditoria está pendente após "
                "uma restauração não confirmada. A trilha não é "
                "apresentada como íntegra; um administrador deve "
                "investigar e recuperar a âncora.")
            return False
        if not force:
            # Âncora apagada ou ilegível durante o uso também não é
            # recriada/sobrescrita pelo próximo commit comum.
            state, _anchor = self._audit_anchor_state()
            if state == "ausente" and (
                    self._audit_anchor_marker()
                    or self._audit_anchor_expected):
                self._audit_anchor_missing = True
                return False
            if state == "invalida":
                self._audit_anchor_error = (
                    "O arquivo da âncora da trilha de auditoria "
                    "existe, mas está ilegível. Ele não foi "
                    "sobrescrito; um administrador deve investigar "
                    "e recuperar a âncora.")
                return False
        try:
            head = self._audit_head()
            head["updated_at"] = self._fmt_dt(self._now_fn())
            tmp_path = path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as handle:
                json.dump(head, handle, ensure_ascii=False)
            # shutil.move (rename na mesma pasta): não usa os.replace,
            # reservado à troca atômica do banco na restauração.
            shutil.move(tmp_path, path)
        except Exception as exc:
            self._audit_anchor_error = (
                "Não foi possível gravar a âncora da trilha de "
                "auditoria ao lado do banco. Os registros foram "
                "preservados, mas a verificação da trilha fica em "
                "falha até a gravação dar certo (verifique espaço "
                "em disco e permissões da pasta).")
            # Persistir a pendência: a próxima abertura também não
            # apresenta a trilha como íntegra (Fase 3R3). Pendência
            # de restauração não é rebaixada para 'gravacao'.
            try:
                if self._audit_anchor_pending() != "restauracao":
                    self._set_audit_anchor_pending("gravacao")
            except Exception:
                pass
            if raise_on_error:
                raise ValidationError(self._audit_anchor_error) from exc
            return False
        self._audit_anchor_dirty = False
        self._audit_anchor_missing = False
        self._audit_anchor_error = None
        # Sucesso confirmado limpa a pendência persistente junto do
        # marcador, na mesma confirmação.
        self._set_audit_anchor_pending(None, commit=False)
        self._set_audit_anchor_marker()
        return True

    def _audit_anchor_state(self):
        """(estado, âncora): confere_arquivo | ausente | invalida |
        sem_ancora (banco em memória, âncora não se aplica)."""
        path = self._audit_anchor_path
        if not path:
            return "sem_ancora", None
        if not os.path.exists(path):
            return "ausente", None
        try:
            with open(path, encoding="utf-8") as handle:
                anchor = json.load(handle)
        except Exception:
            return "invalida", None
        if not isinstance(anchor, dict):
            return "invalida", None
        return "confere_arquivo", anchor

    def _read_audit_anchor(self):
        return self._audit_anchor_state()[1]

    def recover_audit_anchor(self, reason: str) -> dict:
        """Recuperação legítima da âncora, rastreável (Fase 3R2).

        Somente administrador autenticado, com motivo obrigatório e
        cadeia interna íntegra. Registra a recuperação na própria
        trilha antes de regravar a âncora, sem apagar registro algum.
        Se a cadeia estiver quebrada, recusa: investigar/restaurar
        backup em vez de ancorar registros divergentes.
        """
        self._require_admin_actor("recuperar a âncora de auditoria")
        reason = str(reason or "").strip()
        if not reason:
            raise ValidationError(
                "Informe o motivo da recuperação da âncora da "
                "trilha de auditoria (ex.: arquivo apagado por "
                "engano na limpeza da pasta).")
        result = self.verify_audit_log()
        if not result["chain_ok"]:
            raise ValidationError(
                "A cadeia da trilha de auditoria não confere; a "
                "âncora não será regravada sobre registros "
                "divergentes. Investigue ou restaure um backup.")
        self._audit("recuperar_ancora_auditoria", "audit_log", None,
                    f"âncora recuperada pelo administrador: {reason}")
        self._commit()
        # Se a gravação falhar, o registro da tentativa permanece na
        # trilha e o erro sobe claro; nada é dado como recuperado.
        self._write_audit_anchor(force=True, raise_on_error=True)
        return self.verify_audit_log()

    @staticmethod
    def _anchor_matches_prefix(anchor, rows) -> bool:
        try:
            entries = int(anchor.get("entries"))
            last_id = int(anchor.get("last_id"))
        except (TypeError, ValueError):
            return False
        if entries < 0 or entries > len(rows):
            return False
        if entries == 0:
            return last_id == 0 and not anchor.get("head_hash")
        checkpoint = rows[entries - 1]
        return (checkpoint["id"] == last_id
                and str(anchor.get("head_hash") or "")
                == str(checkpoint["entry_hash"] or ""))

    def verify_audit_log(self) -> dict:
        """Confere cadeia interna e âncora externa da trilha.

        - Alteração acidental/pontual: quebra a cadeia (chain_ok).
        - Reconstrução deliberada só no banco: cadeia fecha, mas a
          ponta diverge da âncora externa (anchor_status='diverge').
        - Âncora apagada, ilegível ou com gravação pendente:
          'ausente'/'invalida'/'erro_gravacao', sempre ok=False
          (Fase 3R2). 'sem_ancora' só vale para banco em memória.
        - Quem escreve no banco e na âncora pode reconstruir os dois;
          isso é limitação documentada, não garantia.
        """
        rows = self._rows("SELECT * FROM audit_log ORDER BY id")
        prev_hash = ""
        broken_id = None
        for row in rows:
            expected = self._audit_entry_hash(
                prev_hash, row["actor_id"], row["action"], row["entity"],
                row["entity_id"], row["detail"], row["created_at"])
            if (row.get("prev_hash") or "") != prev_hash or \
                    not hmac.compare_digest(
                        str(row.get("entry_hash") or ""), expected):
                broken_id = row["id"]
                break
            prev_hash = row["entry_hash"]
        chain_ok = broken_id is None
        state, anchor = self._audit_anchor_state()
        pending = self._audit_anchor_pending()
        if state == "sem_ancora":
            # Só banco em memória: âncora não se aplica.
            anchor_status = "sem_ancora"
        elif pending == "restauracao":
            # Pendência persistente de restauração (3R3): nunca
            # íntegra até o procedimento autorizado resolver, mesmo
            # que o arquivo da âncora pareça conferir.
            anchor_status = "pendente"
        elif pending == "gravacao":
            anchor_status = "erro_gravacao"
        elif self._audit_anchor_error:
            anchor_status = "erro_gravacao"
        elif state == "invalida":
            anchor_status = "invalida"
        elif state == "ausente":
            # Depois da inicialização a âncora sempre deveria existir
            # (migração legítima a cria): ausente é divergência, nunca
            # ok. Não é recriada aqui para não encobrir adulteração.
            anchor_status = "ausente"
        elif self._anchor_matches_prefix(anchor, rows):
            # Âncora é checkpoint: registros legítimos posteriores
            # encadeiam a partir dela; reconstruir/truncar o trecho
            # ancorado faz a ponta do checkpoint divergir.
            anchor_status = "confere"
        else:
            anchor_status = "diverge"
        return {"ok": chain_ok and anchor_status in (
                    "confere", "sem_ancora"),
                "chain_ok": chain_ok,
                "anchor_status": anchor_status,
                "anchor_pending": pending or "",
                "anchor_error": self._audit_anchor_error or "",
                "entries": len(rows), "broken_id": broken_id}

    def validate_session(self, user_id, session_version=None):
        """Compatibilidade: revalida usuário/versão (sem token).

        A prova de sessão é o token (validate_current_session); esta
        consulta apenas diz se o usuário continua ativo na mesma
        versão, como nas Fases 2/3.
        """
        if user_id is None:
            return None
        row = self._one("SELECT * FROM users WHERE id=?", (user_id,))
        if not row or not row["active"]:
            return None
        if session_version is not None and int(
                row.get("session_version") or 1) != int(session_version):
            return None
        return self._public_user(row)

    @staticmethod
    def _qty(value, field="Quantidade"):
        """Quantidade fracionada normalizada (3 casas, A2)."""
        try:
            qty = float(value)
        except (TypeError, ValueError):
            raise ValidationError(
                f"{field}: lance um número maior que zero, "
                "ex.: 1 ou 0,5.", field="qty")
        if not math.isfinite(qty) or qty <= 0 or qty > 1_000_000:
            raise ValidationError(
                f"{field}: deve ser maior que zero, ex.: 1 ou 0,5.",
                field="qty")
        qty = round(qty, 3)
        if qty <= 0:
            raise ValidationError(
                f"{field}: quantidade pequena demais; o mínimo "
                "registrado é 0,001.", field="qty")
        return qty

    @staticmethod
    def _stock_value(value, field):
        try:
            qty = float(value or 0)
        except (TypeError, ValueError):
            raise ValidationError(
                f"{field}: lance um número maior ou igual a zero, "
                "ex.: 10 ou 2,5.", field="stock")
        if not math.isfinite(qty) or qty < 0 or qty > 1_000_000:
            raise ValidationError(
                f"{field}: não pode ser negativo. Lance 0 ou um "
                "número, ex.: 10 ou 2,5.", field="stock")
        return round(qty, 3)

    @staticmethod
    def _unit_cents(value):
        cents = int(value or 0)
        if cents < 0:
            raise ValidationError(
                "Valor unitário: não pode ser negativo. Lance 0 ou "
                "um valor em reais, ex.: 49,90.", field="price")
        return cents

    def _move_stock(self, part_id, delta, reason, os_id=None):
        """Ajusta o saldo fracionado e registra a movimentação (A2)."""
        part = self.get_part(part_id)
        if not part:
            raise ValidationError("Peça não encontrada.")
        delta = round(float(delta), 3)
        balance = round(float(part["stock"] or 0) + delta, 3)
        if balance < 0:
            raise ValidationError(
                f"Estoque insuficiente de '{part['name']}': "
                f"{format_qty(part['stock'])} unidade(s) disponível(is).")
        self.conn.execute(
            "UPDATE parts SET stock=? WHERE id=?", (balance, part_id))
        self.conn.execute(
            "INSERT INTO stock_movements (part_id, delta,"
            " balance_after, reason, os_id) VALUES (?, ?, ?, ?, ?)",
            (part_id, delta, balance, reason, os_id))
        return balance

    def stock_movements(self, part_id=None):
        sql = ("SELECT m.*, p.name AS part_name FROM stock_movements m"
               " JOIN parts p ON p.id = m.part_id")
        params = []
        if part_id:
            sql += " WHERE m.part_id=?"
            params.append(part_id)
        return self._rows(sql + " ORDER BY m.id", params)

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
        if any(not str(k).startswith("license_") for k in values):
            self._require_admin_actor("alterar as configurações")
        for key, value in values.items():
            self.conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value or "")),
            )
        changed = [str(k) for k in values
                   if not str(k).startswith("license_")]
        if changed:
            self._audit("alterar_configuracoes", "settings", None,
                        "campos: " + ", ".join(sorted(changed)))
        self._commit()

    # ---------- usuários e acesso (login) ----------
    @staticmethod
    def _public_user(row):
        if not row:
            return None
        user = dict(row)
        user.pop("password_hash", None)
        user.pop("username_norm", None)
        user.pop("failed_login_count", None)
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
    def _validate_password(password, confirmation, username="",
                           name=""):
        """Política para senha nova (antigas continuam entrando)."""
        password = "" if password is None else str(password)
        confirmation = "" if confirmation is None else str(confirmation)
        if len(password) < PASSWORD_MIN_LENGTH:
            raise ValidationError(
                f"Senha: use pelo menos {PASSWORD_MIN_LENGTH} caracteres. "
                "Ex.: uma frase conhecida + números, como "
                "oficina-abre-7.", field="password")
        if len(password) > PASSWORD_MAX_LENGTH:
            raise ValidationError(
                f"Senha: use no máximo {PASSWORD_MAX_LENGTH} caracteres.",
                field="password")
        lowered = password.casefold()
        if lowered in _COMMON_PASSWORDS or len(set(password)) == 1:
            raise ValidationError(
                "Senha: essa é uma senha comum demais e fácil de "
                "adivinhar. Use uma frase conhecida só sua + números.",
                field="password")
        if username and lowered == str(username).casefold():
            raise ValidationError(
                "Senha: não pode ser igual ao nome de usuário.",
                field="password")
        if name and lowered == str(name).strip().casefold():
            raise ValidationError(
                "Senha: não pode ser igual ao nome da pessoa.",
                field="password")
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
        """Gerenciar usuários exige sessão autenticada do próprio ator.

        Informar o id de um administrador não prova nada (Fase 3R):
        o ator precisa ser o usuário da sessão emitida no login.
        """
        actor = self._current_session_user()
        if (not actor or actor["id"] != actor_id
                or not actor["active"] or actor["role"] != "admin"):
            raise ValidationError(
                "Somente um administrador ativo pode gerenciar usuários. "
                "Entre com um usuário administrador do sistema.")
        return actor

    def _revoke_user_sessions(self, user_id):
        self.conn.execute(
            "DELETE FROM sessions WHERE user_id=?", (user_id,))
        if self._actor_id == user_id:
            self._session_token_hash = None
            self._actor_id = None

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
        password = self._validate_password(password, confirmation, username, name)
        cur = self.conn.execute(
            "INSERT INTO users (name, username, username_norm, password_hash,"
            " role, active) VALUES (?, ?, ?, ?, 'admin', 1)",
            (name, username, username.casefold(), hash_password(password)))
        self._audit("criar_administrador", "users", cur.lastrowid,
                    actor_id=cur.lastrowid)
        token = self._start_session(cur.lastrowid, 1)
        self._commit()
        user = self.get_user(cur.lastrowid)
        user["session_token"] = token
        return user

    def authenticate(self, username, password):
        """Login com bloqueio temporário e sem enumeração (M5).

        Erro genérico para usuário inexistente/senha errada, com o
        mesmo custo de verificação nos dois casos. Cinco falhas
        consecutivas bloqueiam por 15 minutos (persistido); sucesso
        zera o contador. Tentativas vão para a trilha sem a senha.
        """
        username = str(username or "").strip()
        if not username:
            raise ValidationError("Informe o usuário.", field="username")
        if not password:
            raise ValidationError("Informe a senha.", field="password")
        now = self._now_fn()
        row = self._one(
            "SELECT * FROM users WHERE username_norm=?",
            (username.casefold(),))
        locked_until = None
        if row and row.get("locked_until"):
            try:
                locked_until = datetime.fromisoformat(row["locked_until"])
            except ValueError:
                locked_until = None
        stored_hash = row["password_hash"] if row else _DUMMY_PASSWORD_HASH
        password_ok = verify_password(password, stored_hash)
        if locked_until and locked_until > now:
            minutes = max(1, int(
                (locked_until - now).total_seconds() // 60) + 1)
            self._audit("login_bloqueado", "users", row["id"],
                        actor_id=row["id"])
            self._commit()
            raise ValidationError(
                "Muitas tentativas incorretas. Aguarde "
                f"{minutes} minuto(s) e tente de novo, ou peça a um "
                "administrador para redefinir a senha.",
                field="password")
        if not row or not password_ok:
            if row:
                failures = int(row.get("failed_login_count") or 0) + 1
                lock_until = None
                if failures >= LOGIN_MAX_FAILURES:
                    lock_until = now + timedelta(
                        minutes=LOGIN_LOCK_MINUTES)
                self.conn.execute(
                    "UPDATE users SET failed_login_count=?,"
                    " locked_until=? WHERE id=?",
                    (failures,
                     lock_until.strftime("%Y-%m-%d %H:%M:%S")
                     if lock_until else None, row["id"]))
                self._audit(
                    "login_bloqueado" if lock_until else "login_falhou",
                    "users", row["id"],
                    f"tentativas consecutivas: {failures}",
                    actor_id=row["id"])
                self._commit()
            raise ValidationError(
                "Usuário ou senha incorretos. Confira e tente de novo.",
                field="password")
        if not row["active"]:
            self._audit("login_usuario_desativado", "users", row["id"],
                        actor_id=row["id"])
            self._commit()
            raise ValidationError(
                "Este usuário está desativado. Peça a um administrador "
                "para reativar o acesso.", field="username")
        self.conn.execute(
            "UPDATE users SET last_login_at=?, failed_login_count=0,"
            " locked_until=NULL WHERE id=?",
            (now.strftime("%Y-%m-%d %H:%M:%S"), row["id"]))
        self._audit("login", "users", row["id"], actor_id=row["id"])
        token = self._start_session(
            row["id"], row.get("session_version") or 1)
        self._commit()
        user = self.get_user(row["id"])
        user["session_token"] = token
        return user

    def create_user(self, actor_id, name, username, password, confirmation,
                    role="usuario"):
        self._require_admin(actor_id)
        name, username, role = self._validate_user_fields(name, username, role)
        self._check_username_free(username)
        password = self._validate_password(
            password, confirmation, username, name)
        cur = self.conn.execute(
            "INSERT INTO users (name, username, username_norm, password_hash,"
            " role, active) VALUES (?, ?, ?, ?, ?, 1)",
            (name, username, username.casefold(), hash_password(password), role))
        self._audit("criar_usuario", "users", cur.lastrowid,
                    f"perfil: {role}", actor_id=actor_id)
        self._commit()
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
            "UPDATE users SET name=?, username=?, username_norm=?, role=?,"
            " session_version=session_version + ? WHERE id=?",
            (name, username, username.casefold(), role,
             1 if role != current["role"] else 0, user_id))
        if role != current["role"]:
            self._revoke_user_sessions(user_id)
        self._audit("alterar_usuario", "users", user_id,
                    f"perfil: {current['role']} -> {role}",
                    actor_id=actor_id)
        self._commit()
        return self.get_user(user_id)

    def reset_user_password(self, actor_id, user_id, password, confirmation):
        self._require_admin(actor_id)
        target = self._one("SELECT * FROM users WHERE id=?", (user_id,))
        if not target:
            raise ValidationError("Usuário não encontrado.")
        password = self._validate_password(
            password, confirmation, target["username"], target["name"])
        self.conn.execute(
            "UPDATE users SET password_hash=?, failed_login_count=0,"
            " locked_until=NULL, password_changed_at=?,"
            " session_version=session_version + 1 WHERE id=?",
            (hash_password(password),
             self._now_fn().strftime("%Y-%m-%d %H:%M:%S"), user_id))
        self._revoke_user_sessions(user_id)
        self._audit("redefinir_senha", "users", user_id,
                    actor_id=actor_id)
        self._commit()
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
            "UPDATE users SET active=?,"
            " session_version=session_version + 1 WHERE id=?",
            (1 if active else 0, user_id))
        self._revoke_user_sessions(user_id)
        self._audit("ativar_usuario" if active else "desativar_usuario",
                    "users", user_id, actor_id=actor_id)
        self._commit()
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
        self._revoke_user_sessions(user_id)
        self.conn.execute("DELETE FROM users WHERE id=?", (user_id,))
        self._audit("excluir_usuario", "users", user_id,
                    actor_id=actor_id)
        self._commit()

    # ---------- clientes e veículos ----------
    def create_client(self, name, phone="", email="", document="", address="", notes=""):
        name = self._require(name, "o nome do cliente")
        cur = self.conn.execute(
            "INSERT INTO clients (name, phone, email, document, address, notes)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (name, phone.strip(), email.strip(), document.strip(), address.strip(), notes.strip()),
        )
        self._commit()
        return cur.lastrowid

    def update_client(self, client_id, name, phone="", email="", document="", address="", notes=""):
        name = self._require(name, "o nome do cliente")
        self.conn.execute(
            "UPDATE clients SET name=?, phone=?, email=?, document=?, address=?, notes=?"
            " WHERE id=?",
            (name, phone.strip(), email.strip(), document.strip(), address.strip(),
             notes.strip(), client_id),
        )
        self._commit()

    def delete_client(self, client_id):
        """Exclui cliente e veículos atomicamente (tudo ou nada)."""
        with self._atomic():
            return self._delete_client(client_id)

    def _delete_client(self, client_id):
        self._require_admin_actor("excluir clientes")
        if not self.get_client(client_id):
            raise ValidationError("Cliente não encontrado.")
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
        self._audit("excluir_cliente", "clients", client_id)
        self._commit()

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
                "SELECT COALESCE(SUM(p.amount_cents), 0) AS total"
                " FROM payments p"
                " JOIN receivables r ON r.id = p.receivable_id"
                " JOIN service_orders o ON o.id = r.os_id"
                " WHERE o.client_id = ? AND p.reversed_at IS NULL",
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
        self._commit()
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
        self._commit()

    def delete_vehicle(self, vehicle_id):
        self._require_admin_actor("excluir veículos")
        if not self._one("SELECT id FROM vehicles WHERE id=?",
                         (vehicle_id,)):
            raise ValidationError("Veículo não encontrado.")
        used = self._one(
            "SELECT (SELECT COUNT(*) FROM service_orders WHERE vehicle_id=?) +"
            " (SELECT COUNT(*) FROM appointments WHERE vehicle_id=?) +"
            " (SELECT COUNT(*) FROM quotes WHERE vehicle_id=?) AS n",
            (vehicle_id, vehicle_id, vehicle_id),
        )["n"]
        if used:
            raise ValidationError(
                "Este veículo já tem agendamentos, orçamentos ou ordens "
                "de serviço e não pode ser excluído, para preservar o "
                "histórico."
            )
        self.conn.execute("DELETE FROM vehicles WHERE id=?", (vehicle_id,))
        self._audit("excluir_veiculo", "vehicles", vehicle_id)
        self._commit()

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

    # ---------- LGPD: exportação e anonimização ----------
    def export_client_data(self, client_id) -> dict:
        """Dados pessoais e histórico de um cliente (só administrador).

        Não inclui senhas, hashes, licença nem dados de outros clientes.
        O arquivo gerado contém dados pessoais: guardar com proteção.
        """
        self._require_admin_actor("exportar dados de cliente")
        client = self.get_client(client_id)
        if not client:
            raise ValidationError("Cliente não encontrado.")
        vehicles = self.list_vehicles(client_id)
        appointments = self._rows(
            "SELECT * FROM appointments WHERE client_id=? ORDER BY id",
            (client_id,))
        quotes = self._rows(
            "SELECT * FROM quotes WHERE client_id=? ORDER BY id",
            (client_id,))
        for quote in quotes:
            quote["items"] = self.quote_items(quote["id"])
            quote["total_cents"] = self.quote_total(quote["id"])
        orders = self._rows(
            "SELECT * FROM service_orders WHERE client_id=? ORDER BY id",
            (client_id,))
        for order in orders:
            order["items"] = self.os_items(order["id"])
            order["total_cents"] = self.os_total(order["id"])
        receivables = self._rows(
            "SELECT r.* FROM receivables r"
            " JOIN service_orders o ON o.id = r.os_id"
            " WHERE o.client_id=? ORDER BY r.id", (client_id,))
        for receivable in receivables:
            receivable["payments"] = self.list_payments(receivable["id"])
        self._audit("exportar_dados_cliente", "clients", client_id)
        self._commit()
        return {
            "exported_at": self._now_fn().isoformat(timespec="seconds"),
            "client": client,
            "vehicles": vehicles,
            "appointments": appointments,
            "quotes": quotes,
            "service_orders": orders,
            "receivables": receivables,
        }

    def anonymize_client(self, client_id):
        """Apaga dados pessoais mantendo o histórico financeiro (LGPD).

        Nome/contato/documento/endereço/observações e placas são
        removidos; datas, itens e valores permanecem para conciliação.
        Irreversível: exportar antes se houver necessidade legítima.
        """
        self._require_admin_actor("anonimizar cliente")
        if not self.get_client(client_id):
            raise ValidationError("Cliente não encontrado.")
        with self._atomic():
            self.conn.execute(
                "UPDATE clients SET name=?, phone='', email='',"
                " document='', address='', notes='' WHERE id=?",
                (f"Cliente anonimizado #{client_id}", client_id))
            for vehicle in self.list_vehicles(client_id):
                self.conn.execute(
                    "UPDATE vehicles SET plate=?, color='' WHERE id=?",
                    (f"ANON-{vehicle['id']}", vehicle["id"]))
            self.conn.execute(
                "UPDATE appointments SET notes='', responsible=''"
                " WHERE client_id=?", (client_id,))
            self.conn.execute(
                "UPDATE quotes SET notes='' WHERE client_id=?",
                (client_id,))
            self.conn.execute(
                "UPDATE service_orders SET problem='', diagnosis='',"
                " mechanic='' WHERE client_id=?", (client_id,))
            self._audit("anonimizar_cliente", "clients", client_id)
            self._commit()
        return self.get_client(client_id)

    # ---------- serviços e peças ----------
    def create_service(self, name, category="Geral", price_cents=0, duration_min=60, description=""):
        self._require_admin_actor("cadastrar serviços e preços")
        name = self._require(name, "o nome do serviço")
        if price_cents < 0:
            raise ValidationError("Preço: não pode ser negativo. Lance um valor em reais, ex.: 180,00.", field="price")
        cur = self.conn.execute(
            "INSERT INTO services (name, category, price_cents, duration_min, description)"
            " VALUES (?, ?, ?, ?, ?)",
            (name, category.strip() or "Geral", int(price_cents), int(duration_min or 60),
             description.strip()),
        )
        self._commit()
        return cur.lastrowid

    def update_service(self, service_id, name, category="Geral", price_cents=0,
                       duration_min=60, description=""):
        self._require_admin_actor("alterar serviços e preços")
        name = self._require(name, "o nome do serviço")
        if price_cents < 0:
            raise ValidationError("Preço: não pode ser negativo. Lance um valor em reais, ex.: 180,00.", field="price")
        self.conn.execute(
            "UPDATE services SET name=?, category=?, price_cents=?, duration_min=?,"
            " description=? WHERE id=?",
            (name, category.strip() or "Geral", int(price_cents), int(duration_min or 60),
             description.strip(), service_id),
        )
        self._commit()

    def delete_service(self, service_id):
        self._require_admin_actor("excluir serviços")
        self.conn.execute("UPDATE services SET active=0 WHERE id=?", (service_id,))
        self._audit("excluir_servico", "services", service_id)
        self._commit()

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
        self._require_admin_actor("cadastrar peças e estoque")
        name = self._require(name, "o nome da peça")
        if min(int(cost_cents or 0), int(sale_cents or 0)) < 0:
            raise ValidationError(
                "Preços não podem ser negativos. Confira custo e "
                "preço de venda.")
        stock = self._stock_value(stock, "Estoque atual")
        min_stock = self._stock_value(min_stock, "Estoque mínimo")
        with self._atomic():
            cur = self.conn.execute(
                "INSERT INTO parts (name, code, cost_cents, sale_cents,"
                " stock, min_stock) VALUES (?, ?, ?, ?, ?, ?)",
                (name, code.strip(), int(cost_cents), int(sale_cents),
                 stock, min_stock),
            )
            if stock:
                self.conn.execute(
                    "INSERT INTO stock_movements (part_id, delta,"
                    " balance_after, reason) VALUES (?, ?, ?, 'entrada')",
                    (cur.lastrowid, stock, stock))
            self._commit()
            return cur.lastrowid

    def update_part(self, part_id, name, code="", cost_cents=0, sale_cents=0, stock=0, min_stock=0):
        self._require_admin_actor("alterar peças e estoque")
        name = self._require(name, "o nome da peça")
        if min(int(cost_cents or 0), int(sale_cents or 0)) < 0:
            raise ValidationError(
                "Preços não podem ser negativos. Confira custo e "
                "preço de venda.")
        stock = self._stock_value(stock, "Estoque atual")
        min_stock = self._stock_value(min_stock, "Estoque mínimo")
        part = self.get_part(part_id)
        if not part:
            raise ValidationError("Peça não encontrada.")
        with self._atomic():
            self.conn.execute(
                "UPDATE parts SET name=?, code=?, cost_cents=?,"
                " sale_cents=?, stock=?, min_stock=? WHERE id=?",
                (name, code.strip(), int(cost_cents), int(sale_cents),
                 stock, min_stock, part_id),
            )
            delta = round(stock - float(part["stock"] or 0), 3)
            if delta:
                self.conn.execute(
                    "INSERT INTO stock_movements (part_id, delta,"
                    " balance_after, reason) VALUES (?, ?, ?, 'ajuste')",
                    (part_id, delta, stock))
            self._commit()

    def adjust_stock(self, part_id, delta, reason="entrada"):
        """Entrada/ajuste manual de estoque fracionado (admin)."""
        self._require_admin_actor("movimentar o estoque")
        try:
            delta = float(delta)
        except (TypeError, ValueError):
            raise ValidationError(
                "Quantidade: lance um número, ex.: 2,5 para entrada "
                "ou -1 para saída.", field="qty")
        if not math.isfinite(delta) or round(delta, 3) == 0:
            raise ValidationError(
                "Quantidade: lance um número diferente de zero, "
                "ex.: 2,5.", field="qty")
        with self._atomic():
            balance = self._move_stock(part_id, delta, reason or "ajuste")
            self._commit()
            return balance

    def delete_part(self, part_id):
        """Peça usada em OS é desativada; sem uso, é excluída."""
        self._require_admin_actor("excluir peças")
        if not self.get_part(part_id):
            raise ValidationError("Peça não encontrada.")
        used = self._one(
            "SELECT COUNT(*) AS n FROM os_items"
            " WHERE kind='peca' AND ref_id=?", (part_id,))["n"]
        if used:
            self.conn.execute(
                "UPDATE parts SET active=0 WHERE id=?", (part_id,))
        else:
            with self._atomic():
                self.conn.execute(
                    "DELETE FROM stock_movements WHERE part_id=?",
                    (part_id,))
                self.conn.execute(
                    "DELETE FROM parts WHERE id=?", (part_id,))
        self._audit("excluir_peca", "parts", part_id,
                    "desativada (com histórico)" if used else "excluída")
        self._commit()

    def list_parts(self, search="", include_inactive=False):
        sql = "SELECT * FROM parts WHERE 1=1"
        params = []
        if not include_inactive:
            sql += " AND COALESCE(active, 1) = 1"
        if search.strip():
            sql += " AND (name LIKE ? OR code LIKE ?)"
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
            "SELECT * FROM appointments WHERE date=?"
            " AND status IN ('agendado', 'checkin')", (date_iso,)
        )
        for other in others:
            if ignore_id and other["id"] == ignore_id:
                continue
            o_start = time_to_minutes(other["time"])
            o_end = o_start + int(other["duration_min"] or 60)
            if start >= o_end or o_start >= end:
                continue
            same_responsible = _normalize_text(other["responsible"]) == \
                _normalize_text(responsible) and bool(
                    _normalize_text(responsible))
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
        if service_id and not self.get_service(service_id):
            raise ValidationError(
                "Serviço: selecione um serviço da lista.",
                field="service")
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
        self._commit()
        return cur.lastrowid

    def cancel_appointment(self, appointment_id):
        appt = self._one(
            "SELECT * FROM appointments WHERE id=?", (appointment_id,))
        if not appt:
            raise ValidationError("Agendamento não encontrado.")
        if appt["status"] == "cancelado":
            return  # idempotente
        if appt["status"] != "agendado":
            raise ValidationError(
                "Este agendamento já fez check-in e não pode ser "
                "cancelado. Cancele a ordem de serviço, se for o caso.")
        self.conn.execute(
            "UPDATE appointments SET status='cancelado' WHERE id=?",
            (appointment_id,),
        )
        self._commit()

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
        """Check-in atômico: OS, item e agendamento, tudo ou nada."""
        with self._atomic():
            return self._checkin_appointment(appointment_id)

    def _checkin_appointment(self, appointment_id):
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
        self._commit()
        return os_id

    # ---------- ordens de serviço ----------
    def create_service_order(self, client_id, vehicle_id=None, mechanic="",
                             problem="", km=0, appointment_id=None,
                             quote_id=None, _validate_vehicle=True):
        with self._atomic():
            return self._create_service_order(
                client_id, vehicle_id, mechanic=mechanic, problem=problem,
                km=km, appointment_id=appointment_id, quote_id=quote_id,
                _validate_vehicle=_validate_vehicle)

    def _create_service_order(self, client_id, vehicle_id=None, mechanic="", problem="",
                             km=0, appointment_id=None, quote_id=None,
                             _validate_vehicle=True):
        if not self.get_client(client_id):
            raise ValidationError("Cliente: selecione um cliente da lista.", field="client")
        if _validate_vehicle:
            self._validate_vehicle_belongs_to_client(client_id, vehicle_id)
            if appointment_id and not self._one(
                    "SELECT id FROM appointments WHERE id=?",
                    (appointment_id,)):
                raise ValidationError("Agendamento não encontrado.")
            if quote_id and not self._one(
                    "SELECT id FROM quotes WHERE id=?", (quote_id,)):
                raise ValidationError("Orçamento não encontrado.")
        cur = self.conn.execute(
            "INSERT INTO service_orders (client_id, vehicle_id, mechanic, problem, km,"
            " appointment_id, quote_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (client_id, vehicle_id, mechanic.strip(), problem.strip(), int(km or 0),
             appointment_id, quote_id),
        )
        self._commit()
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
        if order["status"] in ("entregue", "cancelada"):
            raise ValidationError(
                "OS entregue/cancelada não pode ser alterada. "
                "Um administrador pode reabrir a OS com motivo "
                "registrado, se houver correção necessária.")
        if (discount_cents is not None
                and int(discount_cents) > int(round(self.os_subtotal(os_id)))):
            raise ValidationError(
                "Desconto (R$): maior que o subtotal da OS. "
                "Confira o valor lançado.", field="discount")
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
        self._commit()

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
        self._commit()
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

    def add_os_item(self, os_id, kind, ref_id, description, qty=1,
                    unit_cents=0):
        """Baixa de estoque e item da OS atomicamente (tudo ou nada)."""
        with self._atomic():
            return self._add_os_item(os_id, kind, ref_id, description,
                                     qty=qty, unit_cents=unit_cents)

    def _add_os_item(self, os_id, kind, ref_id, description, qty=1, unit_cents=0):
        order = self.get_service_order(os_id)
        if not order:
            raise ValidationError("Ordem de serviço não encontrada.")
        if order["status"] in ("entregue", "cancelada"):
            raise ValidationError("Não é possível alterar itens de OS entregue/cancelada.")
        description = self._require(description, "a descrição do item")
        qty = self._qty(qty)
        unit_cents = self._unit_cents(unit_cents)
        if kind == "peca" and ref_id:
            part = self.get_part(ref_id)
            if not part:
                raise ValidationError("Peça não encontrada.")
            self._move_stock(ref_id, -qty, "baixa_os", os_id=os_id)
        cur = self.conn.execute(
            "INSERT INTO os_items (os_id, kind, ref_id, description, qty, unit_cents)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (os_id, kind, ref_id, description, qty, unit_cents),
        )
        self._commit()
        return cur.lastrowid

    def remove_os_item(self, item_id):
        """Devolução ao estoque e remoção do item, tudo ou nada."""
        with self._atomic():
            return self._remove_os_item(item_id)

    def _remove_os_item(self, item_id):
        item = self._one("SELECT * FROM os_items WHERE id=?", (item_id,))
        if not item:
            return
        order = self.get_service_order(item["os_id"])
        if order and order["status"] in ("entregue", "cancelada"):
            raise ValidationError(
                "Não é possível remover itens de OS entregue/cancelada. "
                "Um administrador pode reabrir a OS com motivo "
                "registrado, se houver correção necessária.")
        if item["kind"] == "peca" and item["ref_id"] and self.get_part(
                item["ref_id"]):
            self._move_stock(item["ref_id"], float(item["qty"]),
                             "devolucao_os", os_id=item["os_id"])
        self.conn.execute("DELETE FROM os_items WHERE id=?", (item_id,))
        self._commit()

    def cancel_service_order(self, os_id, reason=""):
        """Cancela OS aberta devolvendo as peças ao estoque (admin)."""
        self._require_admin_actor("cancelar ordens de serviço")
        with self._atomic():
            order = self.get_service_order(os_id)
            if not order:
                raise ValidationError("Ordem de serviço não encontrada.")
            if order["status"] == "cancelada":
                return
            if order["status"] == "entregue":
                raise ValidationError(
                    "OS entregue não pode ser cancelada. Reabra a OS "
                    "com motivo registrado, se for o caso.")
            for item in self.os_items(os_id):
                if (item["kind"] == "peca" and item["ref_id"]
                        and self.get_part(item["ref_id"])):
                    self._move_stock(item["ref_id"], float(item["qty"]),
                                     "cancelamento_os", os_id=os_id)
            self.conn.execute(
                "UPDATE service_orders SET status='cancelada'"
                " WHERE id=?", (os_id,))
            self._audit("cancelar_os", "service_orders", os_id,
                        str(reason or ""))
            self._commit()

    def reopen_service_order(self, os_id, reason=""):
        """Reabre OS entregue (admin, motivo registrado em audit_log).

        A conta a receber em aberto é cancelada; se já houve
        pagamento, a reabertura é recusada até o estorno, para o
        histórico financeiro nunca divergir em silêncio (A3).
        """
        self._require_admin_actor("reabrir ordens de serviço")
        reason = self._require(reason, "o motivo da reabertura",
                               "reason")
        with self._atomic():
            order = self.get_service_order(os_id)
            if not order:
                raise ValidationError("Ordem de serviço não encontrada.")
            if order["status"] != "entregue":
                raise ValidationError(
                    "Só é possível reabrir uma OS entregue.")
            rec = self._one(
                "SELECT * FROM receivables WHERE os_id=?"
                " AND status != 'cancelado'", (os_id,))
            if rec:
                paid = self._paid_cents(rec["id"])
                if paid > 0:
                    raise ValidationError(
                        "Esta OS já tem pagamento registrado. Estorne "
                        "o pagamento antes de reabrir a OS.")
                self.conn.execute(
                    "UPDATE receivables SET status='cancelado'"
                    " WHERE id=?", (rec["id"],))
            self.conn.execute(
                "UPDATE service_orders SET status='pronto',"
                " delivered_at=NULL WHERE id=?", (os_id,))
            if order["appointment_id"]:
                self.conn.execute(
                    "UPDATE appointments SET status='checkin'"
                    " WHERE id=? AND status='concluido'",
                    (order["appointment_id"],))
            self._audit("reabrir_os", "service_orders", os_id, reason)
            self._commit()

    def deliver_service_order(self, os_id, due_days=0):
        """Entrega atômica: cobrança, status da OS e agendamento."""
        with self._atomic():
            return self._deliver_service_order(os_id, due_days=due_days)

    def _deliver_service_order(self, os_id, due_days=0):
        """Entrega a OS e gera a conta a receber com o total."""
        order = self.get_service_order(os_id)
        if not order:
            raise ValidationError("Ordem de serviço não encontrada.")
        if order["status"] == "entregue":
            existing = self._one(
                "SELECT id FROM receivables WHERE os_id=?"
                " AND status != 'cancelado'", (os_id,)
            )
            return existing["id"] if existing else None
        if order["status"] != "pronto":
            raise ValidationError(
                "Só é possível entregar uma OS em 'Pronto p/ retirada'."
                " Avance o cartão no kanban primeiro."
            )
        total = self.os_total(os_id)
        due = (date.today() + timedelta(days=int(due_days or 0))).isoformat()
        receivable_id = None
        if total > 0:
            # Reaproveita conta cancelada de reabertura anterior, para
            # nunca haver duas cobranças da mesma OS.
            cancelled = self._one(
                "SELECT id FROM receivables WHERE os_id=?"
                " AND status='cancelado'", (os_id,))
            if cancelled:
                self.conn.execute(
                    "UPDATE receivables SET description=?,"
                    " amount_cents=?, due_date=?, paid_at=NULL,"
                    " payment_method='', status='aberto' WHERE id=?",
                    (f"OS #{os_id} — {order['client_name']}", total, due,
                     cancelled["id"]))
                receivable_id = cancelled["id"]
            else:
                cur = self.conn.execute(
                    "INSERT INTO receivables (os_id, description,"
                    " amount_cents, due_date) VALUES (?, ?, ?, ?)",
                    (os_id, f"OS #{os_id} — {order['client_name']}",
                     total, due),
                )
                receivable_id = cur.lastrowid
        self.conn.execute(
            "UPDATE service_orders SET status='entregue', delivered_at=? WHERE id=?",
            (today_iso(), os_id),
        )
        if order["appointment_id"]:
            self.conn.execute(
                "UPDATE appointments SET status='concluido' WHERE id=?",
                (order["appointment_id"],),
            )
        self._commit()
        return receivable_id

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
        self._commit()
        return cur.lastrowid

    _QUOTE_OPEN = ("rascunho", "enviado")
    _QUOTE_TRANSITIONS = {
        "rascunho": {"rascunho", "enviado", "recusado", "vencido"},
        "enviado": {"enviado", "rascunho", "recusado", "vencido"},
    }

    def _require_quote_open(self, quote):
        if quote["status"] not in self._QUOTE_OPEN:
            raise ValidationError(
                "Orçamento aprovado/recusado/vencido não pode ser "
                "alterado. Um administrador pode reabrir um orçamento "
                "recusado/vencido com motivo registrado.")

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
        self._require_quote_open(quote)
        if status and status not in self._QUOTE_TRANSITIONS.get(
                quote["status"], set()):
            raise ValidationError(
                "Use o botão Aprovar para aprovar o orçamento; o "
                "status não pode ser alterado diretamente para "
                f"'{QUOTE_STATUS_LABELS[status]}'.")
        if discount_cents is not None:
            subtotal = self._one(
                "SELECT COALESCE(SUM(qty * unit_cents), 0) AS total"
                " FROM quote_items WHERE quote_id=?",
                (quote_id,))["total"]
            if int(discount_cents) > int(round(subtotal)):
                raise ValidationError(
                    "Desconto (R$): maior que o subtotal do orçamento. "
                    "Confira o valor lançado.", field="discount")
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
        self._commit()

    def delete_quote(self, quote_id):
        self._require_admin_actor("excluir orçamentos")
        quote = self.get_quote(quote_id)
        if not quote:
            raise ValidationError("Orçamento não encontrado.")
        if quote["service_order_id"] or quote["status"] == "aprovado":
            raise ValidationError(
                "Orçamento aprovado/convertido em OS não pode ser "
                "excluído, para preservar o histórico.")
        self.conn.execute("DELETE FROM quotes WHERE id=?", (quote_id,))
        self._audit("excluir_orcamento", "quotes", quote_id)
        self._commit()

    def reopen_quote(self, quote_id, reason=""):
        """Reabre orçamento recusado/vencido para rascunho (admin)."""
        self._require_admin_actor("reabrir orçamentos")
        reason = self._require(reason, "o motivo da reabertura",
                               "reason")
        quote = self.get_quote(quote_id)
        if not quote:
            raise ValidationError("Orçamento não encontrado.")
        if quote["status"] not in ("recusado", "vencido"):
            raise ValidationError(
                "Só é possível reabrir orçamento recusado ou vencido.")
        with self._atomic():
            self.conn.execute(
                "UPDATE quotes SET status='rascunho' WHERE id=?",
                (quote_id,))
            self._audit("reabrir_orcamento", "quotes", quote_id, reason)
            self._commit()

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
        quote = self.get_quote(quote_id)
        if not quote:
            raise ValidationError("Orçamento não encontrado.")
        self._require_quote_open(quote)
        description = self._require(description, "a descrição do item")
        qty = self._qty(qty)
        unit_cents = self._unit_cents(unit_cents)
        cur = self.conn.execute(
            "INSERT INTO quote_items (quote_id, service_id, description, qty, unit_cents)"
            " VALUES (?, ?, ?, ?, ?)",
            (quote_id, service_id, description, qty, unit_cents),
        )
        self._commit()
        return cur.lastrowid

    def remove_quote_item(self, item_id):
        item = self._one("SELECT * FROM quote_items WHERE id=?",
                         (item_id,))
        if not item:
            return
        quote = self.get_quote(item["quote_id"])
        if quote:
            self._require_quote_open(quote)
        self.conn.execute("DELETE FROM quote_items WHERE id=?", (item_id,))
        self._commit()

    def approve_quote(self, quote_id):
        """Aprovação atômica: OS, itens e orçamento, tudo ou nada."""
        with self._atomic():
            return self._approve_quote(quote_id)

    def _approve_quote(self, quote_id):
        """Aprovar o orçamento converte em ordem de serviço (kanban: Aguardando)."""
        quote = self.get_quote(quote_id)
        if not quote:
            raise ValidationError("Orçamento não encontrado.")
        if quote["service_order_id"]:
            return quote["service_order_id"]
        if quote["status"] not in self._QUOTE_OPEN:
            raise ValidationError(
                "Só é possível aprovar orçamento em rascunho ou "
                "enviado. Este orçamento está "
                f"'{QUOTE_STATUS_LABELS.get(quote['status'], quote['status'])}'.")
        if quote["valid_until"] and quote["valid_until"] < today_iso():
            raise ValidationError(
                "Este orçamento está vencido. Atualize a validade ou "
                "gere um novo orçamento antes de aprovar.")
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
        self._commit()
        return os_id

    # ---------- financeiro ----------
    def _paid_cents(self, receivable_id):
        return self._one(
            "SELECT COALESCE(SUM(amount_cents), 0) AS total"
            " FROM payments WHERE receivable_id=?"
            " AND reversed_at IS NULL", (receivable_id,))["total"]

    def list_receivables(self, status=None):
        sql = "SELECT * FROM receivables WHERE 1=1"
        params = []
        if status == "aberto":
            sql += " AND status IN ('aberto', 'parcial')"
        elif status:
            sql += " AND status=?"
            params.append(status)
        rows = self._rows(
            sql + " ORDER BY COALESCE(paid_at, due_date), id", params)
        for row in rows:
            row["paid_cents"] = self._paid_cents(row["id"])
            row["balance_cents"] = max(
                0, row["amount_cents"] - row["paid_cents"])
        return rows

    def list_payments(self, receivable_id=None):
        sql = ("SELECT p.*, r.description FROM payments p"
               " JOIN receivables r ON r.id = p.receivable_id")
        params = []
        if receivable_id:
            sql += " WHERE p.receivable_id=?"
            params.append(receivable_id)
        return self._rows(sql + " ORDER BY p.paid_at, p.id", params)

    def _refresh_receivable(self, receivable_id):
        rec = self._one("SELECT * FROM receivables WHERE id=?",
                        (receivable_id,))
        paid = self._paid_cents(receivable_id)
        last = self._one(
            "SELECT * FROM payments WHERE receivable_id=?"
            " AND reversed_at IS NULL ORDER BY paid_at DESC, id DESC"
            " LIMIT 1", (receivable_id,))
        if rec["status"] == "cancelado":
            status = "cancelado"
        elif paid >= rec["amount_cents"] and rec["amount_cents"] > 0:
            status = "pago"
        elif paid > 0:
            status = "parcial"
        else:
            status = "aberto"
        self.conn.execute(
            "UPDATE receivables SET status=?, paid_at=?,"
            " payment_method=? WHERE id=?",
            (status,
             last["paid_at"] if last else None,
             last["payment_method"] if last else "",
             receivable_id))
        return status

    def register_payment(self, receivable_id, payment_method="Pix",
                         paid_date=None, amount_cents=None):
        """Registra recebimento total ou parcial, sem duplicar.

        Sem amount_cents, quita o saldo restante (comportamento
        anterior). Valor maior que o saldo e data futura são
        recusados; conta paga/cancelada não recebe de novo.
        """
        with self._atomic():
            rec = self._one("SELECT * FROM receivables WHERE id=?",
                            (receivable_id,))
            if not rec:
                raise ValidationError("Conta a receber não encontrada.")
            if rec["status"] == "cancelado":
                raise ValidationError(
                    "Esta conta foi cancelada e não pode receber "
                    "pagamento.")
            balance = rec["amount_cents"] - self._paid_cents(receivable_id)
            if balance <= 0:
                raise ValidationError("Esta conta já está paga.")
            amount = balance if amount_cents is None else int(amount_cents)
            if amount <= 0:
                raise ValidationError(
                    "Valor do pagamento: deve ser maior que zero, "
                    "ex.: 50,00.", field="amount")
            if amount > balance:
                raise ValidationError(
                    "Valor do pagamento: maior que o saldo em aberto "
                    f"da conta. Confira o valor lançado.",
                    field="amount")
            paid_iso = (parse_date(paid_date, "Data do pagamento",
                                   field_key="date")
                        if paid_date else today_iso())
            if paid_iso > today_iso():
                raise ValidationError(
                    "Data do pagamento: não pode ser uma data futura. "
                    "Confira a data lançada.", field="date")
            cur = self.conn.execute(
                "INSERT INTO payments (receivable_id, amount_cents,"
                " payment_method, paid_at) VALUES (?, ?, ?, ?)",
                (receivable_id, amount,
                 (payment_method or "Pix").strip(), paid_iso))
            self._refresh_receivable(receivable_id)
            self._commit()
            return cur.lastrowid

    def reverse_payment(self, payment_id, reason=""):
        """Estorna um lançamento sem apagá-lo (admin, com registro)."""
        self._require_admin_actor("estornar pagamentos")
        with self._atomic():
            payment = self._one(
                "SELECT * FROM payments WHERE id=?", (payment_id,))
            if not payment:
                raise ValidationError("Pagamento não encontrado.")
            if payment["reversed_at"]:
                raise ValidationError("Este pagamento já foi estornado.")
            self.conn.execute(
                "UPDATE payments SET reversed_at=? WHERE id=?",
                (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                 payment_id))
            self._refresh_receivable(payment["receivable_id"])
            self._audit("estornar_pagamento", "payments", payment_id,
                        str(reason or ""))
            self._commit()

    def financial_summary(self, start_iso=None, end_iso=None):
        first, last = month_bounds(today_iso())
        start_iso = start_iso or first
        end_iso = end_iso or last
        received = self._one(
            "SELECT COALESCE(SUM(amount_cents),0) AS total,"
            " COUNT(*) AS n FROM payments"
            " WHERE reversed_at IS NULL AND paid_at BETWEEN ? AND ?",
            (start_iso, end_iso),
        )
        open_rows = self._rows(
            "SELECT r.amount_cents - COALESCE((SELECT"
            " SUM(p.amount_cents) FROM payments p"
            " WHERE p.receivable_id=r.id AND p.reversed_at IS NULL), 0)"
            " AS balance, r.due_date FROM receivables r"
            " WHERE r.status IN ('aberto', 'parcial')")
        open_total = sum(max(0, r["balance"]) for r in open_rows)
        overdue_rows = [r for r in open_rows
                        if r["due_date"] and r["due_date"] < today_iso()
                        and r["balance"] > 0]
        by_method = self._rows(
            "SELECT payment_method, COALESCE(SUM(amount_cents),0)"
            " AS total FROM payments"
            " WHERE reversed_at IS NULL AND paid_at BETWEEN ? AND ?"
            " GROUP BY payment_method ORDER BY total DESC",
            (start_iso, end_iso),
        )
        return {
            "start": start_iso, "end": end_iso,
            "received_cents": received["total"],
            "received_count": received["n"],
            "open_cents": open_total, "open_count": len(open_rows),
            "overdue_cents": sum(r["balance"] for r in overdue_rows),
            "overdue_count": len(overdue_rows),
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
            "SELECT COALESCE(SUM(amount_cents),0) AS total FROM payments"
            " WHERE reversed_at IS NULL AND paid_at BETWEEN ? AND ?",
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
            "SELECT COALESCE(SUM(amount_cents),0) AS total, COUNT(*) AS n"
            " FROM payments"
            " WHERE reversed_at IS NULL AND paid_at BETWEEN ? AND ?",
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
        self._require_admin_actor("gerar backup")
        if self.path == ":memory:":
            raise ValidationError("Banco em memória não pode gerar backup em arquivo.")
        folder = os.path.dirname(os.path.abspath(destination))
        os.makedirs(folder, exist_ok=True)
        dest = sqlite3.connect(destination)
        try:
            self.conn.backup(dest)
        finally:
            dest.close()
        self._audit("gerar_backup", "database", None,
                    "backup gerado pelo administrador")
        self._commit()
        return destination

    # ---------- restauração segura de backup (C1) ----------
    @staticmethod
    def _invalid_backup(detail):
        return ValidationError(
            "O arquivo selecionado não é um backup válido do sistema: "
            f"{detail}. Nada foi alterado na base atual.")

    @classmethod
    def _validate_backup_file(cls, path, require_users=False):
        """Valida um arquivo de backup sem tocar no banco atual.

        Confere assinatura SQLite, integridade física, chaves
        estrangeiras, versão, tabelas, colunas, tipos, chaves primárias,
        chaves estrangeiras declaradas e índices únicos obrigatórios.
        Levanta ValidationError com o motivo; não grava nada.
        """
        try:
            with open(path, "rb") as fh:
                header = fh.read(16)
        except OSError as exc:
            raise cls._invalid_backup("não foi possível ler o arquivo") from exc
        if header != b"SQLite format 3\x00":
            raise cls._invalid_backup("o arquivo não é um banco SQLite")
        uri = "file:" + _url_quote(os.path.abspath(path)) + "?mode=ro"
        check = None
        try:
            check = sqlite3.connect(uri, uri=True)
            integrity = [row[0] for row in
                         check.execute("PRAGMA integrity_check")]
            if integrity != ["ok"]:
                raise cls._invalid_backup(
                    "o arquivo está corrompido (integrity_check falhou)")
            if check.execute("PRAGMA foreign_key_check").fetchall():
                raise cls._invalid_backup(
                    "há registros órfãos (foreign_key_check falhou)")
            version = check.execute("PRAGMA user_version").fetchone()[0]
            if not (_BACKUP_USER_VERSION <= version <= SCHEMA_VERSION):
                raise cls._invalid_backup(
                    f"versão do banco incompatível (user_version={version})")
            encoding = check.execute("PRAGMA encoding").fetchone()[0]
            if str(encoding).upper() != "UTF-8":
                raise cls._invalid_backup(
                    f"codificação incompatível ({encoding})")
            tables = {row[0] for row in check.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            for table, columns in _BACKUP_SCHEMA.items():
                if table not in tables:
                    if table in _BACKUP_OPTIONAL_TABLES and not require_users:
                        continue
                    raise cls._invalid_backup(f"falta a tabela '{table}'")
                info = check.execute(
                    f"PRAGMA table_info({table})").fetchall()
                found = {row[1]: row for row in info}
                for column, declared in columns.items():
                    if column not in found and (
                            (table, column) in _BACKUP_OPTIONAL_COLUMNS):
                        continue
                    if column not in found:
                        raise cls._invalid_backup(
                            f"falta a coluna '{column}' da tabela '{table}'")
                    actual = str(found[column][2] or "").upper()
                    # Estoque legado era INTEGER; o atual e REAL (A2).
                    if declared == "REAL" and actual in ("REAL", "INTEGER"):
                        continue
                    if declared not in actual:
                        raise cls._invalid_backup(
                            f"a coluna '{column}' da tabela '{table}' tem"
                            f" tipo incompatível ({actual or 'sem tipo'})")
                pk_column = {"settings": "key",
                             "sessions": "token_hash"}.get(table, "id")
                if not found[pk_column][5]:
                    raise cls._invalid_backup(
                        f"a tabela '{table}' está sem chave primária")
                expected_fks = _BACKUP_FOREIGN_KEYS.get(table, set())
                if expected_fks:
                    actual_fks = {(row[3], row[2]) for row in check.execute(
                        f"PRAGMA foreign_key_list({table})")}
                    if not expected_fks.issubset(actual_fks):
                        raise cls._invalid_backup(
                            f"a tabela '{table}' está sem as chaves"
                            " estrangeiras obrigatórias")
                unique_column = _BACKUP_UNIQUE_COLUMNS.get(table)
                if unique_column:
                    has_unique = False
                    for index in check.execute(
                            f"PRAGMA index_list({table})"):
                        if not index[2]:  # não é único
                            continue
                        indexed = [row[2] for row in check.execute(
                            f"PRAGMA index_info({index[1]})")]
                        if indexed == [unique_column]:
                            has_unique = True
                            break
                    if not has_unique:
                        raise cls._invalid_backup(
                            f"a tabela '{table}' está sem o índice único"
                            f" de '{unique_column}'")
                # Leitura real da tabela: página ilegível aparece aqui,
                # antes de qualquer substituição.
                check.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        except ValidationError:
            raise
        except sqlite3.Error as exc:
            raise cls._invalid_backup(
                "o arquivo está corrompido ou ilegível") from exc
        finally:
            if check is not None:
                check.close()

    def _reopen(self):
        """(Re)abre a conexão do banco atual e confere o resultado."""
        self._tx_depth = 0
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._init_schema()
        self._validate_backup_file(self.path, require_users=True)

    @staticmethod
    def _move_sidecars_aside(db_path, keep_as):
        """Preserva -wal/-shm/-journal ao lado da cópia de segurança.

        Depois de fechar a conexão eles normalmente não existem; se
        existirem, não podem ser interpretados junto do arquivo novo.
        """
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = db_path + suffix
            if os.path.exists(sidecar):
                os.replace(sidecar, keep_as + suffix)

    def _safety_backup_path(self):
        folder = os.path.dirname(os.path.abspath(self.path))
        stem = os.path.splitext(os.path.basename(self.path))[0]
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        base = os.path.join(
            folder, f"{stem}-antes-da-restauracao-{stamp}")
        candidate = base + ".db"
        counter = 2
        while os.path.exists(candidate):
            candidate = f"{base}-{counter}.db"
            counter += 1
        return candidate

    def restore_from(self, source: str):
        """Restaura um backup sem nunca destruir a base atual (C1).

        Ordem segura: (1) copia o backup para arquivo temporário na
        mesma pasta usando a API de backup do SQLite e valida a cópia
        inteira; (2) prepara a cópia (cria tabelas novas, como users
        em backup antigo) e valida de novo; (3) grava cópia de
        segurança automática do banco atual, preservada ao lado dele;
        (4) troca o arquivo com os.replace (atômico na mesma pasta) e
        reabre conferindo integridade. Qualquer falha antes da troca
        não toca na base atual; falha depois da troca recupera
        automaticamente a cópia de segurança. Devolve o caminho da
        cópia de segurança criada.
        """
        restore_actor = self._require_admin_actor("restaurar backup")
        restore_actor_id = restore_actor["id"] if restore_actor else None
        if self.path == ":memory:":
            raise ValidationError(
                "Banco em memória não pode ser restaurado de arquivo.")
        if not os.path.isfile(source):
            raise ValidationError("Arquivo de backup não encontrado.")
        if os.path.abspath(source) == os.path.abspath(self.path):
            raise ValidationError(
                "O arquivo selecionado já é o banco atual do sistema. "
                "Selecione um arquivo de backup.")
        folder = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(folder, exist_ok=True)

        candidate = None
        try:
            fd, candidate = tempfile.mkstemp(
                prefix=".c4-restauracao-", suffix=".db", dir=folder)
            os.close(fd)
            # (1) Cópia temporária via API de backup do SQLite: lê o
            # arquivo selecionado (inclusive WAL) sem alterá-lo.
            source_conn = None
            candidate_conn = None
            try:
                uri = ("file:" + _url_quote(os.path.abspath(source))
                       + "?mode=ro")
                source_conn = sqlite3.connect(uri, uri=True)
                candidate_conn = sqlite3.connect(candidate)
                source_conn.backup(candidate_conn)
            except sqlite3.Error as exc:
                raise self._invalid_backup(
                    "o arquivo está corrompido ou ilegível") from exc
            finally:
                if candidate_conn is not None:
                    candidate_conn.close()
                if source_conn is not None:
                    source_conn.close()
            self._validate_backup_file(candidate)
            # (2) Prepara a cópia: backup antigo ganha as tabelas novas
            # (users) e os padrões, ainda sem tocar na base atual.
            prepared = Database(candidate)
            prepared.close()
            self._validate_backup_file(candidate, require_users=True)
        except BaseException:
            if candidate and os.path.exists(candidate):
                os.unlink(candidate)
            raise

        # (3) Cópia de segurança do banco atual, sempre preservada.
        safety = self._safety_backup_path()
        try:
            self.backup_to(safety)
            self._validate_backup_file(safety, require_users=True)
        except BaseException as exc:
            if os.path.exists(candidate):
                os.unlink(candidate)
            raise ValidationError(
                "Não foi possível criar a cópia de segurança do banco "
                "atual, então a restauração foi cancelada e nada foi "
                "alterado. Verifique espaço em disco e permissões da "
                "pasta de dados.") from exc

        # (4) Troca atômica e reabertura conferida, com recuperação
        # automática da base anterior se qualquer etapa falhar.
        try:
            self.conn.close()
            self._move_sidecars_aside(self.path, safety)
            os.replace(candidate, self.path)
            candidate = None
            self._reopen()
        except BaseException as exc:
            recovery_error = None
            try:
                try:
                    self.conn.close()
                except Exception:
                    pass
                self._move_sidecars_aside(self.path, safety + ".falha")
                fd, recovery = tempfile.mkstemp(
                    prefix=".c4-recuperacao-", suffix=".db", dir=folder)
                os.close(fd)
                try:
                    shutil.copyfile(safety, recovery)
                    os.replace(recovery, self.path)
                finally:
                    if os.path.exists(recovery):
                        os.unlink(recovery)
                self._reopen()
            except BaseException as rec_exc:  # pragma: no cover - duplo erro
                recovery_error = rec_exc
            if candidate and os.path.exists(candidate):
                os.unlink(candidate)
            if recovery_error is not None:
                raise ValidationError(
                    "A restauração falhou e a recuperação automática "
                    "também não foi concluída. A cópia de segurança da "
                    f"base anterior está preservada em: {safety}") from exc
            raise ValidationError(
                "A restauração falhou e a base anterior foi recuperada "
                "automaticamente, sem perda de dados. A cópia de "
                f"segurança ficou em: {safety}") from exc
        # Backup não ressuscita sessões: todos entram de novo. A
        # âncora da trilha é regenerada para o banco restaurado nesta
        # ação administrativa registrada. Nenhuma falha aqui é
        # engolida (Fase 3R3): a restauração só é concluída com o
        # registro confirmado, a âncora gravada e a trilha verificada.
        self._session_token_hash = None
        self._actor_id = None
        try:
            actor = self.validate_session(restore_actor_id)
            with self._atomic():
                self.conn.execute("DELETE FROM sessions")
                self._audit(
                    "restaurar_backup", "database", None,
                    "backup restaurado pelo administrador",
                    actor_id=actor["id"] if actor else None)
                # Pendência na mesma transação: se a âncora não for
                # confirmada abaixo, ela persiste e a próxima
                # abertura não apresenta a trilha como íntegra.
                self._set_audit_anchor_pending(
                    "restauracao", commit=False)
            self._write_audit_anchor(force=True, raise_on_error=True)
            result = self.verify_audit_log()
            if not result["ok"]:
                raise ValidationError(
                    "a verificação da trilha de auditoria não "
                    f"confirmou a integridade ({result['anchor_status']})")
        except Exception as exc:
            # O banco já foi restaurado: preservar os dados
            # restaurados, a cópia de segurança e os registros, e
            # sinalizar a pendência sem declarar integridade. Se o
            # registro transacional falhou, tenta persistir a
            # pendência separadamente para a próxima abertura.
            try:
                if self._audit_anchor_pending() != "restauracao":
                    self._set_audit_anchor_pending("restauracao")
                # Sessões do backup não ressuscitam nem na falha.
                self.conn.execute("DELETE FROM sessions")
                self.conn.commit()
            except Exception:
                pass
            self._audit_anchor_error = (
                "Pendência da restauração: a trilha/âncora de "
                "auditoria não foi confirmada.")
            raise RestoreAuditPendingError(
                "Os dados do backup foram restaurados, mas a "
                "restauração NÃO foi concluída com integridade "
                "confirmada: o registro na trilha de auditoria ou a "
                "gravação da âncora falhou. Os dados restaurados e os "
                "registros de auditoria foram preservados e a "
                "pendência ficou sinalizada — a trilha não será "
                "apresentada como íntegra. Um administrador deve "
                "investigar e recuperar a âncora pelo procedimento "
                "autorizado. A cópia de segurança da base anterior "
                f"está preservada em: {safety}",
                safety_path=safety) from exc
        return safety

    def reset_data(self, delete_services=False):
        """Começar do zero atômico: tudo ou nada, FK religadas ao fim.

        O PRAGMA foreign_keys é ignorado dentro de transação aberta,
        por isso ele é desligado antes de abrir a transação e religado
        depois que ela termina (confirmada ou revertida) — o defeito
        da auditoria era a sessão seguir com FK desligadas.
        """
        self._require_admin_actor("começar do zero")
        if self._tx_depth > 0:
            # Chamado dentro de outra operação: a ordem de exclusão já
            # respeita as FK; quem confirma/reverte é a operação de fora.
            with self._atomic():
                return self._reset_data(delete_services=delete_services)
        if self.conn.in_transaction:
            self.conn.rollback()
        self.conn.execute("PRAGMA foreign_keys = OFF")
        try:
            with self._atomic():
                return self._reset_data(delete_services=delete_services)
        finally:
            self.conn.execute("PRAGMA foreign_keys = ON")

    def _reset_data(self, delete_services=False):
        """Apaga cadastros e movimentos, mantém configurações/usuários.

        delete_services=False restaura o catálogo padrão de serviços;
        True exclui também serviços e preços e o catálogo fica vazio
        (não volta sozinho ao reabrir). Não mexe no teste/ativação nem
        nos usuários/senhas de acesso (decisão v0.6.0: zerar é da base
        da oficina, não de quem pode entrar no sistema).
        """
        tables = ["payments", "receivables", "os_items",
                  "service_orders", "quote_items", "quotes",
                  "appointments", "vehicles", "clients",
                  "stock_movements", "parts", "services"]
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
        self._audit("comecar_do_zero", "database", None,
                    "serviços excluídos" if delete_services
                    else "catálogo padrão restaurado")
        self._commit()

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
