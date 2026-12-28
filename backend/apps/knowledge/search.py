import heapq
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


def rank(query, limit, *, trace=None):
    name = encoder()
    rows = Chunk.objects.filter(source__encoder=name).select_related("source")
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
                distance__lte=1 - settings.RAG_MIN_SCORE
            ).order_by("distance", "pk")[:limit]
            return [(1 - row.distance, row) for row in ranked]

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
        {"id": i, "title": row.source.title, "page": row.page,
         "url": row.source.url, "excerpt": re.sub(r"[\ue000-\uf8ff]", "", row.text)}
        for i, (_, row) in enumerate(rank(query, 5), 1)
    ]
