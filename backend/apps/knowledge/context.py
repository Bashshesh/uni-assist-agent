"""Supplement semantic hits with sections of the curated admission guides."""
import re
from datetime import timedelta

from django.utils import timezone
from .index import encoder
from .models import Chunk
from .search import retrieve

KIEL = r"\b(?:haw\s*kiel|хау\s*киль)\b"
ADMISSION = r"поступ|при[её]м|требован|admi[st]|apply|requirements?|ielts|ects|зачисл|zulassung"
FOLLOW = r"^(?:а |и )?(?:какие (?:ещё |еще |дополнительные )?требования|что ещё|что еще|а если|what else|what additional|what other|а как насчёт|а сколько|а нужен|а можно)"


def contextualize(question, previous):
    if previous and re.search(FOLLOW, question, re.I) and not re.search(KIEL, question, re.I):
        return previous[-650:] + "\n" + question
    return question


def sections(question):
    q = question.casefold()
    if re.search(KIEL, q) and re.search(ADMISSION, q):
        yield "www.haw-kiel.de", r"what are the admission requirements for the master computer science"
        yield "www.haw-kiel.de", r"six-semester.*180 ects"
        yield "www.haw-kiel.de", r"does the 30 ects requirement apply"
        if re.search(r"ielts|английск|english", q):
            yield "www.haw-kiel.de", r"english language|english proficiency|prove.*english"
    if re.search(r"anabin|признан\w* (?:моего |иностранного )?(?:вуз|университет)|recognition of.*university", q):
        yield "anabin.kmk.org", r"anabin"
    if re.search(r"\bvpd\b|vorprüfungsdokumentation", q):
        yield "www.uni-assist.de", r"applying using the vpd procedure"
        yield "www.uni-assist.de", r"submitting your vpd"
    if re.search(r"виз|visa", q) and re.search(r"финанс|средств|fund|financ|sperrkonto", q):
        yield "www.make-it-in-germany.com", r"финансиров|funding|financ|blocked account"


def evidence(question):
    hits = retrieve(question) or []
    chosen = []
    cutoff = timezone.now() - timedelta(days=30)
    for host, pattern in sections(question):
        rows = Chunk.objects.filter(
            source__url__startswith="https://" + host + "/", source__managed=True,
            source__checked__gte=cutoff, source__encoder=encoder(),
        ).select_related("source").defer("embedding").order_by("pk")
        groups = {}
        for row in rows:
            lines = row.text.split("\n", 2)
            heading = lines[1] if len(lines) == 3 else ""
            if len(lines) == 2 or not re.search(pattern, heading or row.text, re.I):
                continue
            key = row.source_id, heading
            groups.setdefault(key, [row.source, []])[1].append(lines[-1])
        if groups:
            source, sentences = next(iter(groups.values()))
            heading = next(iter(groups))[1]
            excerpt = (heading + "\n" + " ".join(dict.fromkeys(sentences))).strip()
            chosen.append({"title": source.title, "url": source.url,
                           "page": None, "excerpt": excerpt[:1700]})
    for hit in hits:
        body = hit["excerpt"].split("\n")[-1]
        if (not chosen or len(body) >= 20) and not any(body in s["excerpt"] and hit["url"] == s["url"] for s in chosen):
            chosen.append(hit)
        elif hit["page"] and not any(s["excerpt"] == hit["excerpt"] for s in chosen):
            chosen.append(hit)
    return [dict(s, id=i) for i, s in enumerate(chosen[:8], 1)]
