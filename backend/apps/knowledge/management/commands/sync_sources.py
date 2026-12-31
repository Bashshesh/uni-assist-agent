from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.knowledge.official import PAGES, Fetcher, sync
from apps.knowledge.quality import evaluate


class Command(BaseCommand):
    help = "Refresh public official HTML articles. No Gemini calls."

    def add_arguments(self, parser):
        parser.add_argument("--only", nargs="+", choices=list(PAGES))
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--evaluate", action="store_true", help="Only test current database")

    def handle(self, only, dry_run, evaluate, **options):
        if evaluate:
            self.report()
            return
        self.baseline = set() if dry_run else {q for q, pos in self.results() if pos}
        fetcher = Fetcher()
        failed = []
        keys = list(dict.fromkeys(only or PAGES))
        for key in keys:
            page = PAGES[key]
            try:
                html = fetcher.get(page)
                with transaction.atomic():
                    state, count = sync(page, html, dry_run)
                    if not dry_run and state != "unchanged":
                        self.check_regressions()
                self.stdout.write(f"{key}: {state} ({count} chunks) {page.url}")
            except Exception as exc:
                failed.append(key)
                self.stderr.write(f"{key}: skipped, no changes: {type(exc).__name__}: {exc}")
        if dry_run:
            self.stdout.write("Preview only. Database unchanged.")
        else:
            self.report()
        if failed:
            raise CommandError(f"{len(keys)-len(failed)}/{len(keys)} OK. Skipped: " + ", ".join(failed))

    def check_regressions(self):
        rows = self.results()
        now = {q for q, pos in rows if pos}
        lost = self.baseline - now
        if lost:
            raise ValueError(f"Lost top-5 evidence: {sorted(lost)}")
        self.baseline = now

    def results(self):
        return evaluate()

    def report(self):
        for question, position in self.results():
            self.stdout.write(f"{position or 'MISS'} | {question}")
