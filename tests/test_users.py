"""Testes da v0.6.0: login, CRUD de usuários e proteções de acesso."""
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from c4_auto_center.database import (  # noqa: E402
    Database,
    hash_password,
    verify_password,
)
from c4_auto_center.utils import ValidationError  # noqa: E402


class UsersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "sistema.db")
        self.db = Database(self.db_path)
        self.admin = self.db.create_first_admin(
            "Elizeu Admin", "elizeu", "senha-admin", "senha-admin")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_password_hash_has_salt_and_never_stores_plain_text(self):
        first = hash_password("minha-senha")
        second = hash_password("minha-senha")
        self.assertNotEqual(first, second)  # salt diferente por usuário
        self.assertTrue(first.startswith("pbkdf2-sha256$600000$"))
        self.assertNotIn("minha-senha", first)
        self.assertTrue(verify_password("minha-senha", first))
        self.assertFalse(verify_password("outra-senha", first))
        self.assertFalse(verify_password("minha-senha", "lixo"))
        with open(self.db_path, "rb") as handle:
            self.assertNotIn(b"senha-admin", handle.read())
        public = self.db.list_users()[0]
        self.assertNotIn("password_hash", public)

    def test_first_admin_only_once_and_login_flow(self):
        with self.assertRaises(ValidationError):
            self.db.create_first_admin("Outro", "outro", "123456", "123456")
        user = self.db.authenticate("ELIZEU", "senha-admin")  # caixa livre
        self.assertEqual(user["role"], "admin")
        self.assertTrue(user["last_login_at"])
        with self.assertRaises(ValidationError) as ctx:
            self.db.authenticate("elizeu", "senha-errada")
        self.assertIn("Usuário ou senha incorretos", str(ctx.exception))
        with self.assertRaises(ValidationError):
            self.db.authenticate("ninguem", "senha-admin")
        with self.assertRaises(ValidationError):
            self.db.authenticate("", "")
        with self.assertRaises(ValidationError):
            self.db.authenticate("elizeu", "")

    def test_crud_complete_and_username_unique_case_insensitive(self):
        carlos = self.db.create_user(
            self.admin["id"], "Carlos Silva", "carlos.silva",
            "oficina-2026", "oficina-2026", role="usuario")
        self.assertEqual(carlos["role_label"], "Usuário")
        with self.assertRaises(ValidationError) as ctx:
            self.db.create_user(
                self.admin["id"], "Outro Carlos", "CARLOS.SILVA",
                "oficina-2026", "oficina-2026")
        self.assertEqual(ctx.exception.field, "username")
        updated = self.db.update_user(
            self.admin["id"], carlos["id"], "Carlos S.", "carlos",
            "usuario")
        self.assertEqual((updated["name"], updated["username"]),
                         ("Carlos S.", "carlos"))
        self.db.reset_user_password(
            self.admin["id"], carlos["id"], "nova-senha", "nova-senha")
        with self.assertRaises(ValidationError):
            self.db.authenticate("carlos", "oficina-2026")
        self.assertEqual(
            self.db.authenticate("carlos", "nova-senha")["id"], carlos["id"])
        # Fase 3R: gerenciar usuários exige sessão do administrador.
        self.db.authenticate("elizeu", "senha-admin")
        self.db.set_user_active(self.admin["id"], carlos["id"], False)
        with self.assertRaises(ValidationError) as ctx:
            self.db.authenticate("carlos", "nova-senha")
        self.assertIn("desativado", str(ctx.exception))
        self.db.set_user_active(self.admin["id"], carlos["id"], True)
        self.assertTrue(self.db.authenticate("carlos", "nova-senha"))
        self.db.authenticate("elizeu", "senha-admin")
        self.db.delete_user(self.admin["id"], carlos["id"])
        self.assertIsNone(self.db.get_user(carlos["id"]))

    def test_validation_messages_keep_field(self):
        cases = [
            (("", "valido", "123456", "123456", "usuario"), "name"),
            (("Nome", "com espaço", "123456", "123456", "usuario"), "username"),
            (("Nome", "ab", "123456", "123456", "usuario"), "username"),
            (("Nome", "valido", "12345", "12345", "usuario"), "password"),
            (("Nome", "valido", "oficina-2026", "oficina-2027", "usuario"),
             "password_confirm"),
            (("Nome", "valido", "123456", "123456", "chefe"), "role"),
        ]
        for args, field in cases:
            with self.subTest(field=field, args=args):
                with self.assertRaises(ValidationError) as ctx:
                    self.db.create_user(self.admin["id"], *args)
                self.assertEqual(ctx.exception.field, field)

    def test_only_admin_manages_users(self):
        comum = self.db.create_user(
            self.admin["id"], "Maria", "maria", "oficina-2026", "oficina-2026")
        for action in (
                lambda: self.db.create_user(
                    comum["id"], "X", "xuser", "123456", "123456"),
                lambda: self.db.update_user(
                    comum["id"], comum["id"], "Maria", "maria", "admin"),
                lambda: self.db.reset_user_password(
                    comum["id"], self.admin["id"], "123456", "123456"),
                lambda: self.db.set_user_active(
                    comum["id"], self.admin["id"], False),
                lambda: self.db.delete_user(comum["id"], self.admin["id"]),
                lambda: self.db.create_user(
                    9999, "X", "xuser", "123456", "123456")):
            with self.assertRaises(ValidationError):
                action()

    def test_last_admin_and_self_protections(self):
        with self.assertRaises(ValidationError):
            self.db.delete_user(self.admin["id"], self.admin["id"])
        with self.assertRaises(ValidationError):
            self.db.set_user_active(self.admin["id"], self.admin["id"], False)
        with self.assertRaises(ValidationError):
            self.db.update_user(
                self.admin["id"], self.admin["id"], "Elizeu", "elizeu",
                "usuario")
        segundo = self.db.create_user(
            self.admin["id"], "Segunda Admin", "segunda",
            "oficina-2026", "oficina-2026", role="admin")
        # Com dois admins, rebaixar o outro é permitido...
        self.db.update_user(
            self.admin["id"], segundo["id"], "Segunda", "segunda", "usuario")
        # ...e o admin restante volta a ser protegido.
        with self.assertRaises(ValidationError):
            self.db.delete_user(segundo["id"], self.admin["id"])

    def test_reset_keeps_users_and_backup_carries_them(self):
        self.db.create_client("Cliente Teste")
        self.db.reset_data()
        self.assertEqual(self.db.list_clients(), [])
        self.assertTrue(self.db.authenticate("elizeu", "senha-admin"))
        backup = os.path.join(self.tmp.name, "backup.db")
        self.db.backup_to(backup)
        other = Database(os.path.join(self.tmp.name, "outro.db"))
        try:
            other.restore_from(backup)
            self.assertTrue(other.authenticate("elizeu", "senha-admin"))
        finally:
            other.close()

    def test_migration_from_v051_database_preserves_data(self):
        # Simula banco da v0.5.1: sem tabela users, já com dados.
        old_path = os.path.join(self.tmp.name, "v051.db")
        old = Database(old_path)
        old.create_client("Cliente Antigo", phone="11999990000")
        old.conn.execute("DROP TABLE users")
        old.conn.commit()
        old.close()
        migrated = Database(old_path)
        try:
            self.assertFalse(migrated.has_users())
            self.assertEqual(
                [c["name"] for c in migrated.list_clients()],
                ["Cliente Antigo"])
            admin = migrated.create_first_admin(
                "Dono", "dono", "oficina-2026", "oficina-2026")
            self.assertEqual(admin["role"], "admin")
            self.assertEqual(len(migrated.list_clients()), 1)
        finally:
            migrated.close()
        conn = sqlite3.connect(old_path)
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        conn.close()
        self.assertIn("users", tables)


if __name__ == "__main__":
    unittest.main()
