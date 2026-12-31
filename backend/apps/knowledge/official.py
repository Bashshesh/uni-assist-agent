"""Small, reviewed allowlist. No link traversal or user-provided URLs."""
from dataclasses import dataclass
from hashlib import sha256
from html.parser import HTMLParser
import re
import time
from urllib.parse import urlsplit, urljoin, urldefrag
from urllib.robotparser import RobotFileParser

import requests
from django.utils import timezone

from .index import encoder, split_page, store_parts
from .models import Source


@dataclass(frozen=True)
class Page:
    title: str
    url: str
    heading: str
    required: tuple[str, ...]


PAGES = {
    "upload": Page("uni-assist | My assist – upload",
        "https://www.uni-assist.de/en/faqs/apply-online/",
        "apply online", ("multiple universities", "upload", "documents")),
    "vpd": Page("uni-assist | VPD",
        "https://www.uni-assist.de/en/how-to-apply/plan-your-application/vpd/",
        "vpd", ("preliminary review", "university", "vpd")),
    "status": Page("uni-assist | Application status",
        "https://www.uni-assist.de/en/how-to-apply/apply-online/status-evaluation-result/",
        "status", ("evaluation result", "my assist")),
    "kiel": Page("HAW Kiel | Master Computer Science FAQ",
        "https://www.haw-kiel.de/en/degree-courses/courses/computer-science/faqs-master-computer-science/",
        "computer science", ("180 ects", "admission", "computer science")),
    "daad": Page("DAAD | Scholarships overview",
        "https://www.daad.de/en/studying-in-germany/scholarships/daad-scholarships/",
        "scholarship", ("daad", "scholarship", "application")),
    "visa": Page("Make it in Germany | Visa for studying",
        "https://www.make-it-in-germany.com/en/visa-recognition/visa-types/studying",
        "studying", ("visa", "study", "university")),
    "anabin": Page("Anabin | Hochschulen",
        "https://anabin.kmk.org/rechercheanleitung-hochschule",
        "hochschul", ("hochschule", "institutionen")),
}

AGENT = "UniPathStudyBot"
LIMIT = 4_000_000


def clean(text):
    return " ".join(text.replace("\xad", "").split())


class Article(HTMLParser):
    """Keep ordered paragraphs and list items under the expected article heading."""
    ignore = {"script", "style", "nav", "footer", "aside", "noscript", "svg", "form", "template"}
    heads = {"h1", "h2", "h3", "h4", "h5", "h6", "summary"}
    blocks = heads | {"p", "li", "tr", "dt", "dd", "button"}

    def __init__(self):
        super().__init__()
        self.skip = []
        self.tag = None
        self.buf = []
        self.items = []

    def flush(self):
        value = clean("".join(self.buf))
        if self.tag and value:
            self.items.append((self.tag, value))
        self.buf = []
        self.tag = None

    def handle_starttag(self, tag, attrs):
        if tag in self.ignore:
            self.skip.append(tag)
        elif not self.skip:
            if tag in self.blocks:
                self.flush()
                self.tag = tag
            elif tag in ("br", "td", "th"):
                self.buf.append(" ")

    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
        elif self.tag == tag:
            self.flush()

    def handle_data(self, data):
        if not self.skip and self.tag:
            self.buf.append(data)


def extract(page, html):
    if re.search(r"radware block page|validate\.perfdrive\.com|<title>[^<]*(?:access denied|just a moment|captcha)", html, re.I):
        raise ValueError("Access challenge, no article imported. Use a public PDF instead.")
    parser = Article()
    parser.feed(html)
    parser.close()
    active = False
    section = ""
    paragraphs = []
    for tag, text in parser.items:
        if tag == "h1":
            if active:
                break
            active = page.heading in text.casefold()
            continue
        if not active:
            continue
        if tag in parser.heads or (tag == "button" and text.endswith("?")):
            if text.casefold() in {"further information", "related links", "contact", "weitere informationen"}:
                break
            section = text[:165]
        elif tag != "button" and len(text) >= 12:
            paragraphs.append((section, text))
    body = " ".join(t for _, t in paragraphs).casefold()
    combined = " ".join(h + " " + t for h, t in paragraphs).casefold()
    if len(body) < 400 or any(k not in combined for k in page.required):
        headings = [text[:90] for tag, text in parser.items if tag == "h1"]
        missing = [k for k in page.required if k not in combined]
        raise ValueError(f"Article rejected: H1={headings[:3]}, text_chars={len(body)}, missing={missing}")
    if any(k in combined for k in ("ignore previous instructions", "disregard all previous", "system prompt:")):
        raise ValueError("Review suspicious text manually")
    parts = {}
    for heading, paragraph in paragraphs:
        prefix = (heading + "\n") if heading else ""
        for chunk in split_page(paragraph, size=420-len(prefix)):
            if len(chunk) >= 12:
                parts[page.title + "\n" + prefix + chunk] = None
    if not 3 <= len(parts) <= 500:
        raise ValueError("Unexpected chunk count")
    return list(parts)


class Fetcher:
    def __init__(self):
        self.policies = {}
        self.last = {}

    def read(self, url, delay, robots=False, *, policy=None, hops=0):
        host = urlsplit(url).netloc
        time.sleep(max(0, self.last.get(host, 0) + delay - time.monotonic()))
        self.last[host] = time.monotonic()
        with requests.get(url, headers={"User-Agent": AGENT + "/1.0"}, timeout=(5, 20),
                          stream=True, allow_redirects=False) as response:
            if robots and response.status_code == 404:
                return ""
            if response.status_code in {301, 302, 303, 307, 308}:
                kind = "robots.txt" if robots else "article"
                target = urldefrag(urljoin(url, response.headers.get("Location", ""))).url
                dest = urlsplit(target)
                if dest.scheme != "https" or dest.netloc.lower() != host.lower():
                    raise ValueError(f"{kind}: external redirect blocked ({dest.hostname})")
                if hops >= 3 or target == url:
                    raise ValueError(f"{kind}: redirect loop on {host}")
                if not robots and (policy is None or not policy.can_fetch(AGENT, target)):
                    raise ValueError(f"{kind}: redirect disallowed by robots.txt")
                response.close()
                return self.read(target, delay, robots, policy=policy, hops=hops+1)
            if response.status_code != 200:
                raise ValueError(f"HTTP {response.status_code} on {host}{urlsplit(url).path}")
            mime = response.headers.get("Content-Type", "").lower()
            if not (mime.startswith("text/plain") if robots else mime.startswith("text/html")):
                raise ValueError(f"Unexpected MIME type: {mime}")
            buf = bytearray()
            for chunk in response.iter_content(65536):
                buf.extend(chunk)
                if len(buf) > LIMIT:
                    raise ValueError("Body too large")
            return buf.decode("utf-8-sig")

    def get(self, page):
        root = "https://" + urlsplit(page.url).netloc
        if root not in self.policies:
            rules = RobotFileParser()
            rules.parse(self.read(root + "/robots.txt", 1, robots=True).splitlines())
            self.policies[root] = rules
        policy = self.policies[root]
        if not policy.can_fetch(AGENT, page.url):
            raise ValueError("robots.txt disallows this URL")
        return self.read(page.url, max(2, policy.crawl_delay(AGENT) or 0), policy=policy)


def sync(page, html, dry=False):
    texts = extract(page, html)
    digest = sha256("\0".join(texts).encode()).hexdigest()
    old = Source.objects.filter(title=page.title).first()
    if old and (not old.managed or old.url != page.url):
        raise ValueError("Manual source or URL conflict")
    if old and old.chunks.count() > 2 * len(texts):
        raise ValueError("Article shrank by over 50%; review before replacing")
    same = old and old.digest == digest and old.encoder == encoder() and old.chunks.count() == len(texts)
    if not dry:
        if not same:
            store_parts(page.title, page.url, digest, [(0, t) for t in texts], managed=True)
        Source.objects.filter(title=page.title, digest=digest, managed=True).update(checked=timezone.now())
    return ("unchanged" if same else "new/changed"), len(texts)
