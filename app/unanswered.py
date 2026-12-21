"""One shared, cancellable quiet-period timer per Discord channel."""

import asyncio
import logging
import re
import unicodedata

import brain
import cast
import followup
import profiles
import short_chat
import yuki


_SKIP = re.compile(
    r"help|brief|forget|清空|帮助|早报|roles|问卷|身份|setup roles|"
    r"morning (?:on|off|status)|开启早报|关闭早报|早报状态|auto (?:on|off|status|all|reset)", re.I,
)
_EXCLUDE = re.compile(
    r"(?:\d[ .()\-]*){7,}|\b(?:otp|pin|passcode)\b|"
    r"\b[a-z]+://|\b(?:\d{1,3}\.){3}\d{1,3}\b|\n\s*[>\x60]|[\u200b-\u200f\ufeff]", re.I,
)
_LOG = logging.getLogger(__name__)


def eligible_text(text):
    """Filter locally before any model call. The caller also checks guild and channel."""
    if not isinstance(text, str) or len(text) > 1500:
        return False
    text = unicodedata.normalize("NFKC", text).strip()
    if not text or text[0] in "/$->'\x60\"“‘「『#":
        return False
    reaction = short_chat.candidate(text)
    # Punctuation can be a reaction. A prefixed command still cannot opt in.
    if text[0] in "!.?" and not reaction:
        return False
    return ((reaction or sum(c.isalpha() for c in text) >= 2)
            and not followup.stops(text) and not followup.opted_out(text) and not yuki.is_setting(text)
            and not profiles.is_control(text)
            and not _SKIP.fullmatch(text.strip(" \t\n。!?.,~…🙏👋🙂😊❤️"))
            and not followup.private_text(text)
            and not _EXCLUDE.search(text.replace("\u200d","") if reaction else text)
            and brain.sanitize(text) == text and not cast.mentioned(text))


class Unanswered:
    """Share a single instance across clients on the same event loop.

    Call observe for every new guild message, including ineligible ones.
    The responder must check claim(message) immediately before sending.
    """

    def __init__(self, responder, delay=60):
        self._responder = responder
        self._delay = delay
        self._pending = {}  # channel -> (message ID, task)
        self._latest = {}   # channel -> (high-water ID, expiry), no retained text
        self._tasks = set()
        self._sweep = None
        self._closed = False

    def _remember(self, cid, mid):
        loop = asyncio.get_running_loop()
        self._latest[cid] = (mid, loop.time() + max(300, 2 * self._delay))
        if self._sweep is None:
            self._sweep = loop.call_later(60, self._purge)

    def _purge(self):
        loop = asyncio.get_running_loop()
        now = loop.time()
        self._latest = {cid: value for cid, value in self._latest.items()
                        if value[1] > now or cid in self._pending}
        self._sweep = loop.call_later(60, self._purge) if self._latest else None

    def observe(self, message, eligible):
        cid, mid = message.channel.id, message.id
        if self._closed or mid <= self._latest.get(cid, (0,))[0]:
            return
        self._remember(cid, mid)
        self.cancel(cid)
        if (not eligible or message.author.bot or getattr(message, "webhook_id", None) is not None
                or getattr(message, "reference", None) is not None
                or getattr(message, "mentions", ()) or getattr(message, "role_mentions", ())
                or getattr(message, "mention_everyone", False)):
            return
        task = asyncio.create_task(self._wait(message))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        self._pending[cid] = (mid, task)

    def current(self, message):
        return self._pending.get(message.channel.id, (None,))[0] == message.id

    def claim(self, message):
        """Commit to a single send. A gateway echo can precede the HTTP response."""
        if not self.current(message):
            return False
        del self._pending[message.channel.id]
        return True

    def cancel(self, channel_id, message_id=None):
        """Newer activity supersedes a timer even when a delete precedes its create."""
        if self._closed:
            return
        if message_id is not None and message_id > self._latest.get(channel_id, (0,))[0]:
            self._remember(channel_id, message_id)
        entry = self._pending.get(channel_id)
        if entry and (message_id is None or entry[0] <= message_id):
            del self._pending[channel_id]
            if entry[1] is not asyncio.current_task():
                entry[1].cancel()

    async def _wait(self, message):
        try:
            await asyncio.sleep(self._delay)
            if self.current(message):
                await self._responder(message)
        except Exception as exc:
            _LOG.warning("Unanswered message skipped (%s)", type(exc).__name__)
        finally:
            if self.current(message):
                del self._pending[message.channel.id]

    async def close(self):
        self._closed = True
        if self._sweep:
            self._sweep.cancel()
            self._sweep = None
        self._pending.clear()
        self._latest.clear()
        tasks = self._tasks - {asyncio.current_task()}
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
