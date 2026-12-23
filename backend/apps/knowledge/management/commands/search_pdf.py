from django.core.management.base import BaseCommand
from apps.knowledge.search import rank


class Command(BaseCommand):
    help = "Inspect top matches without contacting Gemini"

    def add_arguments(self, parser):
        parser.add_argument("question")

    def handle(self, question, **options):
        hits = rank(question, 5)
        if not hits:
            self.stdout.write("No matches")
        for score, row in hits:
            self.stdout.write(f"{score:.3f} {row.source.title} p.{row.page}: {row.text}")
