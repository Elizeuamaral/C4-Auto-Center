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


class UpdateRollbackError(ValidationError):
    """A atualização falhou E a reversão não foi completa (Fase 4R).

    Carrega o que foi efetivamente recuperado e o que falhou, para a
    interface nunca afirmar que a versão anterior foi restaurada sem
    verificação arquivo a arquivo. As cópias de segurança são
    preservadas para recuperação manual/assistida.
    """

    def __init__(self, message, recovered, failed, backup_program,
                 backup_db):
        super().__init__(message)
        self.recovered = list(recovered)
        self.failed = list(failed)
        self.backup_program = backup_program
        self.backup_db = backup_db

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


def _file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rollback_files(replaced, copied, backup_program, install_dir,
                    fail_for=None):
    """Reverte arquivo a arquivo, verificando cada um (Fase 4R).

    Devolve (recuperados, falhas): ``falhas`` é lista de
    (arquivo, detalhe). Arquivo que existia antes é restaurado da
    cópia de segurança (via temporário + substituição) e conferido
    por SHA-256 contra a cópia; arquivo novo é removido e a remoção
    é conferida. Nenhuma falha é engolida e as cópias de segurança
    nunca são apagadas aqui.
    """
    fail_for = set(fail_for or ())
    recovered, failed = [], []
    for relative in replaced:
        saved = os.path.join(backup_program, *relative.split("/"))
        destination = os.path.join(install_dir, *relative.split("/"))
        temporary = destination + ".c4reversao"
        try:
            if relative in fail_for:
                raise OSError("falha simulada na reversão (teste)")
            if relative in copied:
                if not os.path.isfile(saved):
                    raise OSError(
                        "cópia de segurança do arquivo não encontrada")
                expected = _file_sha256(saved)
                os.makedirs(os.path.dirname(destination), exist_ok=True)
                shutil.copy2(saved, temporary)
                os.replace(temporary, destination)
                if _file_sha256(destination) != expected:
                    raise OSError(
                        "arquivo restaurado não confere com a cópia "
                        "de segurança (SHA-256 diferente)")
            else:
                if os.path.isfile(destination):
                    os.remove(destination)
                if os.path.exists(destination):
                    raise OSError("arquivo novo não pôde ser removido")
            # Resíduo de uma substituição interrompida não fica para
            # trás fingindo ser o programa.
            for residue in (destination + ".c4novo", temporary):
                if os.path.isfile(residue):
                    os.remove(residue)
            recovered.append(relative)
        except OSError as exc:
            failed.append((relative, str(exc)))
            try:
                if os.path.isfile(temporary):
                    os.remove(temporary)
            except OSError:
                pass
    return recovered, failed


def _atomic_write_json(path, data):
    """Grava JSON atomicamente: temporário na mesma pasta, fsync e
    substituição. Em erro, o arquivo anterior fica intacto e a
    exceção sobe — nunca sucesso silencioso (Fase 4R)."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=".c4-historico-", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise


def _record_update_history(data_dir, record):
    """Registra a atualização aplicada; devolve lista de erros.

    Estado da atualização e estado do registro são separados: falha
    aqui NÃO reverte uma atualização já aplicada (reversão insegura),
    mas também não é escondida — quem chama informa a pendência e
    não declara sucesso integral. Histórico anterior ilegível é
    preservado, nunca sobrescrito por uma lista nova.
    """
    errors = []
    history_path = os.path.join(data_dir, "historico-atualizacoes.json")
    history = []
    history_readable = True
    if os.path.isfile(history_path):
        try:
            with open(history_path, encoding="utf-8") as handle:
                loaded = json.load(handle)
            if not isinstance(loaded, list):
                raise ValueError("histórico não é uma lista")
            history = loaded
        except (OSError, ValueError) as exc:
            history_readable = False
            errors.append(
                f"histórico anterior ilegível e preservado sem "
                f"alteração ({exc})")
    if history_readable:
        try:
            _atomic_write_json(history_path, history + [record])
        except OSError as exc:
            errors.append(f"historico-atualizacoes.json: {exc}")
    try:
        _atomic_write_json(
            os.path.join(data_dir, "ultima-atualizacao.json"), record)
    except OSError as exc:
        errors.append(f"ultima-atualizacao.json: {exc}")
    return errors


def apply_update(package_path, install_dir, db_path=None,
                 current_version=__version__, progress=None,
                 _fail_after=None, _fail_rollback_for=None) -> dict:
    """Aplica o pacote assinado preservando banco, licença e dados.

    Devolve {"version", "backup_db", "backup_program", "files",
    "history_saved", "history_error", "complete"}. Em falha no meio,
    reverte verificando cada arquivo: reversão completa levanta
    ValidationError; reversão incompleta levanta UpdateRollbackError
    nomeando o que não foi recuperado, com as cópias de segurança
    preservadas. Falha ao gravar o histórico não reverte a
    atualização aplicada: volta em ``history_error`` com
    ``complete=False``. ``_fail_after``/``_fail_rollback_for`` só
    existem para os testes simularem falhas.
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
        # Reverte tudo que já foi substituído, verificando cada
        # arquivo (Fase 4R): nenhuma falha de recuperação é
        # escondida e as cópias de segurança são preservadas.
        recovered, failed = _rollback_files(
            replaced, set(copied), backup_program, install_dir,
            fail_for=_fail_rollback_for)
        if failed:
            details = "; ".join(
                f"{name} ({detail})" for name, detail in failed)
            raise UpdateRollbackError(
                "A atualização falhou e a recuperação NÃO foi "
                f"completa: {len(recovered)} de {len(replaced)} "
                "arquivos foram verificados de volta na versão "
                f"{current_version}; não recuperados: {details}. "
                "Não afirmamos que o sistema voltou à versão "
                "anterior. As cópias de segurança foram preservadas "
                f"em '{backup_program}'"
                + (f" e o backup do banco em '{backup_db}'"
                   if backup_db else "")
                + ". Não use o sistema até o vendedor conferir a "
                f"instalação. Detalhe da falha original: {exc}",
                recovered, failed, backup_program, backup_db) from exc
        raise ValidationError(
            "A atualização falhou no meio e a reversão foi "
            f"verificada arquivo a arquivo ({len(recovered)} de "
            f"{len(replaced)} recuperados): o sistema está de volta "
            f"à versão {current_version}, sem perder dados. "
            f"Detalhe: {exc}") from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    record = {
        "version": new_version,
        "applied_at": datetime.now().isoformat(timespec="seconds"),
        "backup_db": backup_db,
        "backup_program": backup_program if copied else None,
        "files": files,
    }
    # Histórico acumulado (Fase 4) com gravação atômica e falha
    # exposta (Fase 4R): a atualização já aplicada NÃO é revertida
    # por falha de registro, mas o resultado não é sucesso integral.
    history_errors = _record_update_history(data_dir, record)
    record["history_saved"] = not history_errors
    record["history_error"] = "; ".join(history_errors) or None
    record["complete"] = not history_errors
    if history_errors:
        report(
            f"Atualização para a versão {new_version} aplicada, mas "
            "o histórico de atualizações não pôde ser gravado: "
            + record["history_error"])
    else:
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
