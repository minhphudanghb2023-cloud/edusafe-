import os
import unittest
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

with patch.dict(os.environ, {"PYTHON_DOTENV_DISABLED": "1", "RENDER_SERVICE_ID": "", "DATABASE_URL": ""}):
    import database
    from auth import create_access_token

    previous_backend = database.USING_POSTGRES
    database.USING_POSTGRES = True
    with patch.object(database, "init_db"), patch.object(database, "archive_yesterday_moods"):
        import app as app_module
    database.USING_POSTGRES = previous_backend


class RiskAlertBehaviorTests(unittest.TestCase):
    user_id = 12345

    def setUp(self):
        self.client = app_module.app.test_client()
        token = create_access_token(self.user_id, "student")
        self.headers = {"Authorization": f"Bearer {token}"}

    def _chat_patches(self, stack, mood_logs, sensitivity="high"):
        stack.enter_context(patch.dict(os.environ, {"AI_MODE": "local"}))
        stack.enter_context(patch.object(app_module.db, "create_session"))
        stack.enter_context(patch.object(app_module.db, "save_message"))
        stack.enter_context(patch.object(app_module.db, "get_session_messages", return_value=[]))
        stack.enter_context(patch.object(app_module.db, "get_mood_logs", return_value=mood_logs))
        stack.enter_context(patch.object(app_module.db, "get_config", return_value=sensitivity))
        stack.enter_context(patch.object(app_module.db, "save_risk_assessment"))
        stack.enter_context(patch.object(app_module.db, "get_user_by_id", return_value={"full_name": "Test Student"}))
        stack.enter_context(patch.object(app_module.ai_brain, "reply", return_value="Local reply"))
        return stack.enter_context(patch.object(app_module.db, "create_alert"))

    def test_strict_sensitivity_alert_label_matches_adjusted_score(self):
        mood_logs = [{
            "safety_score": 55,
            "mood_label": "Buồn bã",
        }]
        with ExitStack() as stack:
            create_alert = self._chat_patches(stack, mood_logs, sensitivity="strict")
            response = self.client.post(
                "/api/chat",
                headers=self.headers,
                json={"message": "xin chào"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["risk"]["score"], 60)
        self.assertIn("Tình trạng tâm lý: Bất ổn.", create_alert.call_args.args[2])

    def test_self_harm_chat_alerts_while_using_local_ai(self):
        with ExitStack() as stack:
            create_alert = self._chat_patches(stack, [])
            response = self.client.post(
                "/api/chat",
                headers=self.headers,
                json={"message": "tôi muốn tự tử"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(response.json["risk"]["score"], 50)
        self.assertTrue(any("Cảnh báo tâm lý" in call.args for call in create_alert.call_args_list))

    def test_self_harm_mood_note_alerts_teacher(self):
        with ExitStack() as stack:
            stack.enter_context(patch.object(app_module.db, "get_mood_logs", return_value=[]))
            stack.enter_context(patch.object(app_module.db, "save_mood_log"))
            stack.enter_context(patch.object(app_module.db, "get_mood_streak", return_value=0))
            stack.enter_context(patch.object(app_module.db, "get_user_by_id", return_value={"full_name": "Test Student"}))
            create_alert = stack.enter_context(patch.object(app_module.db, "create_alert"))
            response = self.client.post(
                "/api/mood",
                headers=self.headers,
                json={"mood": "binhthuong", "note": "tôi muốn tự tử", "period": "sáng"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(any("Cảnh báo tâm lý" in call.args for call in create_alert.call_args_list))

    def test_two_consecutive_sad_days_zero_score_and_create_emergency_alert(self):
        now = datetime.now(timezone(timedelta(hours=7)))
        previous_day = (now.date() - timedelta(days=1)).isoformat()
        yesterday_logs = [{
            "mood": "buon",
            "period": "chiều",
            "created_at": f"{previous_day} 16:00:00",
        }]
        with ExitStack() as stack:
            stack.enter_context(patch.object(app_module.db, "get_mood_logs", return_value=yesterday_logs))
            save_mood_log = stack.enter_context(patch.object(app_module.db, "save_mood_log"))
            stack.enter_context(patch.object(app_module.db, "get_mood_streak", return_value=0))
            stack.enter_context(patch.object(app_module.db, "get_user_by_id", return_value={"full_name": "Test Student"}))
            create_alert = stack.enter_context(patch.object(app_module.db, "create_alert"))
            response = self.client.post(
                "/api/mood",
                headers=self.headers,
                json={"mood": "buon", "note": "", "period": "sáng"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["safety_score"], 0)
        self.assertEqual(save_mood_log.call_args.args[5], 0)
        self.assertEqual(save_mood_log.call_args.args[6], "critical")
        self.assertTrue(any("CẢNH BÁO KHẨN CẤP" in call.args for call in create_alert.call_args_list))

    def test_latest_mood_of_each_day_controls_consecutive_day_rule(self):
        now = datetime.now(timezone(timedelta(hours=7)))
        yesterday = (now.date() - timedelta(days=1)).isoformat()
        two_days_ago = (now.date() - timedelta(days=2)).isoformat()
        existing_logs = [
            {"mood": "vui", "period": "chiều", "created_at": f"{yesterday} 16:00:00"},
            {"mood": "buon", "period": "sáng", "created_at": f"{yesterday} 08:00:00"},
            {"mood": "buon", "period": "chiều", "created_at": f"{two_days_ago} 16:00:00"},
        ]
        with ExitStack() as stack:
            stack.enter_context(patch.object(app_module.db, "get_mood_logs", return_value=existing_logs))
            save_mood_log = stack.enter_context(patch.object(app_module.db, "save_mood_log"))
            stack.enter_context(patch.object(app_module.db, "get_mood_streak", return_value=0))
            create_alert = stack.enter_context(patch.object(app_module.db, "create_alert"))
            response = self.client.post(
                "/api/mood",
                headers=self.headers,
                json={"mood": "binhthuong", "note": "", "period": "sáng"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["safety_score"], 100)
        self.assertEqual(save_mood_log.call_args.args[5], 100)
        self.assertFalse(any("CẢNH BÁO KHẨN CẤP" in call.args for call in create_alert.call_args_list))


if __name__ == "__main__":
    unittest.main()
