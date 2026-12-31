import hashlib
import re
from functools import lru_cache
from math import isfinite

from django.conf import settings
from django.db import transaction

from .models import Chunk, Source

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


def encoder():
    if settings.RAG_MODE == "semantic":
        return MODEL
    if settings.RAG_MODE == "keyword":
        return "keyword"
    raise ValueError("RAG_MODE must be semantic or keyword")


@lru_cache(maxsize=1)
def model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL, device="cpu")


def embed(texts):
    vectors = model().encode(texts, normalize_embeddings=True, batch_size=16).tolist()
    for vector in vectors:
        if len(vector) != 384 or not all(map(isfinite, vector)) or not any(vector):
            raise ValueError("Invalid embedding")
    return vectors


def split_page(text, size=420, overlap=75):
    text = re.sub(r"[\ue000-\uf8ff]", " ", text)
    text = " ".join(text.split())
    # Split at complete sentence boundaries first, then wrap long runs by word.
    for sentence in re.split(r"(?<=[.!?])\s+(?=[A-ZА-ЯÄÖÜ])", text):
        yield from wrap_words(sentence, size, overlap)


def wrap_words(text, size, overlap):
    while text:
        end = len(text)
        if end > size:
            end = text.rfind(" ", size // 2, size)
            if end < 0:
                end = size
        yield text[:end]
        if end == len(text):
            break
        boundary = text.find(" ", end - overlap, end)
        text = text[boundary + 1 if boundary >= 0 else end:].lstrip()


def ingest(file, title, url=""):
    from pypdf import PdfReader

    digest = hashlib.file_digest(file, "sha256").hexdigest()
    file.seek(0)
    reader = PdfReader(file)
    if reader.is_encrypted or len(reader.pages) > 300:
        raise ValueError("Use an unencrypted PDF with at most 300 pages")
    parts = []
    skipped = []
    for page, obj in enumerate(reader.pages, 1):
        content = (obj.extract_text() or "").strip()
        if not content:
            skipped.append(page)
        parts.extend((page, part) for part in split_page(content))
        if len(parts) > 5000:
            raise ValueError("Split this document into smaller PDFs")
    if not parts:
        raise ValueError("No readable text. Run OCR first.")

    store_parts(title, url, digest, parts)
    return len(parts), skipped


def store_parts(title, url, digest, parts, *, managed=False):
    name = encoder()
    vectors = (embed([text for _, text in parts]) if name == MODEL
               else [None] * len(parts))
    with transaction.atomic():
        old = Source.objects.select_for_update().filter(title=title).first()
        if old and ((managed and old.url != url) or (not managed and old.managed)):
            raise ValueError("Source name conflict")
        if managed and old and not old.managed:
            raise ValueError("Refusing to overwrite a manual source")
        source, _ = Source.objects.update_or_create(
            title=title, defaults={"url": url, "digest": digest, "encoder": name, "managed": managed}
        )
        source.chunks.all().delete()
        Chunk.objects.bulk_create([
            Chunk(source=source, page=page, text=text, embedding=vector)
            for (page, text), vector in zip(parts, vectors, strict=True)
        ], batch_size=100)
