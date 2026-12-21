"""Bounded RSS collection for the club's morning digest. No API keys required."""

import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
import logging
import re
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

import aiohttp


_LOG = logging.getLogger(__name__)
_FEEDS = {
    "OpenAI": "https://openai.com/news/rss.xml",
    "Hugging Face": "https://huggingface.co/blog/feed.xml",
    "arXiv cs.AI": "https://rss.arxiv.org/rss/cs.AI",
    "Google AI": "https://blog.google/innovation-and-ai/technology/ai/rss/",
    "TechCrunch AI": "https://techcrunch.com/category/artificial-intelligence/feed/",
    "IEEE Spectrum": "https://spectrum.ieee.org/feeds/topic/artificial-intelligence.rss",
    "MIT Technology Review": "https://www.technologyreview.com/topic/artificial-intelligence/feed/",
    "Georgetown CSET": "https://cset.georgetown.edu/feed/",
}
_MAX_BYTES = 3 * 1024 * 1024
_MAX_AGE = timedelta(days=4)  # Includes Friday's research in Monday's digest.
_MAX_ITEMS = 12


def _clean(text: str, limit: int) -> str:
    # RSS descriptions can contain embedded images or full HTML articles.
    text = text[:8192].split("<p>The post <a ", 1)[0]
    text = re.sub(r"<[^<>]*>", " ", text)
    text = " ".join(unescape(text).split())
    text = re.sub(r"^arXiv:\S+\s+Announce Type:.*?Abstract:\s*", "", text)
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _link(url: str, host: str) -> str:
    if len(url) > 512 or re.search(r'[\s\\<>\x00-\x1f]', url):
        return ""
    # Older arXiv feeds use HTTP links even though the articles support HTTPS.
    if host == "arxiv.org" and url.startswith("http://arxiv.org/abs/"):
        url = "https:" + url[5:]
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc.lower() != host or parts.path in ("", "/"):
        return ""
    # These publishers use path-based permalinks. Strip campaign parameters.
    return "https://" + host + parts.path


def _parse(source: str, data: bytes, now: datetime) -> list[tuple[datetime, dict]]:
    if b"<!DOCTYPE" in data.upper() or b"\0" in data:
        raise ValueError("Expected a plain RSS document")
    root = ET.fromstring(data)
    host = "arxiv.org" if source == "arXiv cs.AI" else urlsplit(_FEEDS[source]).hostname
    rows = []
    for item in root.findall("./channel/item")[:250]:
        try:
            link = _link(item.findtext("link", "").strip(), host)
            title = _clean(item.findtext("title", ""), 180)
            when = parsedate_to_datetime(item.findtext("pubDate", ""))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            when = when.astimezone(timezone.utc)
        except (ValueError, OverflowError, TypeError):
            continue
        if not link or not title or not now - _MAX_AGE <= when <= now:
            continue
        rows.append((when, {
            "title": title,
            "url": link,
            "source": source,
            "published": when.date().isoformat(),
            "summary": _clean(item.findtext("description", ""), 420),
        }))
    return sorted(rows, key=lambda row: row[0], reverse=True)


async def _read(session: aiohttp.ClientSession, source: str, now: datetime) -> list:
    try:
        timeout = aiohttp.ClientTimeout(total=10, connect=5, sock_read=5)
        async with session.get(
            _FEEDS[source],
            timeout=timeout,
            headers={"User-Agent": "BigFish/1.0 (RSS reader)", "Accept-Encoding": "identity"},
            allow_redirects=False,
        ) as response:
            if response.status != 200:
                raise ValueError(f"HTTP {response.status}")
            data = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                if len(data) + len(chunk) > _MAX_BYTES:
                    raise ValueError("Feed too large")
                data.extend(chunk)
        return await asyncio.to_thread(_parse, source, bytes(data), now)
    except (aiohttp.ClientError, TimeoutError, ET.ParseError, ValueError, LookupError) as exc:
        _LOG.warning("Skipping %s feed (%s)", source, exc)
        return []


async def collect(session: aiohttp.ClientSession) -> list[dict]:
    """Return up to 12 recent articles, newest first. Some feeds omit summaries."""
    now = datetime.now(timezone.utc)
    feeds = await asyncio.gather(*(_read(session, source, now) for source in _FEEDS))
    # Take each publisher's newest story before adding any publisher's second.
    candidates = [(rank, when, row) for feed in feeds for rank, (when, row) in enumerate(feed)]
    candidates.sort(key=lambda x: (x[0], -x[1].timestamp()))
    seen_urls, seen_titles = set(), set()
    selected = []
    for _, when, row in candidates:
        url = row["url"].rstrip("/")
        title = re.sub(r"\W+", "", row["title"].casefold())
        if not title or title in seen_titles or url in seen_urls:
            continue
        seen_titles.add(title)
        seen_urls.add(url)
        selected.append((when, row))
        if len(selected) == _MAX_ITEMS:
            break
    selected.sort(key=lambda item: item[0], reverse=True)
    return [row for _, row in selected]
