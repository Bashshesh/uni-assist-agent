from io import BytesIO
from unittest.mock import patch

from django.test import TestCase, override_settings
from langchain_core.messages import AIMessage
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from .index import ingest, split_page
from .models import Chunk, Source
from .search import retrieve


def pdf(*pages):
    output = BytesIO()
    writer = PdfWriter()
    for line in pages:
        page = writer.add_blank_page(595, 842)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
        })
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 40 700 Td ({line}) Tj ET".encode())
        page[NameObject("/Contents")] = writer.add_object(stream) if hasattr(writer, "add_object") else writer._add_object(stream)
    writer.write(output)
    output.seek(0)
    return output


@override_settings(RAG_MODE="keyword")
class KnowledgeTests(TestCase):
    def ask(self, query):
        return self.client.post("/api/chat/", {"message": query}, content_type="application/json").json()

    def test_overlap(self):
        chunks = list(split_page("abc " * 400))
        self.assertTrue(all(len(item) <= 420 for item in chunks))
        self.assertIn(chunks[1][:65], chunks[0])

    def test_replacement(self):
        ingest(pdf("Transcript", "Language certificate"), "Guide")
        self.assertEqual(retrieve("certificate")[0]["page"], 2)
        ingest(pdf("Passport"), "Guide")
        self.assertEqual(Source.objects.count(), 1)
        self.assertEqual(Chunk.objects.count(), 1)
        self.assertEqual(retrieve("certificate"), [])
        with self.assertRaises(ValueError):
            ingest(pdf(""), "Guide")
        self.assertEqual(retrieve("Passport")[0]["page"], 1)

    @patch("apps.chatbot.services.ChatGoogleGenerativeAI")
    def test_citations(self, llm):
        ingest(pdf("Housing", "Submit transcript"), "Guide", "https://example.org/a.pdf")
        invoke = llm.return_value.invoke
        invoke.return_value = AIMessage(content="Submit transcript [1]")
        data = self.ask("Transcript")
        self.assertEqual(data["mode"], "rag")
        self.assertEqual(data["sources"][0]["page"], 2)
        self.assertIn("Submit transcript", invoke.call_args.args[0][-1].content)
        self.assertNotIn("Housing", invoke.call_args.args[0][-1].content)
        for reply in ("Made up [9]", "NO_EVIDENCE", "No citation"):
            invoke.return_value = AIMessage(content=reply)
            self.assertEqual(self.ask("Transcript")["mode"], "no_match")

    @patch("apps.chatbot.services.ChatGoogleGenerativeAI")
    def test_no_match(self, llm):
        ingest(pdf("Transcript"), "Guide")
        self.assertEqual(self.ask("Parking")["mode"], "no_match")
        llm.assert_not_called()

    @patch("apps.chatbot.services.ChatGoogleGenerativeAI")
    def test_empty_database(self, llm):
        llm.return_value.invoke.return_value = AIMessage(content="Hi")
        self.assertEqual(self.ask("Hello")["mode"], "general")

    @override_settings(RAG_MODE="semantic", RAG_MIN_SCORE=0.45)
    @patch("apps.knowledge.index.embed")
    @patch("apps.knowledge.search.embed")
    def test_cosine(self, query_embed, document_embed):
        a, b = [1., 0.] + [0.] * 382, [0., 1.] + [0.] * 382
        document_embed.return_value = [a, b]
        query_embed.return_value = [b]
        ingest(pdf("Parking", "Transcript"), "Demo")
        self.assertEqual([s["page"] for s in retrieve("Оценки")], [2])

    def test_admin_upload(self):
        from django.contrib.auth import get_user_model
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.urls import reverse
        url = reverse("admin:knowledge_import")
        self.assertEqual(self.client.get(url).status_code, 302)
        user = get_user_model().objects.create_superuser(username="tester")
        self.client.force_login(user)
        self.assertContains(self.client.get(url), "PDF")
        file = SimpleUploadedFile("demo.pdf", pdf("University housing").read())
        response = self.client.post(url, {"pdf": file, "title": "Demo"}, follow=True)
        self.assertContains(response, "Demo")
        self.assertEqual(retrieve("Housing")[0]["title"], "Demo")
