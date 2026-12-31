"""Small retrieval regression set. Test expected evidence, not just page numbers."""
import re

from .models import Source
from .search import rank

CASES = (
    ("Нужно ли повторно загружать документы для каждого университета?",
     r"nur einmal hochladen|documents? (?:only )?once|only need .{0,40}once"),
    ("Wann sollte ich meine Bewerbung vor Ablauf der Bewerbungsfrist einreichen?",
     r"8 wochen|eight weeks|8 weeks"),
    ("Как узнать результат проверки моей заявки?", r"prüfergebnis|evaluation result"),
    ("Нужно ли мне переводить диплом, если он на русском языке?",
     r"vereidigte übersetzung|certified translation"),
)


def evaluate():
    if not Source.objects.filter(url__contains="UA-Checkliste-Standard-Verfahren.pdf").exists():
        return []
    results = []
    for query, pattern in CASES:
        position = next((i for i, (_, row) in enumerate(rank(query, 5), 1)
                         if "uni-assist.de/" in row.source.url and re.search(pattern, row.text, re.I)), None)
        results.append((query, position))
    return results
