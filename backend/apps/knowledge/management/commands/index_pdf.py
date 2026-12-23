from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import URLValidator

from apps.knowledge.index import ingest


class Command(BaseCommand):
    help = "Index a public PDF. Reusing the same title replaces its contents."

    def add_arguments(self, parser):
        parser.add_argument("pdf", type=Path)
        parser.add_argument("--title", required=True)
        parser.add_argument("--url", default="")

    def handle(self, pdf, title, url, **options):
        title = title.strip()
        if not title or len(title) > 180 or len(url) > 1000:
            raise CommandError("Invalid title or URL length")
        try:
            if url:
                URLValidator(schemes=["https", "http"])(url)
            with pdf.open("rb") as file:
                count, skipped = ingest(file, title, url)
        except (ValidationError, ValueError, OSError, ImportError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"{title}: {count} chunks. Pages without text: {skipped}")
