import heapq
from functools import lru_cache
from datetime import timedelta
from django.utils import timezone
from django.db.models import Q
import json
import re
from math import fsum

from django.conf import settings
from django.db import connection
from django.db.models import FloatField
from django.db.models.expressions import RawSQL

from .index import MODEL, embed, encoder
from .models import Chunk, Source


def terms(text):
    return set(re.findall(r"\w{3,}", text.casefold())) - {
        "как", "для", "что", "или", "какие", "the", "and", "what", "for", "der", "die", "das"
    }


@lru_cache(maxsize=256)
def heading_vector(heading):
    return embed([heading])[0]


def rerank(pairs, vector, limit, threshold, trace):
    # Repeated FAQ headings help separate similar intents across different sections.
    weighted = []
    for score, row in pairs:
        parts = row.text.split("\n", 2)
        if row.source.managed and len(parts) == 3 and parts[1].endswith("?"):
            heading = heading_vector(parts[1])
            similarity = fsum(a*b for a, b in zip(vector, heading, strict=True))
            score = min(score, 0.6 * score + 0.4 * similarity)
        weighted.append((score, row))
    weighted.sort(key=lambda pair: -pair[0])
    # Keep one representative per FAQ question before filling remaining slots.
    primary, extra, seen = [], [], set()
    for pair in weighted:
        score, row = pair
        parts = row.text.split("\n", 2)
        if row.source.managed and len(parts) == 3 and parts[1].endswith("?") and score >= threshold:
            key = row.source_id, parts[1]
            if key in seen:
                extra.append(pair)
                continue
            seen.add(key)
            # Within a near tie, prefer the earlier sentence of the FAQ answer.
            same = [(s, r) for s, r in weighted if s >= max(threshold, score - 0.02)
                    and r.source_id == row.source_id and r.text.split("\n", 2)[:2] == parts[:2]]
            if same and row.pk and not (not primary and score == pairs[0][0]):
                choice = min(same, key=lambda x: x[1].pk)
                if choice[1].pk != row.pk:
                    extra.append(pair)
                    pair = choice
        primary.append(pair)
    weighted = primary + [entry for entry in extra if entry not in primary]
    if trace is not None:
        trace.update(threshold=threshold, candidates=weighted[:max(10, limit)])
    return [pair for pair in weighted[:limit] if pair[0] >= threshold]


def rank(query, limit, *, trace=None):
    name = encoder()
    cutoff = timezone.now() - timedelta(days=30)
    rows = Chunk.objects.filter(source__encoder=name).filter(
        Q(source__managed=False) | Q(source__checked__gte=cutoff)
    ).select_related("source")
    if re.search(r"\b(?:haw\s*kiel|хау\s*киль)\b", query, re.I):
        rows = rows.filter(source__url__startswith="https://www.haw-kiel.de/")
    if not rows.exists():
        return []
    if name == MODEL:
        vector = embed([query])[0]
        if trace is not None:
            trace["vector"] = vector
        if connection.vendor == "postgresql" and trace is None:
            # Use pgvector's cosine distance on the same JSON vectors as SQLite.
            distance = RawSQL(
                "(knowledge_chunk.embedding::text::vector(384) <=> %s::vector(384))",
                [json.dumps(vector)], output_field=FloatField(),
            )
            ranked = rows.annotate(distance=distance).filter(
                distance__lte=2
            ).order_by("distance", "pk")[:max(limit, 20)]
            return rerank([(1 - row.distance, row) for row in ranked], vector, limit,
                          settings.RAG_MIN_SCORE, trace)

        def score(row):
            # Both vectors are unit-normalized.
            return fsum(a * b for a, b in zip(vector, row.embedding, strict=True))

        threshold = settings.RAG_MIN_SCORE
    else:
        words = terms(query)
        if not words:
            return []

        def score(row):
            return len(words & terms(row.text)) / len(words)

        threshold = 0.30

    pairs = ((score(row), row) for row in rows.order_by("pk").iterator())
    if name == MODEL:
        top = heapq.nlargest(max(limit, 20), pairs, key=lambda p: p[0])
        return rerank(top, vector, limit, threshold, trace)
    top = heapq.nlargest(max(limit, 10) if trace is not None else limit, pairs, key=lambda p: p[0])
    if trace is not None:
        trace.update(threshold=threshold, candidates=top)
    return [p for p in top[:limit] if p[0] >= threshold]


def retrieve(query):
    if not Source.objects.exists():
        return None
    if not Source.objects.filter(encoder=encoder()).exists():
        raise RuntimeError("Reindex PDFs for current RAG_MODE")
    return [
        {"id": i, "title": row.source.title, "page": row.page or None,
         "url": row.source.url, "excerpt": re.sub(r"[\ue000-\uf8ff]", "", row.text)}
        for i, (_, row) in enumerate(rank(query, 5), 1)
    ]
