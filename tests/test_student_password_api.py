import os
import unittest
from unittest.mock import patch

with patch.dict(os.environ, {"PYTHON_DOTENV_DISABLED": "1", "RENDER_SERVICE_ID": "", "DATABASE_URL": ""}):
    import database
    from auth import create_access_token, hash_password, verify_password

    previous_backend = database.USING_POSTGRES
    database.USING_POSTGRES = True
    with patch.object(database, "init_db"), patch.object(database, "archive_yesterday_moods"):
        import app as app_module
    database.USING_POSTGRES = previous_backend


class StudentPasswordApiTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        self.student_id = 12345
        self.user = {"id": self.student_id, "password_hash": hash_password("old-password")}
        self.get_user = patch.object(app_module.db, "get_user_by_id", return_value=self.user)
        self.update_password = patch.object(app_module.db, "update_user_password")
        self.get_user.start()
        self.update_password.start()
        self.addCleanup(self.get_user.stop)
        self.addCleanup(self.update_password.stop)

    def _headers(self, role="student"):
        token = create_access_token(self.student_id, role)
        return {"Authorization": f"Bearer {token}"}

    def test_student_can_change_password_after_verifying_current_password(self):
        response = self.client.post(
            "/api/auth/change-password",
            headers=self._headers(),
            json={"current_password": "old-password", "new_password": "new-password"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["success"])
        updated_hash = app_module.db.update_user_password.call_args.args[1]
        self.assertTrue(verify_password("new-password", updated_hash))
        app_module.db.update_user_password.assert_called_once_with(self.student_id, updated_hash)

    def test_wrong_current_password_does_not_update_account(self):
        response = self.client.post(
            "/api/auth/change-password",
            headers=self._headers(),
            json={"current_password": "wrong-password", "new_password": "new-password"},
        )

        self.assertEqual(response.status_code, 403)
        app_module.db.update_user_password.assert_not_called()

    def test_non_student_cannot_use_student_password_endpoint(self):
        response = self.client.post(
            "/api/auth/change-password",
            headers=self._headers(role="teacher"),
            json={"current_password": "old-password", "new_password": "new-password"},
        )

        self.assertEqual(response.status_code, 403)
        app_module.db.get_user_by_id.assert_not_called()

    def test_new_password_must_meet_minimum_length(self):
        response = self.client.post(
            "/api/auth/change-password",
            headers=self._headers(),
            json={"current_password": "old-password", "new_password": "short"},
        )

        self.assertEqual(response.status_code, 400)
        app_module.db.update_user_password.assert_not_called()


if __name__ == "__main__":
    unittest.main()
