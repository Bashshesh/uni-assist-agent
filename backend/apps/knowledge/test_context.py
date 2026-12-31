from unittest.mock import patch
from django.test import SimpleTestCase, override_settings
from langchain_core.messages import AIMessage
from apps.chatbot.services import get_chat_response
from .context import contextualize, sections


@override_settings(RAG_WEB_SEARCH=False, RAG_ALLOW_GENERAL=True)
class ContextTests(SimpleTestCase):
    def test_followup(self):
        first = "Могу ли я поступить в HAW Kiel?"
        self.assertIn(first, contextualize("Какие дополнительные требования существуют?", first))
        self.assertEqual(contextualize("Что такое DAAD?", first), "Что такое DAAD?")

    def test_multiple(self):
        q = "Как проверить признание моего университета, получить VPD и подтвердить финансирование для визы?"
        self.assertEqual({host for host, _ in sections(q)}, {
            "www.uni-assist.de", "anabin.kmk.org", "www.make-it-in-germany.com"})

    @patch("apps.chatbot.services.evidence", return_value=[])
    @patch("apps.chatbot.services.ChatGoogleGenerativeAI")
    def test_no_unverified_admissions(self, llm, lookup):
        result = get_chat_response("HAW Kiel IELTS 5.0?", [])
        self.assertEqual(result["mode"], "no_match")
        llm.return_value.invoke.assert_not_called()

    @patch("apps.chatbot.services.evidence", return_value=[{"id": 1}])
    @patch("apps.chatbot.services.ChatGoogleGenerativeAI")
    def test_lang(self, llm, lookup):
        invoke = llm.return_value.invoke
        invoke.return_value = AIMessage(content="See [1]")
        get_chat_response("What happens if I have 180 ECTS?", [{"role":"user","content":"Привет"}])
        self.assertIn("Answer in English", invoke.call_args.args[0][0].content)
