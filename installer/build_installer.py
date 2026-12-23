"""Gera o instalador Windows do C4 Auto Center (NSIS) neste Linux.

Baixa as ferramentas oficiais com conferência de SHA-256 (NSIS dos
repositórios do Ubuntu; runtime Python da árvore completa oficial do
python.org, que traz Tkinter/Tcl/Tk e sqlite3), poda o runtime, monta a
pasta de staging com o programa e compila
``C4-Auto-Center-Instalador-v<versão>.exe`` a partir de
``installer/C4AutoCenter.nsi``.

O runtime vai privado dentro da pasta do programa (``runtime\\``): o
cliente não instala Python na mão, nada entra no registro/PATH e não
conflita com um Python que ele já tenha. O instalador ainda NÃO é
assinado digitalmente (certificado pendente de decisão do vendedor).

Uso:  python3 installer/build_installer.py [--saida PASTA]
Requer: ar, tar com zstd (para extrair os .deb do NSIS sem sudo).
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = Path(os.environ.get("C4_INSTALLER_CACHE",
                            Path.home() / ".cache" / "c4-installer-tools"))

# Ferramentas oficiais fixadas (versão + SHA-256 conferidos na origem).
NSIS_DEBS = [
    ("https://archive.ubuntu.com/ubuntu/pool/universe/n/nsis/"
     "nsis_3.09-4ubuntu1_amd64.deb",
     "9e061bef1a8b611aeb2ea76d9a3bd7722b960ca1a9dff8e38d2ab51e5a8f5e5b"),
    ("https://archive.ubuntu.com/ubuntu/pool/universe/n/nsis/"
     "nsis-common_3.09-4ubuntu1_all.deb",
     "49471b9debdee4751ebb4caf6b705cc4c678eebfaecefbe56362258893f85859"),
]
# Árvore completa oficial do Python (o "embeddable" não traz Tkinter).
PYTHON_ZIP = (
    "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.zip",
    "8649692de846c56a7189d6dae5c322ab20deb1b5908b6f39426b62a36f39415d",
)
# Fora do runtime: documentação, headers, testes, IDLE, pip e demos.
PRUNE_DIRS = {"Doc", "include", "libs", "Lib/test", "Lib/idlelib",
              "Lib/ensurepip", "Lib/site-packages", "tcl/nmake"}
PRUNE_SUFFIXES = {".lib"}

APP_FILES = ["main.py", "README.md", "LEIA-ME-TESTE.txt",
             "docs/GUIA_DO_CLIENTE.md",
             "1 - TESTAR com dados de exemplo.bat",
             "2 - ABRIR C4 Auto Center.bat"]
APP_DIRS = ["c4_auto_center"]  # assets são gerados da fonte (A6)
# Nunca podem ir no instalador do cliente (A7): nem pelo nome, nem
# disfarçados pelo conteúdo dentro de uma pasta permitida.
FORBIDDEN = ("chave-privada", "chave_privada", "private-key",
             "private_key", "gerador", "licenca.json",
             "registro-ativacoes", ".env")
FORBIDDEN_CONTENT_MARKERS = (
    b"-----" b"BEGIN", b"PRIVATE" b" KEY-----",
    b"def generate_" b"activation_code", b"def load_" b"seed",
)


def assert_customer_safe_tree(root: Path) -> None:
    """Recusa staging com gerador/chave/licença, por nome ou conteúdo."""
    for path in Path(root).rglob("*"):
        if not path.is_file():
            continue
        # Runtime Python oficial: biblioteca padrão contém textos como
        # "BEGIN PRIVATE KEY" (ssl.py) sem ser segredo nosso. A varredura
        # de conteúdo vale para os arquivos do programa; o runtime é
        # conferido pelo SHA-256 do zip oficial.
        if "runtime" in path.relative_to(root).parts:
            continue
        lowered = path.name.lower()
        if any(bad in lowered for bad in FORBIDDEN):
            raise SystemExit(f"Arquivo proibido no staging: {path}")
        if path.suffix.lower() in (".py", ".md", ".txt", ".bat",
                                   ".json", ".ini", ".cfg"):
            content = path.read_bytes()
            if any(marker in content
                   for marker in FORBIDDEN_CONTENT_MARKERS):
                raise SystemExit(
                    f"Conteúdo proibido no staging: {path}")


def download(url: str, sha256: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / url.rsplit("/", 1)[-1]
    if not dest.exists() or hashlib.sha256(dest.read_bytes()).hexdigest() != sha256:
        print(f"Baixando {url}")
        with urllib.request.urlopen(url) as resp, open(dest, "wb") as out:
            shutil.copyfileobj(resp, out)
    got = hashlib.sha256(dest.read_bytes()).hexdigest()
    if got != sha256:
        raise SystemExit(f"SHA-256 não confere para {dest.name}:\n"
                         f"  esperado {sha256}\n  obtido   {got}")
    print(f"OK {dest.name} (sha256 conferido)")
    return dest


def ensure_nsis() -> tuple[Path, Path]:
    """Extrai os .deb do NSIS sem sudo; devolve (makensis, NSISDIR)."""
    root = CACHE / "nsis-root"
    makensis = root / "usr/bin/makensis"
    if not makensis.exists():
        for url, sha in NSIS_DEBS:
            deb = download(url, sha)
            work = CACHE / f"deb-{deb.stem}"
            if work.exists():
                shutil.rmtree(work)
            work.mkdir(parents=True)
            subprocess.run(["ar", "x", str(deb)], cwd=work, check=True)
            data = next(work.glob("data.tar.*"))
            root.mkdir(parents=True, exist_ok=True)
            subprocess.run(["tar", "-xf", str(data), "-C", str(root)],
                           check=True)
    return makensis, root / "usr/share/nsis"


def build_runtime(dest: Path) -> None:
    url, sha = PYTHON_ZIP
    archive = download(url, sha)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if name.endswith("/") or Path(name).suffix in PRUNE_SUFFIXES:
                continue
            if any(name == d or name.startswith(d + "/")
                   for d in PRUNE_DIRS):
                continue
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(zf.read(info))
    required = ["pythonw.exe", "DLLs/_tkinter.pyd", "DLLs/tcl86t.dll",
                "DLLs/tk86t.dll", "DLLs/_sqlite3.pyd",
                "Lib/tkinter/__init__.py", "LICENSE.txt"]
    missing = [r for r in required if not (dest / r).exists()]
    if missing:
        raise SystemExit(f"Runtime incompleto, faltando: {missing}")
    count = sum(1 for p in dest.rglob("*") if p.is_file())
    print(f"Runtime podado: {count} arquivos (Tkinter/sqlite3 presentes)")


def build_staging(staging: Path) -> None:
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    for name in APP_FILES:
        target = staging / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)
    for name in APP_DIRS:
        shutil.copytree(
            ROOT / name, staging / name,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    # Assets gerados deterministicamente da fonte versionada
    # (installer/make_icon.py, só biblioteca padrão): um clone limpo
    # compila sem assets/ prévio e sem Pillow (A6).
    sys.path.insert(0, str(ROOT / "installer"))
    from make_icon import generate_assets
    generate_assets(staging / "assets")
    for required in ("assets/c4-auto-center.ico",
                     "assets/c4-auto-center.png",
                     "docs/GUIA_DO_CLIENTE.md", "main.py"):
        if not (staging / required).exists():
            raise SystemExit(f"Staging incompleto, faltando: {required}")
    assert_customer_safe_tree(staging)
    build_runtime(staging / "runtime")
    assert_customer_safe_tree(staging)


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from c4_auto_center import __version__
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--saida", default=str(ROOT.parent),
                        help="pasta onde gravar o instalador")
    args = parser.parse_args()
    makensis, nsisdir = ensure_nsis()
    staging = CACHE / "staging"
    build_staging(staging)
    outfile = (Path(args.saida).resolve()
               / f"C4-Auto-Center-Instalador-v{__version__}.exe")
    env = dict(os.environ, NSISDIR=str(nsisdir))
    subprocess.run(
        [str(makensis), "-V3", f"-DVERSION={__version__}",
         f"-DSTAGING={staging}", f"-DOUTFILE={outfile}",
         str(ROOT / "installer/C4AutoCenter.nsi")],
        check=True, env=env)
    size = outfile.stat().st_size
    magic = outfile.read_bytes()[:2]
    digest = hashlib.sha256(outfile.read_bytes()).hexdigest()
    checksum = outfile.with_suffix(outfile.suffix + ".sha256")
    checksum.write_text(f"{digest}  {outfile.name}\n", encoding="utf-8")
    print(f"Instalador: {outfile} ({size:,} bytes, magic {magic!r})")
    print(f"SHA-256: {digest} (gravado em {checksum.name})")
    print("AVISO: instalador sem assinatura digital (certificado "
          "pendente de decisão do vendedor).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
