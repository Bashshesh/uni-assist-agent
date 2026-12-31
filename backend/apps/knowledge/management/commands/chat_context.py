from django.core.management.base import BaseCommand
from apps.chatbot.services import questions
from apps.knowledge.context import contextualize, evidence


class Command(BaseCommand):
    help = "Show local retrieval context used by chat without invoking Gemini"

    def add_arguments(self, parser):
        parser.add_argument("message")
        parser.add_argument("--previous", default="")

    def handle(self, message, previous, **options):
        for question in questions(message):
            query = contextualize(question, previous)
            self.stdout.write("QUERY: " + query)
            hits = evidence(query)
            self.stdout.write(f"Found: {len(hits)}")
            for hit in hits:
                self.stdout.write("[{id}] {title} {url}\n{excerpt}\n".format(**hit))
            previous = question
