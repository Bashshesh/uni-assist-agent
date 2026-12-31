from math import sqrt, fsum
from time import perf_counter

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.knowledge.index import encoder
from apps.knowledge.search import rank


class Command(BaseCommand):
    help = "Inspect retrieval locally. No Gemini request."

    def add_arguments(self, parser):
        parser.add_argument("question")
        parser.add_argument("--debug", action="store_true")
        parser.add_argument("--full-vector", action="store_true")

    def handle(self, question, debug, full_vector, **options):
        trace = {} if debug or full_vector else None
        start = perf_counter()
        hits = rank(question, 5, trace=trace)
        if trace is not None:
            self.stdout.write(f"{encoder()} | {perf_counter()-start:.2f}s | "
                              f"Gemini={settings.GEMINI_MODEL} key_set={bool(settings.GEMINI_API_KEY)}")
            vector = trace.get("vector")
            if vector:
                norm = sqrt(fsum(x*x for x in vector))
                self.stdout.write(f"dim={len(vector)} norm={norm:.6f} "
                                  f"values={vector if full_vector else vector[:8]}")
            self.stdout.write(f"threshold={trace.get('threshold')} accepted={len(hits)}")
            for score, row in trace.get("candidates", []):
                tag = "PASS" if (score, row) in hits else (
                    "LOW" if score < trace["threshold"] else "LIMIT")
                self.stdout.write(f"{tag} {score:.4f} #{row.pk} {row.source.title} {'p.' + str(row.page) if row.page else 'HTML'}\n{row.text}")
        else:
            for score, row in hits:
                self.stdout.write(f"{score:.3f} {row.source.title} {'p.' + str(row.page) if row.page else 'HTML'}: {row.text}")
        if not hits:
            self.stdout.write("No matches")
