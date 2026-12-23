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
  pasta de dados + espelho no banco + registro do Windows), para apagar
  o banco não reiniciar o teste e para detectar relógio voltado para
  trás. Desde a Fase 3R ele NÃO usa selo com chave pública: a única
  prova de ativação é a assinatura do vendedor reverificada a cada
  abertura. O estado local tem apenas um checksum simples (detecção de
  corrupção/edição casual, sem valor criptográfico) e, no Windows, é
  gravado protegido pelo DPAPI do usuário, de modo que copiar o
  arquivo para outro computador/usuário não abre o estado.
- Desde a Fase 3, o estado também guarda impressões (hashes) de
  componentes do dispositivo e só é aceito se componentes suficientes
  continuarem iguais: copiar o arquivo para outro computador trava no
  estado "outro dispositivo" e pede transferência (novo código de
  instalação + novo código do vendedor), sem apagar dados. Troca comum
  de hardware (nome, usuário, rede, um componente forte) não bloqueia.
  É uma trava contra cópia simples e uso casual: como todo sistema
  offline, não é inquebrável por quem inspeciona e altera o código, e
  não há revogação nem contagem global de ativações sem servidor.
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
import socket
import uuid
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
# Vínculo tolerante ao dispositivo (A4)
# ---------------------------------------------------------------------------
# Só hashes são guardados, nunca os valores brutos dos identificadores.
# Pesos: identificador da máquina vale mais; nome/usuário/rede são
# fracos e podem mudar sem bloquear o cliente legítimo.
DEVICE_COMPONENT_WEIGHTS = {
    "machine": 3,
    "volume": 2,
    "hostname": 1,
    "user": 1,
    "network": 1,
}
# Pontuação mínima para aceitar o dispositivo: copiar o arquivo para
# outro computador (mesmo que o nome de usuário coincida) fica abaixo;
# trocar um componente forte ou vários fracos continua acima.
DEVICE_MATCH_MIN_SCORE = 3


def _hash_device_component(name, value) -> str:
    text = str(value or "").strip().casefold()
    return hashlib.sha256(
        f"C4AutoCenter-dispositivo-v1:{name}:{text}".encode("utf-8")
    ).hexdigest()


def _normalize_device_components(components) -> dict:
    """Aceita valores brutos ou hashes e devolve só hashes conhecidos."""
    normalized = {}
    for name, value in dict(components or {}).items():
        if name not in DEVICE_COMPONENT_WEIGHTS or not value:
            continue
        text = str(value).strip().casefold()
        if len(text) == 64 and all(c in "0123456789abcdef" for c in text):
            normalized[name] = text
        else:
            normalized[name] = _hash_device_component(name, text)
    return normalized


def collect_device_components() -> dict:
    """Impressões dos componentes deste computador (somente hashes)."""
    raw = {}
    try:
        raw["hostname"] = socket.gethostname()
    except Exception:
        pass
    raw["user"] = (os.environ.get("USERNAME") or os.environ.get("USER")
                   or os.path.basename(os.path.expanduser("~")))
    try:
        node = uuid.getnode()
        # getnode pode inventar um endereço aleatório (bit multicast);
        # nesse caso ele não identifica a máquina e fica fora.
        if node and not (node >> 40) & 1:
            raw["network"] = f"{node:012x}"
    except Exception:
        pass
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(
                    winreg.HKEY_LOCAL_MACHINE,
                    r"SOFTWARE\Microsoft\Cryptography") as key:
                raw["machine"], _ = winreg.QueryValueEx(key, "MachineGuid")
        except Exception:
            pass
        try:
            import ctypes
            serial = ctypes.c_ulong(0)
            root = os.environ.get("SystemDrive", "C:") + "\\"
            if ctypes.windll.kernel32.GetVolumeInformationW(
                    root, None, 0, ctypes.byref(serial), None, None,
                    None, 0):
                raw["volume"] = f"{serial.value:08x}"
        except Exception:
            pass
    else:
        for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            try:
                with open(path, encoding="utf-8") as handle:
                    value = handle.read().strip()
                if value:
                    raw["machine"] = value
                    break
            except OSError:
                continue
        try:
            raw["volume"] = str(os.stat("/").st_dev)
        except OSError:
            pass
    return _normalize_device_components(raw)


def device_match(stored, current):
    """(pontos, total, aceito) comparando hashes de componentes."""
    stored = _normalize_device_components(stored)
    current = _normalize_device_components(current)
    total = sum(DEVICE_COMPONENT_WEIGHTS[name] for name in stored)
    score = sum(DEVICE_COMPONENT_WEIGHTS[name]
                for name, digest in stored.items()
                if current.get(name) == digest)
    accepted = bool(stored) and score >= min(
        DEVICE_MATCH_MIN_SCORE, total)
    return score, total, accepted


# ---------------------------------------------------------------------------
# Estado da licença (arquivo próprio + espelho no banco + registro Windows)
# ---------------------------------------------------------------------------
def _state_checksum(state: dict) -> str:
    """Checksum simples do estado local (Fase 3R).

    Detecta corrupção e edição casual sem recálculo. NÃO é assinatura
    nem MAC: qualquer pessoa pode recalculá-lo, e ele não prova nada.
    A prova de ativação é exclusivamente a assinatura Ed25519 do
    vendedor sobre o código de ativação, reverificada na abertura.
    """
    body = {k: v for k, v in state.items()
            if k not in ("checksum", "mac")}
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(
        ("C4AutoCenter-licenca-checksum-v3\x1f" + canonical)
        .encode("utf-8")).hexdigest()


def _legacy_state_mac(state: dict) -> str:
    """Selo antigo (pré-3R), aceito só para migrar estados existentes.

    A chave derivava de informação pública do aplicativo, portanto
    qualquer pessoa podia recalculá-lo: ele nunca foi proteção
    criptográfica e não é usado para confiar em estado novo.
    """
    body = {k: v for k, v in state.items() if k != "mac"}
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False)
    key = hashlib.sha256(b"C4AutoCenter-licenca-v1" + PUBLIC_KEY).digest()
    return hmac.new(key, canonical.encode("utf-8"),
                    hashlib.sha256).hexdigest()


def _seal(state: dict) -> dict:
    sealed = {k: v for k, v in state.items() if k != "mac"}
    sealed["checksum"] = _state_checksum(sealed)
    return sealed


def _checksum_ok(state) -> bool:
    if not isinstance(state, dict):
        return False
    if "checksum" in state:
        return hmac.compare_digest(
            str(state.get("checksum")), _state_checksum(state))
    if "mac" in state:  # estado antigo, para migração
        return hmac.compare_digest(
            str(state.get("mac")), _legacy_state_mac(state))
    return False


def _state_fields_ok(state) -> bool:
    """Valida formato/coerência dos campos não assinados do estado."""
    if not isinstance(state, dict):
        return False
    try:
        normalize_install_code(state.get("install_code") or "")
    except ValidationError:
        return False
    if state.get("v") not in (1, 2, 3, None):
        return False
    for field in ("trial_start", "last_seen", "activated_at",
                  "device_bound_at", "transfer_prepared_at"):
        value = state.get(field)
        if value in (None, ""):
            continue
        if not isinstance(value, str):
            return False
        try:
            datetime.fromisoformat(value)
        except ValueError:
            return False
    if not state.get("trial_start"):
        return False
    for field in ("activated_workshop", "activation_code",
                  "transfer_from"):
        if state.get(field) not in (None, "") and \
                not isinstance(state.get(field), str):
            return False
    components = state.get("device_components")
    if components not in (None, {}):
        if not isinstance(components, dict):
            return False
        for name, digest in components.items():
            if name not in DEVICE_COMPONENT_WEIGHTS:
                return False
            text = str(digest).strip().casefold()
            if len(text) != 64 or any(
                    c not in "0123456789abcdef" for c in text):
                return False
    return True


# ---------------------------------------------------------------------------
# Proteção do estado em repouso (DPAPI no Windows)
# ---------------------------------------------------------------------------
class _DpapiProtector:
    """Protege bytes com o DPAPI do usuário atual do Windows.

    Copiar o estado protegido para outro computador ou outro usuário
    do Windows não permite abri-lo. Quem está logado como o mesmo
    usuário ainda pode proteger um estado forjado: é barreira contra
    cópia/edição casual, não prova de origem.
    """

    def _crypt(self, data: bytes, protect: bool):
        import ctypes
        from ctypes import wintypes

        class _Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD),
                        ("pbData", ctypes.POINTER(ctypes.c_byte))]

        buffer = ctypes.create_string_buffer(data, len(data))
        source = _Blob(len(data), ctypes.cast(
            buffer, ctypes.POINTER(ctypes.c_byte)))
        dest = _Blob()
        crypt32 = ctypes.windll.crypt32
        func = (crypt32.CryptProtectData if protect
                else crypt32.CryptUnprotectData)
        if not func(ctypes.byref(source), None, None, None, None, 0,
                    ctypes.byref(dest)):
            raise OSError("DPAPI recusou a operação")
        try:
            return ctypes.string_at(dest.pbData, dest.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(dest.pbData)

    def protect(self, data: bytes) -> bytes:
        return self._crypt(data, True)

    def unprotect(self, data: bytes) -> bytes:
        return self._crypt(data, False)


def _default_state_protector():
    return _DpapiProtector() if os.name == "nt" else None


class LicenseProtectionError(ValidationError):
    """Falha ao gravar o estado da licença com a proteção exigida.

    Levantada em vez de gravar o estado desprotegido: quando há
    protetor habilitado (DPAPI no Windows) e ele falha, nenhum
    espelho é sobrescrito e o estado anterior permanece íntegro.
    """


class LicenseMirrorError(LicenseProtectionError):
    """Falha em um ou mais espelhos do estado da licença (Fase 3R3).

    ``updated_mirrors``: espelhos que receberam o estado novo.
    ``failed_mirrors``: espelhos que mantiveram o estado anterior.
    A operação não é dada como concluída; a próxima gravação
    bem-sucedida regrava todos os espelhos e realinha a divergência.
    """

    def __init__(self, message, updated_mirrors=(), failed_mirrors=()):
        super().__init__(message)
        self.updated_mirrors = tuple(updated_mirrors)
        self.failed_mirrors = tuple(failed_mirrors)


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
        # Falha de gravação no Registro sobe (Fase 3R3): quem chama
        # registra o erro do espelho em vez de engoli-lo em silêncio.
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                              r"Software\C4AutoCenter") as key:
            winreg.SetValueEx(key, "Licenca", 0, winreg.REG_SZ, text)


class LicenseManager:
    """Controla o teste de 7 dias e a ativação permanente.

    state_dir: pasta de dados (onde fica licenca.json).
    db: Database opcional para o espelho no banco (settings).
    registry: objeto com read()/write(text) ou None (padrão: registro do
        Windows quando o sistema é Windows).
    now_fn: relógio injetável para testes.
    install_code: só para testes/migração, ao criar um estado novo.
    device_components/device_provider: impressões do dispositivo
        (testes injetam outro computador); padrão lê esta máquina.
    state_protector: objeto protect/unprotect para o estado em repouso
        (padrão: DPAPI no Windows, texto com checksum fora dele).
    """

    def __init__(self, state_dir, db=None, registry="auto", now_fn=None,
                 install_code=None, device_components=None,
                 device_provider=None, state_protector="auto"):
        self.state_dir = state_dir
        self.db = db
        self.now_fn = now_fn or datetime.now
        if device_components is not None:
            self.device_components = _normalize_device_components(
                device_components)
        elif device_provider is not None:
            self.device_components = _normalize_device_components(
                device_provider())
        else:
            self.device_components = collect_device_components()
        self.device_mismatch = False
        self.device_migrated = False
        if registry == "auto":
            registry = _WindowsRegistryStore() if os.name == "nt" else None
        self.registry = registry
        self.state_protector = (_default_state_protector()
                                if state_protector == "auto"
                                else state_protector)
        self.state_unreadable = False
        # Erro da última tentativa de gravar o estado (proteção ou
        # disco); None quando a última gravação deu certo. Exposto em
        # status() para a tela avisar sem derrubar o sistema.
        self.persist_error = None
        # Erro por espelho ('arquivo'/'registro'/'banco'), exposto em
        # status(): divergência parcial nunca fica silenciosa (3R3).
        self.mirror_errors = {}
        self._preserve_mirrors = False
        self.first_run = False
        self.tampered = False
        self.state = self._load_or_create(install_code)
        self._touch()

    # ----- leitura/escrita dos espelhos -----
    @property
    def file_path(self):
        return os.path.join(self.state_dir, LICENSE_FILENAME)

    def _encode_state_text(self) -> str:
        sealed = _seal(self.state)
        self.state = sealed
        text = json.dumps(sealed, ensure_ascii=False)
        if self.state_protector is None:
            # Fora do Windows não há DPAPI: texto com checksum é o
            # formato definido para esse ambiente, não um rebaixamento.
            return text
        try:
            protected = self.state_protector.protect(text.encode("utf-8"))
        except Exception as exc:
            # Proteção habilitada e falhou: nunca devolver o estado em
            # texto simples para ser gravado (Fase 3R2).
            raise LicenseProtectionError(
                "Não foi possível proteger o estado da licença neste "
                "computador (falha da proteção do Windows). Nada foi "
                "gravado e a licença anterior foi preservada. Feche e "
                "abra o sistema de novo; se continuar, fale com o "
                "vendedor antes de ativar ou transferir a licença."
            ) from exc
        if not protected:
            raise LicenseProtectionError(
                "A proteção do estado da licença devolveu um resultado "
                "vazio neste computador. Nada foi gravado e a licença "
                "anterior foi preservada.")
        return json.dumps({
            "v": 3, "protected": "dpapi",
            "data": base64.b64encode(protected).decode("ascii"),
        }, ensure_ascii=False)

    def _decode_state_text(self, text):
        """Texto persistido -> estado; None se ilegível/adulterado."""
        try:
            parsed = json.loads(text)
        except Exception:
            return None
        if isinstance(parsed, dict) and parsed.get("protected"):
            if self.state_protector is None:
                return None
            try:
                raw = self.state_protector.unprotect(
                    base64.b64decode(parsed.get("data") or "",
                                     validate=True))
                parsed = json.loads(raw.decode("utf-8"))
            except Exception:
                return None
        return parsed if isinstance(parsed, dict) else None

    def _read_candidates(self):
        candidates = []  # (prioridade, origem, estado)
        texts = []
        try:
            with open(self.file_path, encoding="utf-8") as handle:
                texts.append((0, "arquivo", handle.read()))
        except FileNotFoundError:
            pass
        except Exception as exc:
            self.mirror_errors["arquivo"] = (
                f"Não foi possível ler o espelho da licença em "
                f"arquivo: {exc}")
        if self.registry is not None:
            try:
                text = self.registry.read()
                if text:
                    texts.append((1, "registro", text))
            except Exception as exc:
                self.mirror_errors["registro"] = (
                    f"Não foi possível ler o espelho da licença no "
                    f"Registro do Windows: {exc}")
        if self.db is not None:
            try:
                text = self.db.get_settings().get(DB_MIRROR_KEY)
                if text:
                    texts.append((2, "banco", text))
            except Exception as exc:
                self.mirror_errors["banco"] = (
                    f"Não foi possível ler o espelho da licença no "
                    f"banco de dados: {exc}")
        for prio, origem, text in texts:
            state = self._decode_state_text(text)
            if state is None:
                # Estado existe mas não abre (cópia de outro
                # computador/usuário ou adulteração do texto protegido).
                self.state_unreadable = True
                continue
            if state.get("install_code"):
                candidates.append((prio, origem, state))
        return candidates

    def _refresh_persist_error(self):
        self.persist_error = (
            "; ".join(self.mirror_errors[name]
                      for name in ("arquivo", "registro", "banco")
                      if name in self.mirror_errors) or None)

    def _persist(self):
        """Grava o estado nos espelhos sem falha silenciosa (3R3).

        A codificação (com proteção, quando habilitada) acontece antes
        de tocar em qualquer espelho: se ela falhar, arquivo, registro
        e banco mantêm o estado anterior válido e o erro sobe claro.
        O arquivo é o primeiro espelho: se ele falhar, os demais não
        são tocados. Registro e banco são tentados mesmo se um deles
        falhar; toda falha fica em ``mirror_errors``/``persist_error``
        e sobe como ``LicenseMirrorError`` com os espelhos atualizados
        e os que mantiveram o estado anterior. A próxima gravação
        bem-sucedida regrava todos e realinha a divergência; na
        abertura, a fusão conservadora dos espelhos continua valendo.
        """
        try:
            text = self._encode_state_text()
        except LicenseProtectionError as exc:
            self.persist_error = str(exc)
            raise
        tmp_path = self.file_path + ".tmp"
        try:
            os.makedirs(self.state_dir, exist_ok=True)
            with open(tmp_path, "w", encoding="utf-8") as handle:
                handle.write(text)
            os.replace(tmp_path, self.file_path)
        except OSError as exc:
            try:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            except OSError:
                pass
            message = (
                "Não foi possível gravar o estado da licença na pasta "
                "de dados. Nada foi alterado e a licença anterior foi "
                "preservada. Verifique espaço em disco e permissões "
                "da pasta e tente de novo.")
            self.mirror_errors["arquivo"] = message
            self._refresh_persist_error()
            raise LicenseMirrorError(
                message, updated_mirrors=(),
                failed_mirrors=("arquivo",)) from exc
        self.mirror_errors.pop("arquivo", None)
        updated = ["arquivo"]
        failed = []
        if self.registry is not None:
            try:
                self.registry.write(text)
            except Exception as exc:
                failed.append("registro")
                self.mirror_errors["registro"] = (
                    "Não foi possível gravar o espelho da licença no "
                    "Registro do Windows; esse espelho manteve o "
                    f"estado anterior ({exc}).")
            else:
                updated.append("registro")
                self.mirror_errors.pop("registro", None)
        if self.db is not None:
            error = self._write_db_mirror(text)
            if error:
                failed.append("banco")
                self.mirror_errors["banco"] = error
            else:
                updated.append("banco")
                self.mirror_errors.pop("banco", None)
        self._refresh_persist_error()
        if failed:
            raise LicenseMirrorError(
                "O estado da licença não foi gravado em todos os "
                "espelhos (atualizados: "
                + ", ".join(updated)
                + "; com falha: " + ", ".join(failed)
                + "). A operação não é dada como concluída; os "
                "espelhos com falha mantiveram o estado anterior e "
                "serão realinhados na próxima gravação bem-sucedida. "
                "Se continuar, fale com o vendedor.",
                updated_mirrors=updated, failed_mirrors=failed)

    def _write_db_mirror(self, text):
        """Grava o espelho no banco; devolve a mensagem de erro ou None."""
        try:
            self.db.save_settings({DB_MIRROR_KEY: text})
        except Exception as exc:
            return (
                "Não foi possível atualizar o espelho da licença no "
                "banco de dados; esse espelho manteve o estado "
                f"anterior ({exc}).")
        return None

    def sync_db_mirror(self):
        """Regrava o espelho no banco (ex.: depois de restaurar backup).

        Falha de proteção ou de gravação sobe como erro claro e fica
        registrada em ``mirror_errors``/``persist_error``: o espelho
        antigo no banco não é substituído por texto simples nem a
        falha é engolida em silêncio.
        """
        if self.db is None:
            return
        try:
            text = self._encode_state_text()
        except LicenseProtectionError as exc:
            self.persist_error = str(exc)
            raise
        error = self._write_db_mirror(text)
        if error:
            self.mirror_errors["banco"] = error
            self._refresh_persist_error()
            raise LicenseMirrorError(
                error + " Tente de novo e, se continuar, fale com o "
                "vendedor.",
                updated_mirrors=(), failed_mirrors=("banco",))
        self.mirror_errors.pop("banco", None)
        self._refresh_persist_error()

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
        valid = [(p, o, s) for p, o, s in candidates
                 if _checksum_ok(s) and _state_fields_ok(s)]
        if not candidates and self.state_unreadable:
            # Havia estado gravado, mas nenhum espelho abre neste
            # computador/usuário (cópia protegida de outra máquina ou
            # adulteração). Trava sem apagar dados; ativar com código
            # do vendedor para o novo código de instalação destrava.
            self.tampered = True
            # Não sobrescrever os espelhos: eles podem ser a licença
            # legítima de outro computador/usuário.
            self._preserve_mirrors = True
            return {
                "v": 3,
                "install_code": (normalize_install_code(install_code)
                                 if install_code else new_install_code()),
                "trial_start": now.isoformat(timespec="seconds"),
                "last_seen": now.isoformat(timespec="seconds"),
                "activated_workshop": "",
                "activated_at": "",
                "activation_code": "",
                "device_components": dict(self.device_components),
                "device_bound_at": now.isoformat(timespec="seconds"),
            }
        if not candidates:
            self.first_run = True
            return {
                "v": 3,
                "install_code": (normalize_install_code(install_code)
                                 if install_code else new_install_code()),
                "trial_start": now.isoformat(timespec="seconds"),
                "last_seen": now.isoformat(timespec="seconds"),
                "activated_workshop": "",
                "activated_at": "",
                "activation_code": "",
                "device_components": dict(self.device_components),
                "device_bound_at": now.isoformat(timespec="seconds"),
            }
        if not valid:
            # Estado existe mas checksum/campos não conferem: edição
            # manual ou corrupção detectada (checksum não é prova).
            # Mantém o código da instalação para a ativação continuar
            # possível, mas o sistema fica travado até ativar.
            self.tampered = True
            _prio, _origem, state = sorted(candidates)[0]
            return {
                "v": 3,
                "install_code": state.get("install_code") or new_install_code(),
                "trial_start": state.get("trial_start") or now.isoformat(
                    timespec="seconds"),
                "last_seen": state.get("last_seen") or now.isoformat(
                    timespec="seconds"),
                "activated_workshop": "",
                "activated_at": "",
                "activation_code": "",
                "device_components": _normalize_device_components(
                    state.get("device_components")),
                "device_bound_at": state.get("device_bound_at") or "",
            }
        # Base: ativado verificado primeiro; depois o teste mais antigo;
        # depois a origem mais confiável (arquivo > registro > banco).
        def sort_key(item):
            prio, _origem, state = item
            stored = state.get("device_components")
            device_ok = (not stored or device_match(
                stored, self.device_components)[2])
            return (0 if device_ok else 1,
                    0 if self._activation_verified(state) else 1,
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
        stored_device = _normalize_device_components(
            base.get("device_components"))
        if not stored_device:
            # Migração da Fase 3: estado antigo, sem vínculo, vincula o
            # dispositivo da primeira abertura sem travar cliente legítimo
            # (ativado ou em teste). A partir daqui a cópia simples trava.
            base["v"] = 3
            base["device_components"] = dict(self.device_components)
            base["device_bound_at"] = now.isoformat(timespec="seconds")
            self.device_migrated = True
        elif device_match(stored_device, self.device_components)[2]:
            # Dispositivo aceito: componentes que mudaram de forma comum
            # (nome, usuário, rede, um componente forte) são atualizados
            # gradualmente para a próxima abertura.
            merged = dict(stored_device)
            merged.update(self.device_components)
            base["device_components"] = merged
            base["v"] = 3
        else:
            # Cópia em outro computador: não revincula, não atualiza os
            # espelhos e trava até a transferência legítima.
            base["device_components"] = stored_device
            self.device_mismatch = True
        return base

    def _touch(self, raise_on_error=False):
        """Atualiza last_seen e regrava os espelhos.

        Na abertura (raise_on_error=False) uma falha de proteção/disco
        não derruba o sistema nem perde a licença: fica registrada em
        ``persist_error`` e a próxima gravação bem-sucedida limpa.
        Em ação explícita (ativar/transferir) o erro sobe para a tela.
        """
        if self.device_mismatch or self._preserve_mirrors:
            return True
        now = self.now_fn()
        last_seen = self._parse_dt(self.state.get("last_seen"))
        if last_seen is None or now > last_seen:
            self.state["last_seen"] = now.isoformat(timespec="seconds")
        try:
            self._persist()
        except LicenseProtectionError as exc:
            self.persist_error = str(exc)
            if raise_on_error:
                raise
            return False
        return True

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
        return (not self.device_mismatch
                and bool(self.state.get("activation_code"))
                and self._activation_verified(self.state))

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
            "device_mismatch": self.device_mismatch,
            "device_migrated": self.device_migrated,
            "persist_error": self.persist_error or "",
            "mirror_errors": dict(self.mirror_errors),
        }
        if self.device_mismatch:
            result["state"] = "dispositivo"
            return result
        if self.is_activated:
            result["state"] = "ativado"
            return result
        if (self.tampered or trial_start > now + timedelta(days=1)
                or last_seen < trial_start - timedelta(days=1)):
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
        return self.status()["state"] in (
            "vencido", "relogio", "adulterado", "dispositivo")

    def activate(self, code: str) -> str:
        """Ativa permanentemente com o código do vendedor. Devolve a oficina."""
        if self.device_mismatch:
            raise ValidationError(
                "Esta licença pertence a outro computador. Para usar "
                "neste, faça a transferência: gere o novo código desta "
                "instalação e peça um novo código de ativação ao vendedor.")
        workshop = verify_activation_code(code, self.install_code)
        previous_state = dict(self.state)
        previous_tampered = self.tampered
        previous_preserve = self._preserve_mirrors
        self._preserve_mirrors = False
        self.state["activated_workshop"] = workshop
        self.state["activated_at"] = self.now_fn().isoformat(timespec="seconds")
        self.state["activation_code"] = "".join(str(code).upper().split())
        self.tampered = False
        try:
            self._touch(raise_on_error=True)
        except LicenseMirrorError as exc:
            if not exc.updated_mirrors:
                # Nenhum espelho recebeu a ativação: desfaz a mutação.
                self.state = previous_state
                self.tampered = previous_tampered
                self._preserve_mirrors = previous_preserve
            # Com atualização parcial, o estado assinado já chegou a
            # algum espelho: manter em memória, erro exposto e
            # realinhamento na próxima gravação — sem dar a operação
            # como concluída para a interface.
            raise
        except LicenseProtectionError:
            # Ativação não gravada protegida não vale como concluída:
            # desfaz a mutação e avisa; os espelhos seguem anteriores.
            self.state = previous_state
            self.tampered = previous_tampered
            self._preserve_mirrors = previous_preserve
            raise
        return workshop


    def prepare_transfer(self) -> str:
        """Transferência legítima para este computador (A4).

        Gera um novo código de instalação vinculado a este dispositivo,
        preservando dados (o banco não é tocado) e o início do teste
        original — não concede teste novo nem reaproveita a ativação
        antiga. O cliente envia o novo código ao vendedor e ativa com
        o código novo. Devolve o novo código da instalação.
        """
        now = self.now_fn()
        previous = self.state.get("install_code") or ""
        previous_state = dict(self.state)
        previous_flags = (self.device_mismatch, self.tampered,
                          self._preserve_mirrors)
        self.state = {
            "v": 3,
            "install_code": new_install_code(),
            "trial_start": self.state.get("trial_start")
            or now.isoformat(timespec="seconds"),
            "last_seen": now.isoformat(timespec="seconds"),
            "activated_workshop": "",
            "activated_at": "",
            "activation_code": "",
            "device_components": dict(self.device_components),
            "device_bound_at": now.isoformat(timespec="seconds"),
            "transfer_from": previous,
            "transfer_prepared_at": now.isoformat(timespec="seconds"),
        }
        self.device_mismatch = False
        self.tampered = False
        self._preserve_mirrors = False
        try:
            self._touch(raise_on_error=True)
        except LicenseMirrorError as exc:
            if not exc.updated_mirrors:
                self.state = previous_state
                (self.device_mismatch, self.tampered,
                 self._preserve_mirrors) = previous_flags
            raise
        except LicenseProtectionError:
            self.state = previous_state
            (self.device_mismatch, self.tampered,
             self._preserve_mirrors) = previous_flags
            raise
        return self.install_code
