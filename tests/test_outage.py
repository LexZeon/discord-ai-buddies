"""An empty DeepSeek account or a rejected key must be heard about. No Discord, no DeepSeek, no keys."""
import asyncio
import json
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

import aiohttp
import discord

import brain
import name_call
import outage
import service
import settings
import test_identity

DECIDE = name_call.decide  # Before the shared fixture replaces it.
EMPTY = outage.line("hi")


class Session:
    """DeepSeek as seen from here. Answers with one status, or like a working account on 200."""

    def __init__(self, status=402):
        self.status, self.paths = status, []

    def request(self, method, url, **kw):
        path = url.removeprefix(brain.API)
        self.paths.append(path)
        account = self.status in (200, 402)
        if self.status is None:
            raise aiohttp.ClientConnectionError()
        if path == "/user/balance" and account:
            return self.answer(200, {"is_available": self.status == 200, "balance_infos": []})
        if path == "/models" and account:
            return self.answer(200, {"data": [{"id": brain.MODEL}]})
        body = kw.get("json") or {}
        asked = body["messages"][0]["content"] if body else ""
        text = "Hey, good to see you!"
        if body.get("response_format"):
            names = json.loads(body["messages"][1]["content"]).get("candidates")
            text = json.dumps({"speaker": next(iter(names))} if names else {"reply": True})
        return self.answer(self.status, {"choices": [{"finish_reason": "stop", "message": {"content": text}}]} if asked else {})

    @staticmethod
    def answer(status, data):
        reply = Mock(status=status, json=AsyncMock(return_value=data))
        return Mock(__aenter__=AsyncMock(return_value=reply), __aexit__=AsyncMock(return_value=False))


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        test_identity.Identity.setUp(self)
        self.enterContext(patch.object(name_call, "decide", DECIDE))
        self.session = Session()
        self.plug(self.squad)
        self.owner = NS(id=77, send=AsyncMock())
        self.guild.owner_id = 77
        self.client = Mock(get_guild=lambda i: self.guild, get_user=lambda i: self.owner, is_ready=lambda: True)

    def plug(self, squad):
        squad._model = brain.DeepSeek(self.session, "sk-"+"d"*20)
        squad._voices = [brain.Conversation(squad._model.complete, voice=i) for i in range(6)]
        squad._has_key = True

    async def say(self, content, *, dm=None, mentions=(), user=None):
        """Every account sees the post, as on Discord. Returns [(buddy, text)]."""
        self.mid += 1
        self.squad._recent.clear()
        for voice in self.squad._voices:
            voice.last.clear()
        said = []
        channel = Mock(spec=discord.DMChannel, id=901) if dm is not None else self.channel
        author = NS(id=user, bot=False, display_name="Lee", name="lee") if user else self.person

        async def one(i):
            msg = NS(channel=channel, author=author, guild=None if dm is not None else self.guild,
                     mentions=[NS(id=u) for u in mentions], content=content, webhook_id=None, reference=None,
                     type=discord.MessageType.default, id=self.mid, created_at=self.event_time,
                     reply=AsyncMock(side_effect=lambda text, **kw: said.append((i, text))))
            await self.squad._handle(i, settings.APP_IDS[i], True, msg)
        await asyncio.gather(*map(one, [dm] if dm is not None else range(6)))
        return said


class Members(Base):
    async def test_a_named_buddy_says_why_there_is_no_answer(self):
        """2026-12-26: three greetings in a row met with silence while every account looked online."""
        self.assertEqual(await self.say("merry Christmas koko"), [(0, EMPTY)])
        self.assertEqual(await self.say("Merry Christmas Mimi"), [])  # Said a moment ago.
        self.assertEqual(await self.say("Yuki"), [])
        self.assertEqual(await self.say("hey Rika, you there?", user=202), [(1, EMPTY)])
        with patch.object(outage.time, "monotonic", return_value=time.monotonic()+outage.QUIET+1):
            self.assertEqual([i for i, _ in await self.say("Yuki")], [5])

    async def test_someone_else_can_be_told_too_and_a_working_chat_decides_as_before(self):
        self.assertEqual([i for i, _ in await self.say("happy new year Zeno")], [3])
        self.assertEqual([i for i, _ in await self.say("happy new year Zeno", user=303)], [3])
        self.session.status = 200
        with patch.object(name_call, "decide", AsyncMock(return_value=None)):
            self.assertEqual(await self.say("koko hi there"), [(0, "Hey, good to see you!")])  # One 200 clears it.
            self.assertEqual(await self.say("happy new year Zeno", user=404), [])  # Silence was a decision here.

    async def test_it_answers_in_the_language_of_the_member(self):
        self.assertEqual(await self.say("koko 圣诞快乐"), [(0, outage.line("圣诞快乐"))])
        self.assertIn("没法聊天", outage.line("圣诞快乐"))

    async def test_a_direct_message_or_mention_always_gets_the_line(self):
        for _ in range(2):
            self.assertEqual(await self.say("hello", dm=2), [(2, EMPTY)])
            self.assertEqual(await self.say(f"<@{settings.APP_IDS[3]}> hello", mentions=[settings.APP_IDS[3]]), [(3, EMPTY)])

    async def test_a_chat_that_breaks_off_halfway_says_so(self):
        self.session.status = 200
        self.assertEqual(await self.say("koko tell me a story"), [(0, "Hey, good to see you!")])
        self.session.status = 402
        self.assertEqual(await self.say("and what happened to the pirate afterwards"), [(0, EMPTY)])

    async def test_talk_that_is_not_for_a_buddy_stays_undisturbed(self):
        for text in ("anyone up for lunch?", "koko no reply please", "> koko said hi", "koko my password is qwerty",
                     "yesterday I showed Koko and Mimi to a friend", "I spent all night chatting with Koko",
                     "昨天 Koko 讲的笑话真好笑", "what do you guys think of Koko"):
            self.assertEqual(await self.say(text), [], text)

    async def test_the_first_message_after_a_top_up_is_answered(self):
        self.assertEqual(await self.say("koko hi there"), [(0, EMPTY)])
        self.session.status = 200
        self.assertEqual(await self.say("koko hi again"), [(0, "Hey, good to see you!")])
        self.assertEqual(self.squad._refused, "")

    async def test_a_short_hiccup_is_not_called_an_outage(self):
        for status in (None, 429, 500):
            self.session.status = status
            self.assertEqual(await self.say("koko hi there"), [], status)
            self.assertIsNone(self.squad._refused)


class Owner(Base):
    def setUp(self):
        super().setUp()
        self.words = []
        self.squad.model_state = self.words.append
        self.squad._listeners = {0: self.client}
        self.addCleanup(self.squad._listeners.clear)

    async def test_the_owner_hears_once_before_anybody_chats(self):
        for minute in range(40):
            await self.squad._watch_model(minute)
        self.owner.send.assert_awaited_once()
        self.assertEqual(self.owner.send.await_args.args[0], outage.OWNER["credit"])
        self.assertEqual(self.session.paths, ["/user/balance"]*3)
        self.assertEqual(set(self.words), {"no credit"})

    async def test_the_nightly_restart_does_not_repeat_the_note(self):
        await self.squad._watch_model(0)
        again = service.Squad(Mock())
        self.addAsyncCleanup(again._auto.close)
        self.plug(again)
        again._listeners = {0: self.client}
        with patch.object(outage.time, "time", return_value=time.time()+3*86400):
            await again._watch_model(0)
        self.owner.send.assert_awaited_once()

    async def test_the_next_outage_is_a_new_one_but_never_a_stream_of_notes(self):
        await self.squad._watch_model(0)
        for status in (200, 402, 200, 402):
            self.session.status = status
            await self.squad._watch_model(0)
        self.owner.send.assert_awaited_once()
        self.assertEqual(self.words, ["no credit", "ready", "no credit", "ready", "no credit"])
        with patch.object(outage.time, "time", return_value=time.time()+outage.APART+1):
            await self.squad._watch_model(0)
        self.assertEqual(self.owner.send.await_count, 2)

    async def test_a_note_that_did_not_arrive_is_tried_again(self):
        self.owner.send.side_effect = discord.HTTPException(Mock(status=403, reason="closed"), "closed")
        await self.squad._watch_model(0)
        self.owner.send.side_effect = None
        await self.squad._watch_model(1)
        await self.squad._watch_model(2)
        self.assertEqual(self.owner.send.await_count, 2)

    async def test_one_bad_look_does_not_end_the_watch(self):
        looks = AsyncMock(side_effect=[RuntimeError(), None, asyncio.CancelledError()])
        with (patch.object(self.squad, "_watch_model", looks), patch.object(service.asyncio, "sleep", AsyncMock()),
              self.assertRaises(asyncio.CancelledError)):
            await self.squad._watch_forever()
        self.assertEqual([c.args[0] for c in looks.await_args_list], [0, 1, 2])

    async def test_a_rejected_key_has_its_own_note(self):
        self.session.status = 401
        await self.squad._watch_model(0)
        self.assertEqual(self.owner.send.await_args.args[0], outage.OWNER["key"])
        self.assertEqual(self.words, ["key refused"])

    async def test_a_working_or_unreachable_service_sends_nothing(self):
        for status in (200, None, 500):
            self.session.status = status
            await self.squad._watch_model(0)
        self.owner.send.assert_not_awaited()

    async def test_a_damaged_record_counts_as_no_record(self):
        for raw in (b"", b"[]", b'{"reason": "credit"}', b'{"reason": "credit", "at": "x", "over": true}'):
            (settings.HOME/outage.FILE).write_bytes(raw)
            self.assertTrue(outage.Notes().due("credit"), raw)


if __name__ == "__main__":
    unittest.main()
