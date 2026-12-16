"""Trava de venda do C4 Auto Center: teste de 7 dias + código de ativação.

Como funciona (100% offline):
- Na primeira abertura do sistema real nasce um "código da instalação"
  único (C4-XXXX-XXXX) e começa o teste de 7 dias.
- O vendedor gera, num programa separado que só ele tem, um código de
  ativação assinado com a chave privada dele (Ed25519) a partir do código
  da instalação + nome da oficina.
- Este módulo só tem a CHAVE PÚBLICA: confere a assinatura, mas não é
  capaz de gerar códigos. Código de outra instalação ou adulterado é
  recusado. A ativação é permanente.
- O estado da licença fica fora do banco principal (arquivo próprio na
  pasta de dados + espelho no banco + registro do Windows), com selo de
  integridade, para apagar o banco não reiniciar o teste e para detectar
  relógio voltado para trás. É uma trava contra uso casual: como todo
  sistema offline, não é inquebrável por quem inspeciona o código.
"""
from __future__ import annotations

import base64
import functools
import hashlib
import hmac
import json
import math
import os
import secrets
from datetime import datetime, timedelta

from .utils import ValidationError

TRIAL_DAYS = 7
LICENSE_FILENAME = "licenca.json"
DB_MIRROR_KEY = "license_state_v1"

# Chave pública Ed25519 do vendedor. A chave privada fica só no gerador
# de códigos do vendedor e nunca entra neste sistema.
PUBLIC_KEY = bytes.fromhex(
    "a42dd720df48ad3117ffa9f902dfc36b5851d8b269a7b43cfd55dce812375ef7")

INSTALL_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sem I, O, 0, 1
PAYLOAD_MAGIC = b"C4A1"

# ---------------------------------------------------------------------------
# Ed25519 — somente verificação (implementação pura, biblioteca padrão)
# ---------------------------------------------------------------------------
_Q = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _Q - 2, _Q)) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)


def _inv(x):
    return pow(x, _Q - 2, _Q)


def _xrecover(y):
    xx = (y * y - 1) * _inv(_D * y * y + 1) % _Q
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if x % 2 != 0:
        x = _Q - x
    return x


_BY = (4 * _inv(5)) % _Q
_B = (_xrecover(_BY), _BY)


def _edwards(p, q):
    x1, y1 = p
    x2, y2 = q
    t = _D * x1 * x2 * y1 * y2 % _Q
    x3 = (x1 * y2 + x2 * y1) * _inv(1 + t) % _Q
    y3 = (y1 * y2 + x1 * x2) * _inv(1 - t) % _Q
    return (x3, y3)


def _scalarmult(p, e):
    if e == 0:
        return (0, 1)
    q = _scalarmult(p, e // 2)
    q = _edwards(q, q)
    if e & 1:
        q = _edwards(q, p)
    return q


def _encode_point(p):
    x, y = p
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _decode_point(data):
    if len(data) != 32:
        raise ValueError("ponto inválido")
    bits = int.from_bytes(data, "little")
    sign = bits >> 255
    y = bits & ((1 << 255) - 1)
    if y >= _Q:
        raise ValueError("ponto inválido")
    x = _xrecover(y)
    if (x & 1) != sign:
        x = _Q - x
    # Confere se o ponto está na curva: -x² + y² = 1 + d·x²·y²
    if (-x * x + y * y - 1 - _D * x * x * y * y) % _Q != 0:
        raise ValueError("ponto fora da curva")
    return (x, y)


def ed25519_verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    """Confere uma assinatura Ed25519. Retorna True/False, nunca levanta."""
    try:
        if len(public_key) != 32 or len(signature) != 64:
            return False
        r_point = _decode_point(signature[:32])
        a_point = _decode_point(public_key)
        s_value = int.from_bytes(signature[32:], "little")
        if s_value >= _L:
            return False
        h = int.from_bytes(
            hashlib.sha512(signature[:32] + public_key + message).digest(),
            "little")
        return _scalarmult(_B, s_value) == _edwards(
            r_point, _scalarmult(a_point, h))
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Código da instalação e código de ativação
# ---------------------------------------------------------------------------
def new_install_code() -> str:
    return format_install_code_from_raw(secrets.token_bytes(5))


def format_install_code_from_raw(raw: bytes) -> str:
    value = int.from_bytes(raw, "big")
    chars = []
    for _ in range(8):
        chars.append(INSTALL_ALPHABET[value % 32])
        value //= 32
    text = "".join(reversed(chars))
    return f"C4-{text[:4]}-{text[4:]}"


def install_code_to_raw(code: str) -> bytes:
    text = "".join(str(code).upper().split()).replace("-", "")
    if text.startswith("C4"):
        text = text[2:]
    if len(text) != 8 or any(c not in INSTALL_ALPHABET for c in text):
        raise ValidationError(
            "Código da instalação inválido (formato C4-XXXX-XXXX).")
    value = 0
    for char in text:
        value = value * 32 + INSTALL_ALPHABET.index(char)
    return value.to_bytes(5, "big")


def normalize_install_code(code: str) -> str:
    return format_install_code_from_raw(install_code_to_raw(code))


def parse_activation_code(code: str) -> bytes:
    # Aceita o código como foi enviado ou colado de qualquer jeito:
    # minúsculas, espaços, quebras de linha, com ou sem hífens/prefixo.
    text = "".join(str(code).upper().split()).replace("-", "")
    if not text:
        raise ValidationError("Cole o código de ativação recebido do vendedor.")
    candidates = [text[4:], text] if text.startswith("C4AT") else [text]
    for candidate in candidates:
        padding = (-len(candidate)) % 8
        try:
            raw = base64.b32decode(candidate + "=" * padding)
        except Exception:
            continue
        if raw.startswith(PAYLOAD_MAGIC):
            return raw
    raise ValidationError(
        "Código de ativação inválido. Confira se copiou o código "
        "inteiro, sem faltar nenhum pedaço.")


@functools.lru_cache(maxsize=16)
def verify_activation_code(code: str, install_code: str) -> str:
    """Valida o código para esta instalação e devolve o nome da oficina."""
    raw = parse_activation_code(code)
    if len(raw) < len(PAYLOAD_MAGIC) + 5 + 1 + 64:
        raise ValidationError(
            "Código de ativação inválido. Confira se copiou o código "
            "inteiro, sem faltar nenhum pedaço.")
    payload, signature = raw[:-64], raw[-64:]
    if not payload.startswith(PAYLOAD_MAGIC):
        raise ValidationError(
            "Código de ativação inválido. Confira se copiou o código "
            "inteiro, sem faltar nenhum pedaço.")
    code_install_raw = payload[len(PAYLOAD_MAGIC):len(PAYLOAD_MAGIC) + 5]
    if code_install_raw != install_code_to_raw(install_code):
        raise ValidationError(
            "Este código de ativação foi gerado para outra instalação "
            "(outro computador/oficina). Envie ao vendedor o código da "
            "instalação mostrado nesta tela para ele gerar o código certo.")
    if not ed25519_verify(PUBLIC_KEY, payload, signature):
        raise ValidationError(
            "Código de ativação inválido. Confira se copiou o código "
            "inteiro, sem faltar nenhum pedaço.")
    try:
        workshop = payload[len(PAYLOAD_MAGIC) + 5:].decode("utf-8").strip()
    except UnicodeDecodeError:
        workshop = ""
    if not workshop:
        raise ValidationError("Código de ativação inválido.")
    return workshop


# ---------------------------------------------------------------------------
# Estado da licença (arquivo próprio + espelho no banco + registro Windows)
# ---------------------------------------------------------------------------
def _state_mac(state: dict) -> str:
    body = {k: v for k, v in state.items() if k != "mac"}
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False)
    key = hashlib.sha256(b"C4AutoCenter-licenca-v1" + PUBLIC_KEY).digest()
    return hmac.new(key, canonical.encode("utf-8"), hashlib.sha256).hexdigest()


def _seal(state: dict) -> dict:
    sealed = dict(state)
    sealed["mac"] = _state_mac(sealed)
    return sealed


def _mac_ok(state) -> bool:
    if not isinstance(state, dict) or "mac" not in state:
        return False
    return hmac.compare_digest(str(state.get("mac")), _state_mac(state))


class _WindowsRegistryStore:
    """Espelho no registro do Windows (HKCU), quando disponível."""

    def read(self):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\C4AutoCenter") as key:
                value, _ = winreg.QueryValueEx(key, "Licenca")
                return value
        except Exception:
            return None

    def write(self, text):
        try:
            import winreg
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                                  r"Software\C4AutoCenter") as key:
                winreg.SetValueEx(key, "Licenca", 0, winreg.REG_SZ, text)
        except Exception:
            pass


class LicenseManager:
    """Controla o teste de 7 dias e a ativação permanente.

    state_dir: pasta de dados (onde fica licenca.json).
    db: Database opcional para o espelho no banco (settings).
    registry: objeto com read()/write(text) ou None (padrão: registro do
        Windows quando o sistema é Windows).
    now_fn: relógio injetável para testes.
    install_code: só para testes/migração, ao criar um estado novo.
    """

    def __init__(self, state_dir, db=None, registry="auto", now_fn=None,
                 install_code=None):
        self.state_dir = state_dir
        self.db = db
        self.now_fn = now_fn or datetime.now
        if registry == "auto":
            registry = _WindowsRegistryStore() if os.name == "nt" else None
        self.registry = registry
        self.first_run = False
        self.tampered = False
        self.state = self._load_or_create(install_code)
        self._touch()

    # ----- leitura/escrita dos espelhos -----
    @property
    def file_path(self):
        return os.path.join(self.state_dir, LICENSE_FILENAME)

    def _read_candidates(self):
        candidates = []  # (prioridade, origem, estado)
        try:
            with open(self.file_path, encoding="utf-8") as handle:
                candidates.append((0, "arquivo", json.load(handle)))
        except Exception:
            pass
        if self.registry is not None:
            try:
                text = self.registry.read()
                if text:
                    candidates.append((1, "registro", json.loads(text)))
            except Exception:
                pass
        if self.db is not None:
            try:
                text = self.db.get_settings().get(DB_MIRROR_KEY)
                if text:
                    candidates.append((2, "banco", json.loads(text)))
            except Exception:
                pass
        return [(prio, origem, estado) for prio, origem, estado in candidates
                if isinstance(estado, dict) and estado.get("install_code")]

    def _persist(self):
        sealed = _seal(self.state)
        self.state = sealed
        text = json.dumps(sealed, ensure_ascii=False)
        try:
            os.makedirs(self.state_dir, exist_ok=True)
            tmp_path = self.file_path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as handle:
                handle.write(text)
            os.replace(tmp_path, self.file_path)
        except OSError:
            pass
        if self.registry is not None:
            try:
                self.registry.write(text)
            except Exception:
                pass
        self.sync_db_mirror()

    def sync_db_mirror(self):
        """Regrava o espelho no banco (ex.: depois de restaurar backup)."""
        if self.db is not None:
            try:
                self.db.save_settings(
                    {DB_MIRROR_KEY: json.dumps(self.state, ensure_ascii=False)})
            except Exception:
                pass

    # ----- carga e fusão dos espelhos -----
    def _activation_verified(self, state) -> bool:
        code = state.get("activation_code") or ""
        if not code:
            return False
        try:
            workshop = verify_activation_code(code, state["install_code"])
        except ValidationError:
            return False
        return workshop == (state.get("activated_workshop") or "")

    def _load_or_create(self, install_code):
        now = self.now_fn()
        candidates = self._read_candidates()
        valid = [(p, o, s) for p, o, s in candidates if _mac_ok(s)]
        if not candidates:
            self.first_run = True
            return {
                "v": 1,
                "install_code": (normalize_install_code(install_code)
                                 if install_code else new_install_code()),
                "trial_start": now.isoformat(timespec="seconds"),
                "last_seen": now.isoformat(timespec="seconds"),
                "activated_workshop": "",
                "activated_at": "",
                "activation_code": "",
            }
        if not valid:
            # Estado existe mas o selo não confere: edição manual detectada.
            # Mantém o código da instalação para a ativação continuar
            # possível, mas o sistema fica travado até ativar.
            self.tampered = True
            _prio, _origem, state = sorted(candidates)[0]
            return {
                "v": 1,
                "install_code": state.get("install_code") or new_install_code(),
                "trial_start": state.get("trial_start") or now.isoformat(
                    timespec="seconds"),
                "last_seen": state.get("last_seen") or now.isoformat(
                    timespec="seconds"),
                "activated_workshop": "",
                "activated_at": "",
                "activation_code": "",
            }
        # Base: ativado verificado primeiro; depois o teste mais antigo;
        # depois a origem mais confiável (arquivo > registro > banco).
        def sort_key(item):
            prio, _origem, state = item
            return (0 if self._activation_verified(state) else 1,
                    state.get("trial_start") or "9999", prio)

        base = dict(sorted(valid, key=sort_key)[0][2])
        same_install = [s for _p, _o, s in valid
                        if s.get("install_code") == base.get("install_code")]
        base["trial_start"] = min(
            s.get("trial_start") or base["trial_start"] for s in same_install)
        base["last_seen"] = max(
            s.get("last_seen") or base["last_seen"] for s in same_install)
        for state in same_install:
            if self._activation_verified(state):
                base["activated_workshop"] = state.get("activated_workshop", "")
                base["activated_at"] = state.get("activated_at", "")
                base["activation_code"] = state.get("activation_code", "")
                break
        return base

    def _touch(self):
        now = self.now_fn()
        last_seen = self._parse_dt(self.state.get("last_seen"))
        if last_seen is None or now > last_seen:
            self.state["last_seen"] = now.isoformat(timespec="seconds")
        self._persist()

    @staticmethod
    def _parse_dt(text):
        try:
            return datetime.fromisoformat(text)
        except (TypeError, ValueError):
            return None

    # ----- situação atual -----
    @property
    def install_code(self):
        return self.state["install_code"]

    @property
    def is_activated(self):
        return bool(self.state.get("activation_code")) and \
            self._activation_verified(self.state)

    def status(self) -> dict:
        now = self.now_fn()
        trial_start = self._parse_dt(self.state.get("trial_start")) or now
        last_seen = self._parse_dt(self.state.get("last_seen")) or now
        expires_at = trial_start + timedelta(days=TRIAL_DAYS)
        result = {
            "install_code": self.install_code,
            "trial_start": trial_start,
            "expires_at": expires_at,
            "days_remaining": 0,
            "workshop": self.state.get("activated_workshop") or "",
            "activated_at": self._parse_dt(self.state.get("activated_at")),
            "first_run": self.first_run,
        }
        if self.is_activated:
            result["state"] = "ativado"
            return result
        if self.tampered:
            result["state"] = "adulterado"
            return result
        if now.date() < last_seen.date():
            result["state"] = "relogio"
            return result
        if now >= expires_at:
            result["state"] = "vencido"
            return result
        remaining = (expires_at - now).total_seconds()
        result["state"] = "teste"
        result["days_remaining"] = max(
            1, min(TRIAL_DAYS, math.ceil(remaining / 86400)))
        return result

    @property
    def locked(self) -> bool:
        return self.status()["state"] in ("vencido", "relogio", "adulterado")

    def activate(self, code: str) -> str:
        """Ativa permanentemente com o código do vendedor. Devolve a oficina."""
        workshop = verify_activation_code(code, self.install_code)
        self.state["activated_workshop"] = workshop
        self.state["activated_at"] = self.now_fn().isoformat(timespec="seconds")
        self.state["activation_code"] = "".join(str(code).upper().split())
        self.tampered = False
        self._touch()
        return workshop
