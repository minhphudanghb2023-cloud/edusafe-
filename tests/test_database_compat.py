import os
import tempfile
import unittest

import database


class DatabaseCompatibilityTests(unittest.TestCase):
    def test_sqlite_placeholders_inside_literals_are_preserved(self):
        query = """SELECT '?' AS question, "quoted?" FROM example WHERE id=? AND note='it''s ?'"""

        self.assertEqual(
            database._replace_sqlite_placeholders(query),
            """SELECT '?' AS question, "quoted?" FROM example WHERE id=%s AND note='it''s ?'""",
        )

    def test_postgres_schema_uses_serial_primary_keys(self):
        class CaptureCursor:
            statement = None

            def execute(self, statement):
                self.statement = statement

        previous_backend = database.USING_POSTGRES
        cursor = CaptureCursor()
        try:
            database.USING_POSTGRES = True
            database._execute_schema(cursor, "CREATE TABLE example (id INTEGER PRIMARY KEY AUTOINCREMENT)")
        finally:
            database.USING_POSTGRES = previous_backend

        self.assertEqual(cursor.statement, "CREATE TABLE example (id SERIAL PRIMARY KEY)")

    def test_sqlite_user_and_upsert_operations(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            previous_path = database.DB_PATH
            previous_backend = database.USING_POSTGRES
            database.DB_PATH = os.path.join(temp_dir, "test.db")
            database.USING_POSTGRES = False
            try:
                database.init_db()
                user_id = database.create_user(
                    "compat_test_user",
                    "compat-test@example.invalid",
                    "test-hash",
                    "Compatibility Test",
                    "student",
                )
                self.assertGreater(user_id, 0)
                self.assertEqual(database.get_user_by_id(user_id)["username"], "compat_test_user")

                database.save_config("compat-test-key", "first")
                database.save_config("compat-test-key", "second")
                self.assertEqual(database.get_config("compat-test-key"), "second")

                database.save_quiz_score(user_id, 3, 5)
                database.save_quiz_score(user_id, 4, 5)
                self.assertEqual(database.get_quiz_score(user_id), {"score": 4, "total": 5})
            finally:
                database.DB_PATH = previous_path
                database.USING_POSTGRES = previous_backend

    def test_backup_import_uses_portable_conflict_handling(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            previous_path = database.DB_PATH
            previous_backend = database.USING_POSTGRES
            database.DB_PATH = os.path.join(temp_dir, "import.db")
            database.USING_POSTGRES = False
            try:
                database.init_db()
                from backup import import_data

                result = import_data({
                    "data": {
                        "users": [{
                            "id": 42,
                            "username": "restore_test",
                            "email": "restore-test@example.invalid",
                            "password_hash": "test-hash",
                            "full_name": "Restore Test",
                            "role": "student",
                        }],
                        "mood_logs": [{
                            "id": 101,
                            "user_id": 42,
                            "mood": "calm",
                            "created_at": "2026-01-02 03:04:05",
                        }],
                        "mood_archive": [],
                        "reports": [{
                            "id": 201,
                            "user_id": 42,
                            "report_type": "other",
                            "created_at": "2026-01-02 03:04:05",
                        }],
                    }
                })

                self.assertTrue(result["success"])
                self.assertEqual(result["imported"], {"users": 1, "mood_logs": 1, "reports": 1})
            finally:
                database.DB_PATH = previous_path
                database.USING_POSTGRES = previous_backend


if __name__ == "__main__":
    unittest.main()
