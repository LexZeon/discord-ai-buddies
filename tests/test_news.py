"""Offline tests. From this folder run python -m unittest test_news."""

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import unittest
from unittest.mock import patch
from xml.sax.saxutils import escape

if __package__:
    from . import news
else:
    import news


NOW = datetime(2026, 1, 6, 12, tzinfo=timezone.utc)


def item(title, url, date, summary=""):
    return (
        f"<item><title>{escape(title)}</title><link>{escape(url)}</link>"
        f"<pubDate>{date}</pubDate><description>{escape(summary)}</description></item>"
    )


def feed(*items):
    return ("<rss><channel>" + "".join(items) + "</channel></rss>").encode()


class Response:
    """Only the streaming interface used by the collector."""

    def __init__(self, data):
        self.data = data
        self.content = self
        self.status = 200

    async def __aenter__(self):
        if isinstance(self.data, Exception):
            raise self.data
        return self

    async def __aexit__(self, *args):
        pass

    async def iter_chunked(self, size):
        for i in range(0, len(self.data), size):
            yield self.data[i:i + size]


class Session:
    def __init__(self, data):
        self.feeds = {news._FEEDS[key]: value for key, value in data.items()}

    def get(self, url, **kwargs):
        return Response(self.feeds.get(url, feed()))


class TestNews(unittest.IsolatedAsyncioTestCase):
    def test_clean_and_normalize(self):
        data = feed(item(
            "New &amp; improved", "https://openai.com/index/story/?utm_content=test#more",
            "Mon, 05 Jan 2026 20:00:00 -0800", "<p>Hello &amp;   welcome!</p><img src='x'>",
        ))
        rows = news._parse("OpenAI", data, NOW)
        self.assertEqual(rows[0][1], {
            "source": "OpenAI", "title": "New & improved",
            "url": "https://openai.com/index/story/", "published": "2026-01-06",
            "summary": "Hello & welcome!",
        })

    def test_skip_bad_items(self):
        date = format_datetime(NOW)
        link = "https://openai.com/index/story"
        data = feed(
            item("Future", link, format_datetime(NOW + timedelta(hours=1))),
            item("Old", link, format_datetime(NOW - timedelta(days=5))),
            item("Broken date", link, "invalid"),
            item("Wrong host", "https://openai.com.example.org/fake", date),
            item("Insecure", "http://openai.com/test", date),
            item("Malformed", "https://[bad/link", date),
            item("OK", link, date, "a" * 600),
        )
        rows = news._parse("OpenAI", data, NOW)
        self.assertEqual([r["title"] for _, r in rows], ["OK"])
        self.assertEqual(len(rows[0][1]["summary"]), 420)

    def test_arxiv(self):
        data = feed(item("Paper", "http://arxiv.org/abs/2601.12345", format_datetime(NOW),
                         "arXiv:2601.12345v1 Announce Type: new\nAbstract: New results."))
        row = news._parse("arXiv cs.AI", data, NOW)[0][1]
        self.assertEqual(row["url"], "https://arxiv.org/abs/2601.12345")
        self.assertEqual(row["summary"], "New results.")

    async def test_top_twelve_and_deduplication(self):
        now = datetime.now(timezone.utc)
        date = format_datetime(now)
        session = Session({
            "OpenAI": feed(
                item("Story 0", "https://openai.com/0?ref=x", date),
                item("Same URL", "https://openai.com/0/", date),
                item("STORY 0!", "https://openai.com/other", date),
                *(item(f"Story {n}", f"https://openai.com/{n}",
                       format_datetime(now - timedelta(minutes=n))) for n in range(1, 20)),
            ),
            "Google AI": feed(item("Another source", "https://blog.google/news",
                                   format_datetime(now - timedelta(days=1)))),
        })
        rows = await news.collect(session)
        self.assertEqual([x["title"] for x in rows],
                         [f"Story {n}" for n in range(11)] + ["Another source"])
        self.assertEqual(rows[-1]["summary"], "")

    async def test_failures_are_isolated(self):
        session = Session({
            "OpenAI": TimeoutError(),
            "Google AI": b"<rss>",
            "TechCrunch AI": b"x" * 65537,
            "IEEE Spectrum": b"<!DOCTYPE rss><rss/>",
            "Hugging Face": feed(item("Alive", "https://huggingface.co/blog/story",
                                      format_datetime(datetime.now(timezone.utc)))),
        })
        with patch.object(news, "_MAX_BYTES", 65536), self.assertLogs(news._LOG) as logs:
            rows = await news.collect(session)
        self.assertEqual(len(logs.records), 4)
        self.assertEqual([r["title"] for r in rows], ["Alive"])
        self.assertEqual(await news.collect(Session({})), [])


if __name__ == "__main__":
    unittest.main()
