"""Atualização do sistema por pacote assinado (.c4update), 100% offline.

O vendedor gera o pacote com o gerador dele (chave privada); o sistema do
cliente só tem a chave pública e confere a assinatura antes de tocar em
qualquer arquivo. Aplicar a atualização substitui somente os arquivos do
programa: banco de dados, licença/ativação e configurações ficam intactos.
Antes de substituir, guarda backup do banco e cópia da versão atual; se
algo falhar no meio, reverte para a versão anterior.

Formato do pacote (.c4update = zip):
    manifest.json   {"app": "C4AutoCenter", "version": "0.6.0",
                     "created_at": "...", "notes": "...",
                     "files": {"c4_auto_center/app.py": "<sha256>", ...}}
    signature.bin   assinatura Ed25519 dos bytes de manifest.json
    payload/<arquivos do programa>
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime

from . import __version__
from .license import PUBLIC_KEY, ed25519_verify
from .utils import ValidationError

APP_ID = "C4AutoCenter"
PACKAGE_EXTENSION = ".c4update"

# Somente estes arquivos do programa podem vir num pacote de atualização.
# Banco, licença e dados do cliente nunca são tocados.
ALLOWED_FILES = {
    "main.py",
    "docs/GUIA_DO_CLIENTE.md",
    "README.md",
    "LEIA-ME-TESTE.txt",
    "1 - TESTAR com dados de exemplo.bat",
    "2 - ABRIR C4 Auto Center.bat",
}
ALLOWED_PREFIXES = ("c4_auto_center/", "assets/")
ALLOWED_SUFFIXES = (".py", ".md", ".txt", ".bat", ".ico", ".png")
# Ferramenta do vendedor e segredos nunca entram em pacote do cliente,
# mesmo disfarçados dentro de uma pasta permitida (A7).
FORBIDDEN_PATH_PARTS = (
    "chave-privada", "chave_privada", "private-key", "private_key",
    "gerador", "licenca.json", "registro-ativacoes", ".env",
)
FORBIDDEN_CONTENT_MARKERS = (
    b"-----" b"BEGIN", b"PRIVATE" b" KEY-----",
    b"def generate_" b"activation_code", b"def load_" b"seed",
)


def parse_version(text) -> tuple:
    """'0.5.0' -> (0, 5, 0). Levanta ValidationError se inválida."""
    try:
        parts = tuple(int(p) for p in str(text).strip().split("."))
    except (TypeError, ValueError):
        raise ValidationError(
            f"Versão inválida no pacote de atualização: '{text}'.")
    if not parts or any(p < 0 for p in parts):
        raise ValidationError(
            f"Versão inválida no pacote de atualização: '{text}'.")
    return parts


def _path_allowed(path: str) -> bool:
    if not path or path.startswith(("/", "\\")) or ".." in path.split("/"):
        return False
    lowered = path.casefold()
    if any(part in lowered for part in FORBIDDEN_PATH_PARTS):
        return False
    if path in ALLOWED_FILES:
        return True
    return (path.startswith(ALLOWED_PREFIXES)
            and path.endswith(ALLOWED_SUFFIXES)
            and "__pycache__" not in path)


def inspect_package(package_path, current_version=__version__) -> dict:
    """Confere assinatura, versão e lista de arquivos. Não altera nada.

    Devolve o manifesto. Levanta ValidationError com mensagem clara se o
    pacote estiver adulterado, for de versão igual/menor ou incompatível.
    """
    if not package_path or not os.path.isfile(package_path):
        raise ValidationError(
            "Arquivo de atualização não encontrado. Selecione o arquivo "
            ".c4update enviado pelo vendedor.")
    try:
        archive = zipfile.ZipFile(package_path)
    except (zipfile.BadZipFile, OSError):
        raise ValidationError(
            "Este arquivo não é um pacote de atualização válido do "
            "C4 Auto Center (.c4update). Confira se selecionou o arquivo "
            "certo, enviado pelo vendedor.")
    with archive:
        names = set(archive.namelist())
        if "manifest.json" not in names or "signature.bin" not in names:
            raise ValidationError(
                "Pacote de atualização incompleto (sem manifesto ou "
                "assinatura). Peça um novo arquivo ao vendedor.")
        manifest_bytes = archive.read("manifest.json")
        signature = archive.read("signature.bin")
        if not ed25519_verify(PUBLIC_KEY, manifest_bytes, signature):
            raise ValidationError(
                "Assinatura inválida: este pacote não foi gerado pelo "
                "vendedor ou foi adulterado. Nada foi alterado no sistema. "
                "Peça o arquivo de atualização original ao vendedor.")
        try:
            manifest = json.loads(manifest_bytes.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ValidationError(
                "Manifesto do pacote de atualização está danificado. "
                "Peça um novo arquivo ao vendedor.")
        if manifest.get("app") != APP_ID:
            raise ValidationError(
                "Este pacote não é uma atualização do C4 Auto Center.")
        new_version = parse_version(manifest.get("version"))
        current = parse_version(current_version)
        if new_version <= current:
            raise ValidationError(
                f"Este pacote é da versão {manifest.get('version')}, e o "
                f"sistema já está na versão {current_version}. Só é "
                "possível aplicar uma atualização mais nova — nada foi "
                "alterado.")
        files = manifest.get("files") or {}
        if not files:
            raise ValidationError(
                "Pacote de atualização vazio. Peça um novo arquivo ao "
                "vendedor.")
        for path, digest in files.items():
            if not _path_allowed(path):
                raise ValidationError(
                    f"Pacote recusado: contém arquivo não permitido "
                    f"('{path}'). Nada foi alterado.")
            entry = f"payload/{path}"
            if entry not in names:
                raise ValidationError(
                    f"Pacote incompleto: falta o arquivo '{path}'. "
                    "Peça um novo arquivo ao vendedor.")
            payload = archive.read(entry)
            if any(marker in payload
                   for marker in FORBIDDEN_CONTENT_MARKERS):
                raise ValidationError(
                    f"Pacote recusado: contém material proibido "
                    f"('{path}'). Nada foi alterado.")
            actual = hashlib.sha256(payload).hexdigest()
            if actual != digest:
                raise ValidationError(
                    f"Arquivo '{path}' do pacote está adulterado ou "
                    "danificado. Nada foi alterado; peça um novo arquivo "
                    "ao vendedor.")
    manifest["_version_tuple"] = new_version
    return manifest


def _backup_database(db_path, backup_dir, stamp):
    if not db_path or not os.path.isfile(db_path):
        return None
    os.makedirs(backup_dir, exist_ok=True)
    destination = os.path.join(
        backup_dir, f"c4-auto-center-antes-da-atualizacao-{stamp}.db")
    source = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        dest = sqlite3.connect(destination)
        try:
            source.backup(dest)
        finally:
            dest.close()
    finally:
        source.close()
    return destination


def _copy_program_files(install_dir, destination, relative_paths):
    copied = []
    for relative in relative_paths:
        source = os.path.join(install_dir, *relative.split("/"))
        if os.path.isfile(source):
            target = os.path.join(destination, *relative.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(source, target)
            copied.append(relative)
    return copied


def apply_update(package_path, install_dir, db_path=None,
                 current_version=__version__, progress=None,
                 _fail_after=None) -> dict:
    """Aplica o pacote assinado preservando banco, licença e dados.

    Devolve {"version", "backup_db", "backup_program", "files"}.
    Em qualquer falha no meio, reverte os arquivos do programa para a
    versão anterior e levanta ValidationError explicando.
    ``_fail_after`` existe só para os testes simularem uma falha.
    """
    def report(text):
        if progress:
            progress(text)

    manifest = inspect_package(package_path, current_version)
    new_version = manifest["version"]
    files = sorted(manifest["files"])
    install_dir = os.path.abspath(install_dir)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    data_dir = (os.path.dirname(os.path.abspath(db_path))
                if db_path else install_dir)

    report("Fazendo backup do banco de dados...")
    backup_db = _backup_database(
        db_path, os.path.join(data_dir, "backups"), stamp)
    backup_program = os.path.join(
        data_dir, "versoes-anteriores", f"v{current_version}-{stamp}")
    report("Guardando cópia da versão atual para reversão...")
    copied = _copy_program_files(install_dir, backup_program, files)

    staging = tempfile.mkdtemp(prefix="c4-update-")
    replaced = []
    try:
        with zipfile.ZipFile(package_path) as archive:
            for relative in files:
                target = os.path.join(staging, *relative.split("/"))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "wb") as handle:
                    handle.write(archive.read(f"payload/{relative}"))
        for index, relative in enumerate(files):
            report(f"Atualizando {relative} ({index + 1}/{len(files)})...")
            source = os.path.join(staging, *relative.split("/"))
            destination = os.path.join(install_dir, *relative.split("/"))
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            temporary = destination + ".c4novo"
            shutil.copy2(source, temporary)
            os.replace(temporary, destination)
            replaced.append(relative)
            if _fail_after is not None and len(replaced) >= _fail_after:
                raise OSError("falha simulada para teste de reversão")
    except Exception as exc:
        # Reverte tudo que já foi substituído para a versão anterior.
        for relative in replaced:
            saved = os.path.join(backup_program, *relative.split("/"))
            destination = os.path.join(install_dir, *relative.split("/"))
            try:
                if os.path.isfile(saved):
                    shutil.copy2(saved, destination)
                elif os.path.isfile(destination):
                    os.remove(destination)
            except OSError:
                pass
        raise ValidationError(
            "A atualização falhou no meio e o sistema foi revertido para "
            f"a versão {current_version}, sem perder dados. Detalhe: {exc}"
        ) from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    record = {
        "version": new_version,
        "applied_at": datetime.now().isoformat(timespec="seconds"),
        "backup_db": backup_db,
        "backup_program": backup_program if copied else None,
        "files": files,
    }
    # Histórico acumulado de versões aplicadas (Fase 4), além do
    # registro da última atualização.
    history_path = os.path.join(data_dir, "historico-atualizacoes.json")
    history = []
    try:
        with open(history_path, encoding="utf-8") as handle:
            loaded = json.load(handle)
        if isinstance(loaded, list):
            history = loaded
    except (OSError, ValueError):
        history = []
    history.append(record)
    try:
        with open(history_path, "w", encoding="utf-8") as handle:
            json.dump(history, handle, ensure_ascii=False, indent=2)
        with open(os.path.join(data_dir, "ultima-atualizacao.json"), "w",
                  encoding="utf-8") as handle:
            json.dump(record, handle, ensure_ascii=False, indent=2)
    except OSError:
        pass
    report(f"Atualização para a versão {new_version} concluída.")
    return record


def check_update_available(package_path, current_version=__version__):
    """Consulta de disponibilidade sem aplicar nada (Fase 4).

    O modelo é offline: o vendedor envia o arquivo .c4update e o
    sistema confere assinatura, integridade e se é mais novo antes de
    qualquer execução. Devolve {"available", "version", "notes"} ou
    levanta ValidationError se o pacote for inválido/adulterado.
    """
    try:
        manifest = inspect_package(package_path, current_version)
    except ValidationError as exc:
        if "já está na versão" in str(exc):
            return {"available": False, "version": current_version,
                    "notes": ""}
        raise
    return {"available": True, "version": manifest["version"],
            "notes": manifest.get("notes", "")}


def update_history(data_dir) -> list:
    """Histórico de atualizações aplicadas, do mais antigo ao novo."""
    try:
        with open(os.path.join(data_dir, "historico-atualizacoes.json"),
                  encoding="utf-8") as handle:
            loaded = json.load(handle)
        return loaded if isinstance(loaded, list) else []
    except (OSError, ValueError):
        return []
