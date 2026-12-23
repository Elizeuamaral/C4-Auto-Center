"""Testes da v0.5.0: validação com campo, zerar serviços, atualização."""
import hashlib
import json
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from c4_auto_center import updater  # noqa: E402
from c4_auto_center.database import Database  # noqa: E402
from c4_auto_center.utils import (  # noqa: E402
    ValidationError,
    parse_date,
    parse_int,
    parse_money,
    parse_qty,
    parse_time,
)

# --- Ed25519 de teste (chave própria, só para assinar pacotes nos testes) ---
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
    return _Q - x if x % 2 else x


_BY = (4 * _inv(5)) % _Q
_B = (_xrecover(_BY), _BY)


def _edwards(p, q):
    x1, y1 = p
    x2, y2 = q
    t = _D * x1 * x2 * y1 * y2 % _Q
    return ((x1 * y2 + x2 * y1) * _inv(1 + t) % _Q,
            (y1 * y2 + x1 * x2) * _inv(1 - t) % _Q)


def _scalarmult(p, e):
    if e == 0:
        return (0, 1)
    q = _scalarmult(p, e // 2)
    q = _edwards(q, q)
    return _edwards(q, p) if e & 1 else q


def _encode_point(p):
    x, y = p
    bits = [(y >> i) & 1 for i in range(255)] + [x & 1]
    return bytes(sum(bits[i * 8 + j] << j for j in range(8))
                 for i in range(32))


def _hint(data):
    h = hashlib.sha512(data).digest()
    return sum(2 ** i * ((h[i // 8] >> (i % 8)) & 1) for i in range(512))


def _clamp(h):
    return 2 ** 254 + sum(2 ** i * ((h[i // 8] >> (i % 8)) & 1)
                          for i in range(3, 254))


def test_public_key(seed):
    h = hashlib.sha512(seed).digest()
    return _encode_point(_scalarmult(_B, _clamp(h)))


def test_sign(seed, message):
    h = hashlib.sha512(seed).digest()
    a = _clamp(h)
    public = _encode_point(_scalarmult(_B, a))
    r = _hint(h[32:] + message)
    r_point = _encode_point(_scalarmult(_B, r))
    s = (r + _hint(r_point + public + message) * a) % _L
    return r_point + s.to_bytes(32, "little")


TEST_SEED = bytes(range(32))


def build_package(path, version, files, seed=TEST_SEED, notes="teste"):
    manifest = {
        "app": "C4AutoCenter",
        "version": version,
        "created_at": "2026-12-15T00:00:00",
        "notes": notes,
        "files": {name: hashlib.sha256(content).hexdigest()
                  for name, content in files.items()},
    }
    manifest_bytes = json.dumps(
        manifest, ensure_ascii=False, sort_keys=True).encode("utf-8")
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", manifest_bytes)
        archive.writestr("signature.bin", test_sign(seed, manifest_bytes))
        for name, content in files.items():
            archive.writestr(f"payload/{name}", content)
    return path


class ValidationMessagesTest(unittest.TestCase):
    def test_messages_say_field_and_what_can_be_entered(self):
        cases = [
            (lambda: parse_money("abc", "Preço (R$)", field_key="price"),
             "price", "180,00"),
            (lambda: parse_date("32/13/2026", "Data", field_key="date"),
             "date", "dd/mm/aaaa"),
            (lambda: parse_date("", "Data", field_key="date"),
             "date", "dd/mm/aaaa"),
            (lambda: parse_time("25:99", "Hora", field_key="time"),
             "time", "HH:MM"),
            (lambda: parse_int("x", "Duração (min)", minimum=1,
                               field_key="duration"),
             "duration", "60"),
            (lambda: parse_qty("zero"), "qty", "maior que zero"),
        ]
        for func, field, example in cases:
            with self.assertRaises(ValidationError) as ctx:
                func()
            self.assertEqual(ctx.exception.field, field)
            self.assertIn(example, str(ctx.exception))


class ResetServicesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "teste.db")
        self.db = Database(self.path)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_new_install_has_default_catalog(self):
        self.assertGreater(len(self.db.list_services()), 0)

    def test_reset_deleting_services_keeps_catalog_empty(self):
        client = self.db.create_client("Cliente Teste")
        self.db.reset_data(delete_services=True)
        self.assertEqual(self.db.list_services(), [])
        self.assertEqual(self.db.list_clients(), [])
        self.db.close()
        # Reabrir não traz o catálogo de volta.
        self.db = Database(self.path)
        self.assertEqual(self.db.list_services(), [])
        # Cadastrar serviço novo continua funcionando.
        self.db.create_service("Serviço próprio", "Geral", 10000, 30)
        self.assertEqual(len(self.db.list_services()), 1)
        self.assertIsNotNone(client)

    def test_reset_keeping_services_restores_default_catalog(self):
        self.db.reset_data(delete_services=True)
        self.assertEqual(self.db.list_services(), [])
        self.db.reset_data(delete_services=False)
        self.assertGreater(len(self.db.list_services()), 0)
        self.db.close()
        self.db = Database(self.path)
        self.assertGreater(len(self.db.list_services()), 0)


class UpdaterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.install = os.path.join(self.tmp.name, "programa")
        self.data = os.path.join(self.tmp.name, "dados")
        os.makedirs(os.path.join(self.install, "c4_auto_center"))
        os.makedirs(self.data)
        with open(os.path.join(self.install, "main.py"), "w") as fh:
            fh.write("# versao antiga\n")
        with open(os.path.join(
                self.install, "c4_auto_center", "app.py"), "w") as fh:
            fh.write("# app antigo\n")
        self.db_path = os.path.join(self.data, "c4_auto_center.db")
        db = Database(self.db_path)
        self.client = db.create_client("Cliente da Oficina")
        db.close()
        self.license_path = os.path.join(self.data, "licenca.json")
        with open(self.license_path, "w") as fh:
            fh.write('{"ativado": true}')
        self._old_key = updater.PUBLIC_KEY
        updater.PUBLIC_KEY = test_public_key(TEST_SEED)

    def tearDown(self):
        updater.PUBLIC_KEY = self._old_key
        self.tmp.cleanup()

    def _package(self, version="0.6.0", files=None, name="update.c4update"):
        files = files or {
            "main.py": b"# versao nova\n",
            "c4_auto_center/app.py": b"# app novo\n",
        }
        return build_package(os.path.join(self.tmp.name, name), version, files)

    def test_apply_preserves_database_and_license(self):
        package = self._package()
        result = updater.apply_update(
            package, self.install, db_path=self.db_path,
            current_version="0.5.0")
        self.assertEqual(result["version"], "0.6.0")
        with open(os.path.join(self.install, "main.py")) as fh:
            self.assertIn("versao nova", fh.read())
        db = Database(self.db_path)
        self.assertEqual([c["name"] for c in db.list_clients()],
                         ["Cliente da Oficina"])
        db.close()
        with open(self.license_path) as fh:
            self.assertIn("ativado", fh.read())
        self.assertTrue(os.path.isfile(result["backup_db"]))
        self.assertTrue(os.path.isdir(result["backup_program"]))

    def test_same_or_older_version_refused(self):
        for version in ("0.5.0", "0.4.9"):
            package = self._package(version=version,
                                    name=f"u{version}.c4update")
            with self.assertRaises(ValidationError):
                updater.inspect_package(package, "0.5.0")
        with open(os.path.join(self.install, "main.py")) as fh:
            self.assertIn("antiga", fh.read())

    def test_tampered_package_refused(self):
        package = self._package()
        tampered = os.path.join(self.tmp.name, "adulterado.c4update")
        with zipfile.ZipFile(package) as source, \
                zipfile.ZipFile(tampered, "w") as dest:
            for item in source.namelist():
                content = source.read(item)
                if item == "payload/main.py":
                    content = b"# codigo adulterado\n"
                dest.writestr(item, content)
        with self.assertRaises(ValidationError):
            updater.apply_update(tampered, self.install,
                                 db_path=self.db_path,
                                 current_version="0.5.0")
        with open(os.path.join(self.install, "main.py")) as fh:
            self.assertIn("antiga", fh.read())

    def test_wrong_signer_refused(self):
        package = build_package(
            os.path.join(self.tmp.name, "outro.c4update"), "0.6.0",
            {"main.py": b"# outro\n"}, seed=bytes(range(32, 64)))
        with self.assertRaises(ValidationError):
            updater.inspect_package(package, "0.5.0")

    def test_failure_rolls_back(self):
        package = self._package()
        with self.assertRaises(ValidationError):
            updater.apply_update(
                package, self.install, db_path=self.db_path,
                current_version="0.5.0", _fail_after=1)
        with open(os.path.join(self.install, "main.py")) as fh:
            self.assertIn("antiga", fh.read())
        with open(os.path.join(
                self.install, "c4_auto_center", "app.py")) as fh:
            self.assertIn("antigo", fh.read())

    def test_disallowed_path_refused(self):
        package = self._package(files={"c4_auto_center.db": b"roubo"})
        with self.assertRaises(ValidationError):
            updater.inspect_package(package, "0.5.0")


if __name__ == "__main__":
    unittest.main()


class GeneratorCrossTest(unittest.TestCase):
    """Gerador do vendedor -> pacote aceito pelo sistema do cliente.

    Só roda onde o gerador existe (nunca vai no pacote do cliente).
    """

    def test_generator_package_accepted_by_updater(self):
        workspace = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        # Fase 3R: gerador separado das entregas do cliente.
        gerador_dir = os.path.join(
            workspace, "vendedor-somente-elizeu", "c4-gerador-codigos")
        if not os.path.isfile(os.path.join(gerador_dir, "gerador.py")):
            gerador_dir = os.path.join(workspace, "c4-gerador-codigos")
        if not os.path.isfile(os.path.join(gerador_dir, "gerador.py")):
            self.skipTest("gerador do vendedor não presente")
        sys.path.insert(0, gerador_dir)
        try:
            import gerador
        finally:
            sys.path.pop(0)
        seed = gerador.load_seed()
        with tempfile.TemporaryDirectory() as tmp:
            source = os.path.join(tmp, "versao")
            os.makedirs(os.path.join(source, "c4_auto_center"))
            with open(os.path.join(source, "main.py"), "w") as fh:
                fh.write("# nova\n")
            with open(os.path.join(
                    source, "c4_auto_center", "app.py"), "w") as fh:
                fh.write("# app\n")
            output = os.path.join(tmp, "atualizacao.c4update")
            gerador.build_update_package(seed, source, "9.9.9", output,
                                         notes="teste cruzado")
            manifest = updater.inspect_package(output, "0.5.0")
            self.assertEqual(manifest["version"], "9.9.9")
