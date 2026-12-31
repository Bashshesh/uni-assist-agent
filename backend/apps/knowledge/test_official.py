from unittest.mock import patch
from io import StringIO

from django.test import TestCase, override_settings
from django.core.management import call_command, CommandError

from .index import split_page
from .official import extract, sync, PAGES
from .models import Source
from .search import retrieve

PAGE = PAGES["upload"]
HTML = """<nav><h1>Apply online</h1></nav><h1>Apply online</h1>
<script>bad text</script><h3>Multiple universities?</h3>
<p>Upload your documents in a single place for all of your selected universities.</p>
<p>Check which documents each university requires before submitting an application.</p>
<p>Read instructions about certified copies and the language of your documents.</p>
<p>Applicants should consult the relevant course details for the correct dates.</p>
<p>Submit all of the required documentation before the deadline of your course.</p>
<p>Do not forget to review the application before submitting it to the university.</p>
<footer><p>Unrelated links and advertising</p></footer>"""


@override_settings(RAG_MODE="keyword")
class OfficialTests(TestCase):
    def test_extract(self):
        items = extract(PAGE, HTML)
        self.assertIn("Multiple universities?", items[0])
        self.assertNotIn("advertising", str(items))
        self.assertNotIn("bad text", str(items))
        with self.assertRaises(ValueError):
            extract(PAGE, HTML.replace("Multiple universities?", "Other topic"))

    def test_idempotent_and_dry(self):
        sync(PAGE, HTML, True)
        self.assertFalse(Source.objects.exists())
        sync(PAGE, HTML)
        self.assertEqual(sync(PAGE, HTML)[0], "unchanged")
        self.assertEqual(Source.objects.count(), 1)
        self.assertIsNone(retrieve("upload")[0]["page"])
        with self.assertRaises(ValueError):
            sync(PAGE, "<h1>Not found</h1>")
        self.assertEqual(Source.objects.get().chunks.count(), 6)

    def test_manual_protection(self):
        Source.objects.create(title=PAGE.title, url=PAGE.url, digest="old", encoder="keyword")
        with self.assertRaises(ValueError):
            sync(PAGE, HTML)

    @patch("apps.knowledge.management.commands.sync_sources.Fetcher.get", return_value=HTML)
    @patch("apps.knowledge.management.commands.sync_sources.evaluate")
    def test_regression_rollback(self, evaluate, fetch):
        evaluate.side_effect = [[("a", 1)], [("a", None)], [("a", 1)]]
        with self.assertRaises(CommandError):
            call_command("sync_sources", only=["upload"], stdout=StringIO(), stderr=StringIO())
        self.assertFalse(Source.objects.exists())

    def test_boundaries(self):
        text = "One complete sentence. Another complete sentence."
        self.assertEqual(list(split_page(text)), ["One complete sentence.", "Another complete sentence."])

    def test_challenge(self):
        with self.assertRaisesRegex(ValueError, "Access challenge"):
            extract(PAGE, "<title>Radware Block Page</title>" + HTML)

    @patch("apps.knowledge.official.time.sleep")
    @patch("apps.knowledge.official.requests.get")
    def test_redirect(self, get, sleep):
        from unittest.mock import MagicMock
        from .official import Fetcher

        def response(status, content, mime, location=""):
            result = MagicMock()
            result.__enter__.return_value = result
            result.status_code = status
            result.headers = {"Content-Type": mime, "Location": location}
            result.iter_content.return_value = [content.encode()]
            return result

        robots = response(200, "User-agent: *\nDisallow: /private", "text/plain")
        get.side_effect = [robots, response(302, "", "", "/new"), response(200, HTML, "text/html")]
        self.assertEqual(Fetcher().get(PAGE), HTML)
        for url in ("/private", "https://other.example/"):
            get.side_effect = [robots, response(302, "", "", url)]
            with self.assertRaises(ValueError):
                Fetcher().get(PAGE)

    def test_heading_weight(self):
        from .search import rerank
        from .models import Chunk
        source = Source(managed=True)
        a = Chunk(source=source, text="FAQ\nReapply?\nA")
        b = Chunk(source=source, text="FAQ\nMultiple?\nB")
        with patch("apps.knowledge.search.heading_vector", side_effect=[[0, 1], [1, 0]]):
            result = rerank([(0.63, a), (0.61, b)], [1, 0], 5, 0.4, None)
        self.assertEqual(result[0][1], b)
