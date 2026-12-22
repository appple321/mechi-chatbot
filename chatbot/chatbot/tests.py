import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import ChatMessage, ChatSession, KnowledgeRevision
from .services.knowledge_engine import KnowledgeEngine, knowledge_engine, save_raw_text

User = get_user_model()


class KnowledgeEngineTests(TestCase):
    def test_parses_default_mmc_document(self):
        knowledge_engine.reload()
        stats = knowledge_engine.get_file_stats()
        courses = knowledge_engine.get_suggested_courses()
        self.assertTrue(stats["exists"])
        self.assertEqual(stats["course_count"], 12)
        names = {c["name"] for c in courses}
        for expected in ["BBA", "BIM", "BBS", "MBS", "B.Sc. CSIT", "B.Sc.", "BCA", "BA", "MA English", "MA Nepali", "MA Economics", "MA Anthropology"]:
            self.assertIn(expected, names)

    def test_answers_specific_questions(self):
        knowledge_engine.reload()
        res_bba = knowledge_engine.answer_question("What is the eligibility for BBA?")
        self.assertTrue(res_bba["is_matched"])
        self.assertIn("CMAT", res_bba["answer"])

        res_multi = knowledge_engine.answer_question("What is the eligibility for BBA and BIM?")
        self.assertTrue(res_multi["is_matched"])
        self.assertIn("BBA", res_multi["answer"])
        self.assertIn("BIM", res_multi["answer"])

        res_contact = knowledge_engine.answer_question("What is the campus telephone and email?")
        self.assertTrue(res_contact["is_matched"])
        self.assertIn("023-3452135", res_contact["answer"])
        self.assertIn("info@memc.tu.edu.np", res_contact["answer"])

        res_staff = knowledge_engine.answer_question("Who is the director of BCA?")
        self.assertTrue(res_staff["is_matched"])
        self.assertIn("Raju Poudel", res_staff["answer"])

        res_unknown = knowledge_engine.answer_question("What is the quantum cafeteria menu on Mars?")
        self.assertFalse(res_unknown["is_matched"])

    def test_reloads_when_txt_file_is_edited(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_file = Path(tmpdir) / "campus_info.txt"
            temp_file.write_text("[Library]\nThe campus library opens at 7 AM.\n", encoding="utf-8")
            with override_settings(CAMPUS_INFO_FILE=temp_file):
                engine = KnowledgeEngine()
                first = engine.answer_question("When does the library open?")
                self.assertTrue(first["is_matched"])
                self.assertIn("7 AM", first["answer"])

                temp_file.write_text("[Library]\nThe campus library opens at 6 AM on weekdays.\n", encoding="utf-8")
                second = engine.answer_question("When does the library open?")
                self.assertTrue(second["is_matched"])
                self.assertIn("6 AM", second["answer"])


class ChatbotWebFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="Password123!")
        self.other = User.objects.create_user(username="bob", password="Password123!")
        self.admin = User.objects.create_superuser(username="admin", email="admin@example.com", password="AdminPassword123!")

    def test_requires_login_for_chat_and_history(self):
        self.assertRedirects(self.client.get(reverse("chat")), f"{reverse('login')}?next={reverse('chat')}")
        self.assertRedirects(self.client.get(reverse("history")), f"{reverse('login')}?next={reverse('history')}")

    def test_chat_api_logs_and_traces_user_questions(self):
        self.client.force_login(self.user)
        resp = self.client.post(
            reverse("send_message_api"),
            data=json.dumps({"message": "Tell me about BCA"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["assistant_message"]["is_matched"])
        self.assertIn("126 credit hours", data["assistant_message"]["content"])
        self.assertEqual(ChatMessage.objects.filter(user=self.user, role="user").count(), 1)

        # History is isolated per user.
        self.client.force_login(self.other)
        hist_resp = self.client.get(reverse("history"))
        self.assertNotContains(hist_resp, "Tell me about BCA")

        # Regular user cannot access admin panel.
        self.assertRedirects(self.client.get(reverse("admin_dashboard")), reverse("chat"))

        # Admin can see user question in tracing.
        self.client.force_login(self.admin)
        trace_resp = self.client.get(reverse("admin_tracing"))
        self.assertEqual(trace_resp.status_code, 200)
        self.assertContains(trace_resp, "alice")
        self.assertContains(trace_resp, "Tell me about BCA")

    def test_admin_knowledge_editor_saves_and_restores(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_file = Path(tmpdir) / "campus_info.txt"
            temp_file.write_text("[Notice]\nInitial notice content.\n", encoding="utf-8")
            with override_settings(CAMPUS_INFO_FILE=temp_file):
                knowledge_engine.reload()
                self.client.force_login(self.admin)
                resp = self.client.post(
                    reverse("admin_knowledge"),
                    {"content": "[Notice]\nUpdated notice content about scholarships.\n", "note": "Scholarship update"},
                )
                self.assertRedirects(resp, reverse("admin_knowledge"))
                self.assertIn("scholarships", temp_file.read_text(encoding="utf-8"))
                self.assertEqual(KnowledgeRevision.objects.count(), 1)
