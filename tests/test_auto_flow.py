"""Six local gateway copies of the same guild event must yield at most one ping."""

import asyncio
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
from datetime import timedelta
import nearby
import unittest
from unittest.mock import AsyncMock, Mock, patch

import discord

import brain
import name_call
import service
import settings
import test_visibility
import unanswered


async def direct_fixture(complete, text, candidates, active, excerpts):
    """These generator fixtures all call their first named buddy. See test_name_call for routing."""
    return candidates[0]


class AutoFlow(unittest.IsolatedAsyncioTestCase):
    def setUp(self, *, real_router=False):
        if not real_router:
            self.enterContext(patch.object(name_call,"decide",direct_fixture))
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings, "HOME", Path(home)))
        self.latest = None
        self.squad = service.Squad(Mock())
        self.squad._sight = test_visibility.Everyone()
        self.squad._auto = unanswered.Unanswered(self.squad._auto_reply, delay=0.01)
        self.addAsyncCleanup(self.squad._auto.close)
        self.squad._has_key = True
        self.model = AsyncMock(return_value="Try a two-minute warm-up.")
        self.squad._model = NS(complete=self.model)
        self.squad._voices = [brain.Conversation(self.model, voice=i) for i in range(6)]
        self.squad._dedicated = set(range(6))
        self.squad._listeners = {}
        self.channels = []
        for i, app_id in enumerate(settings.APP_IDS):
            user = NS(id=app_id, bot=True)
            guild = NS(id=settings.GUILD_ID, me=user, default_role=object())
            channel = Mock(spec=discord.TextChannel, id=settings.TEST_CHANNEL_ID, guild=guild,
                           type=discord.ChannelType.text, send=AsyncMock())
            channel.permissions_for.return_value = discord.Permissions(
                view_channel=True, read_message_history=True, send_messages=True)
            channel.history = Mock(side_effect=self.history)
            self.channels.append(channel)
            self.squad._listeners[i] = NS(
                user=user, is_ready=Mock(return_value=True),
                get_channel=lambda cid, c=channel: c if c.id == cid else None)

    async def history(self, *, limit, before=None):
        if before is not None:
            return  # No earlier conversation in the one-message fixture.
        if self.latest is not None:
            yield self.latest

    def message(self, mid=101, text="How could we start a paper discussion?", uid=22,
                bot=False, channel=None):
        channel = channel or self.channels[0]
        return NS(id=mid, author=NS(id=uid, bot=bot, mention=f"<@{uid}>"), guild=channel.guild,
                  channel=channel, content=text, type=discord.MessageType.default, reference=None,
                  edited_at=None, created_at=discord.utils.utcnow(), attachments=[], stickers=[],
                  is_system=lambda: False, webhook_id=None, mentions=[], role_mentions=[],
                  mention_everyone=False, reply=AsyncMock(),
                  to_reference=lambda **kw: discord.MessageReference(
                      message_id=mid, channel_id=channel.id, guild_id=channel.guild.id, **kw))

    async def deliver(self, **kw):
        self.latest = self.message(**kw)
        messages = []
        for i, channel in enumerate(self.channels):
            m = self.message(channel=channel, **kw)
            messages.append(m)
            await self.squad._handle(i, settings.APP_IDS[i], True, m)
        return messages

    async def finish_timers(self):
        tasks = list(self.squad._auto._tasks)
        if tasks:
            await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 2)

    def sent(self):
        return [call for channel in self.channels for call in channel.send.await_args_list]

    async def test_timeout_keeps_an_active_available_speaker(self):
        self.squad.follow.start(settings.TEST_CHANNEL_ID,22,5,5)
        self.latest=self.message(text="Is that all you got?")
        self.squad._auto.observe(self.latest,True)
        with patch("service.random.choice",side_effect=AssertionError("Active voice lost")):
            await self.finish_timers()
        self.assertEqual(len(self.sent()),1)
        self.channels[5].send.assert_awaited_once()
        self.assertEqual(self.squad.follow.active(settings.TEST_CHANNEL_ID,22,5),5)

    async def test_one_model_one_account_one_member_ping(self):
        copies = await self.deliver()
        await self.finish_timers()
        self.model.assert_awaited_once()
        self.assertTrue(all(not m.reply.await_count for m in copies))
        self.assertEqual(len(self.sent()), 1)
        call = self.sent()[0]
        self.assertEqual(call.args[0], "<@22> Try a two-minute warm-up.")
        ref = call.kwargs["reference"]
        self.assertEqual(getattr(ref, "message_id", getattr(ref, "id", None)), 101)
        self.assertFalse(call.kwargs["mention_author"])
        self.assertTrue(call.kwargs["suppress_embeds"])
        self.assertEqual(call.kwargs["allowed_mentions"].to_dict(), {"parse": [], "users": [22]})
        await self.deliver()
        await self.finish_timers()
        self.assertEqual(len(self.sent()), 1)

    async def test_chinese_auto_reply_has_only_ping_and_answer(self):
        self.model.return_value = "先各自选一篇吧。"
        await self.deliver(text="我们怎么开始第一次读书会？")
        await self.finish_timers()
        self.assertEqual([call.args[0] for call in self.sent()], ["<@22> 先各自选一篇吧。"])

    async def test_new_member_six_cheer_gets_one_ping_and_their_own_route(self):
        cid = settings.TEST_CHANNEL_ID
        self.squad._channels.all_public = True
        self.squad._voices[5].remember_local((cid,22), "English please", "Koko is my pick.")
        self.squad.follow.start(cid,22,5,5)
        self.squad._speaker[cid] = (100,22,0)
        self.model.return_value = '{"mode":"line","text":"哇！三个六接稳啦！🐳"}'
        with patch("service.random.choice", side_effect=lambda choices: choices[0]):
            copies = await self.deliver(uid=43, text="666")
            self.assertEqual(len(self.squad._auto._pending), 1)
            self.assertFalse(self.sent())
            self.model.assert_not_awaited()
            await self.finish_timers()
        self.assertTrue(all(not m.reply.called for m in copies))
        self.model.assert_awaited_once()
        prompt = self.model.await_args.args[0]
        self.assertEqual(prompt[-1]["content"], "666")
        self.assertNotIn("English please", str(prompt))
        self.assertIn("666", prompt[0]["content"])
        self.assertEqual(json.loads(prompt[-2]["content"])["trigger"], "unanswered_60s")
        sent, = self.sent()
        self.assertEqual(sent.args[0], "<@43> 哇！三个六接稳啦！🐳")
        self.assertEqual(sent.kwargs["allowed_mentions"].to_dict(), {"parse":[], "users":[43]})
        self.assertEqual(sent.kwargs["reference"].id, 101)
        self.assertEqual(self.squad.follow.active(cid,43,0), 0)
        self.assertIsNone(self.squad.follow.active(cid,22,5))

    async def test_active_six_cheer_answers_now_with_no_second_ping(self):
        cid = settings.TEST_CHANNEL_ID
        self.squad._voices[5].remember_local((cid,22), "猜猜呀", "我猜是小猫！")
        self.squad.follow.start(cid,22,5,5)
        self.model.return_value = '{"mode":"line","text":"嘻嘻，接住啦 🐈‍⬛"}'
        copies = await self.deliver(text="６６６！")
        copies[5].reply.assert_awaited_once()
        self.assertEqual(sum(m.reply.await_count for m in copies), 1)
        self.assertEqual(copies[5].reply.await_args.kwargs["allowed_mentions"].to_dict(), {"parse":[]})
        await self.finish_timers()
        self.model.assert_awaited_once()
        self.assertFalse(self.sent())
        self.assertFalse(self.squad._auto._pending)
        self.assertEqual(self.squad.follow.active(cid,22,5), 5)

    async def test_six_cheer_cancels_on_new_post_and_respects_no_reply(self):
        await self.deliver(text="666")
        self.assertTrue(self.squad._auto._pending)
        await self.deliver(mid=102, uid=44, text="Thanks!")
        await self.finish_timers()
        await self.deliver(mid=103, text="666 no reply")
        await self.finish_timers()
        self.model.assert_not_awaited()
        self.assertFalse(self.sent())

    def lines(self, *texts, pause=20, **kw):
        now = discord.utils.utcnow()
        return [{"speaker": "you", "kind": "member", "text": text, "age": "1 min ago",
                 "sent_at": nearby._timestamp(now-timedelta(seconds=pause*(len(texts)-i))), **kw}
                for i, text in enumerate(texts)]

    async def test_an_idea_over_several_posts_is_answered_even_when_it_ends_in_hmm(self):
        self.model.return_value = "Mode two sounds like the fun one."
        rows = self.lines("1 mode: start to finish", "2 mode: black cube vs colored cube", "IDK yet")
        with patch.object(self.squad, "_nearby", AsyncMock(return_value=rows)):
            await self.deliver(text="Hmm")
            await self.finish_timers()
        self.model.assert_awaited_once()
        prompt = self.model.await_args.args[0]
        quote = json.loads(next(m["content"] for m in prompt if "recent_chat" in m["content"] and m["role"] == "user"))
        self.assertEqual(quote["same_thought_lines"], 3)
        self.assertIn("answer the whole idea", prompt[0]["content"])
        self.assertEqual([c.args[0] for c in self.sent()], ["<@22> Mode two sounds like the fun one."])

    async def test_a_short_sound_alone_or_a_closing_word_may_still_get_silence(self):
        self.model.return_value = '{"mode":"skip","text":""}'
        cases = (("Hmm", self.lines("lol", "nice")), ("Hmm", []),
                 ("got it", self.lines("so the meeting moved to Friday")),
                 ("Hmm", self.lines("How about noon?", reply_to="member1", reply_to_line=1)),
                 ("Hmm", self.lines("That was an hour ago", pause=nearby.PAUSE+30)))
        for n, (text, rows) in enumerate(cases):
            with self.subTest(n), patch.object(self.squad, "_nearby", AsyncMock(return_value=rows)):
                await self.deliver(mid=200+n, uid=60+n, text=text)
                await self.finish_timers()
                self.assertEqual(self.model.await_count, n+1)
        self.assertEqual(self.sent(), [])

    def test_a_thought_ends_where_someone_else_spoke(self):
        now = nearby._timestamp(discord.utils.utcnow())
        for between in ({"speaker": "member1", "kind": "member", "text": "same", "sent_at": now},
                        {"speaker": "Rika", "kind": "bot", "text": "Hey", "sent_at": now},
                        {"speaker": "invisible member", "kind": "invisible"}):
            with self.subTest(between["kind"]):
                rows = [*self.lines("a long idea about games"), between, *self.lines("and a second part")]
                self.assertEqual(nearby.thought(rows, now), 1)
                self.assertEqual(nearby.thought(rows[:2], now), 0)

    async def test_auto_answer_knows_sender_and_original_question_time(self):
        copies = await self.deliver()
        for copy in copies:
            copy.author.display_name = "Blue Whale"
            copy.channel.name = "test-bot"
        await self.finish_timers()
        req = self.model.await_args.args[0]
        info = json.loads(req[-2]["content"])
        self.assertEqual(info["current_speaker"]["display_name"], "Blue Whale")
        self.assertEqual(info["channel"], "#test-bot")
        self.assertEqual(info["trigger"], "unanswered_60s")
        self.assertEqual(info["sent_at"], copies[0].created_at.astimezone(brain.PACIFIC).isoformat(timespec="seconds"))

    async def test_auto_identity_uses_sender_attribute_and_no_model(self):
        copies = await self.deliver(text="who im i")
        for copy in copies:
            copy.author.display_name = "Snow Slug"
        await self.finish_timers()
        self.model.assert_not_awaited()
        result, = self.sent()
        self.assertIn("Snow Slug", result.args[0])
        self.assertEqual(result.args[0].count("<@22>"), 1)

    async def test_auto_opinion_passes_only_one_public_exchange(self):
        self.squad._listeners = {3: self.squad._listeners[3]}
        self.model.return_value="Apple, for sure."
        await self.deliver(text="banana or apple")
        await self.finish_timers()
        self.assertEqual(len(self.sent()), 1)
        self.squad._recent.clear()
        self.model.return_value="Hi!"
        await self.deliver(mid=102,text="Mimi")
        self.assertNotIn("Apple", str(self.model.await_args))
        self.squad._recent.clear()
        self.squad._voices[2].last.clear()
        self.model.return_value="I like bananas."
        copies = await self.deliver(mid=103,text="u agree?")
        self.assertEqual([i for i, m in enumerate(copies) if m.reply.await_count], [2])
        request = self.model.await_args.args[0]
        self.assertIn("Apple, for sure.", str(request))
        self.assertIn("Zeno", str(request))
        self.assertIn("banana or apple",str(request))
        self.assertEqual(self.model.await_count,3)

    async def test_other_channel_ignored(self):
        for c in self.channels:
            c.id = 901
        await self.deliver()
        await self.finish_timers()
        self.model.assert_not_awaited()
        self.assertFalse(self.sent())

    async def test_another_bot_or_stop_cancels_scheduled_reply(self):
        await self.deliver()
        await self.deliver(mid=102, text="I can help!", uid=44, bot=True)
        await self.deliver(mid=103)
        await self.deliver(mid=104, text="Stop!")
        await self.finish_timers()
        self.model.assert_not_awaited()
        self.assertFalse(self.sent())

    async def test_no_auto_ping_if_a_reply_was_missed_or_message_changed(self):
        for mid in (101, 103, 105):
            await self.deliver(mid=mid)
            if mid == 101:
                self.latest = self.message(mid=102, text="Got it.", uid=44)
            elif mid == 103:
                self.latest = self.message(mid=mid, text="This has changed")
            else:
                self.latest = None
            await self.finish_timers()
        self.model.assert_not_awaited()
        self.assertFalse(self.sent())

    async def test_no_online_accounts(self):
        for client in self.squad._listeners.values():
            client.is_ready.return_value = False
        await self.deliver()
        await self.finish_timers()
        self.model.assert_not_awaited()
        self.assertFalse(self.sent())

    async def test_admin_only_post_with_a_name_never_calls_a_muted_bot(self):
        for ch in self.channels:
            ch.permissions_for.return_value.send_messages = False
        copies = await self.deliver(text="Koko, this is an announcement.")
        await self.finish_timers()
        self.model.assert_not_awaited()
        self.assertFalse(any(m.reply.called for m in copies))

    def forum_post(self):
        ch = Mock(spec=discord.Thread, id=802, guild=self.channels[0].guild,
                  locked=False, archived=False)
        ch.parent = Mock(spec=discord.ForumChannel)
        ch.permissions_for.return_value = discord.Permissions(
            view_channel=True, send_messages=False, read_message_history=True,
            send_messages_in_threads=True)
        return ch

    async def test_writable_forum_allows_direct_question_only(self):
        self.squad._channels.all_public = True
        ch = self.forum_post()
        post = self.message(channel=ch, text="A small study of fictional conversations.")
        await self.squad._handle(0, settings.APP_IDS[0], True, post)
        await self.finish_timers()
        self.model.assert_not_awaited()
        question = self.message(mid=102, channel=ch, text="Koko, how should I start?")
        await self.squad._handle(0, settings.APP_IDS[0], True, question)
        question.reply.assert_awaited_once()
        self.model.assert_awaited_once()
        ch.history.assert_not_called()
        self.assertFalse(self.sent())

    async def test_no_generation_for_unwritable_forum_posts(self):
        for i,reason in enumerate(("archived", "locked", "send_messages_in_threads",
                                  "read_message_history", "view_channel", "missing_parent")):
            with self.subTest(reason=reason):
                ch = self.forum_post()
                if reason in ("archived", "locked"):
                    setattr(ch, reason, True)
                elif reason == "missing_parent":
                    ch.permissions_for.side_effect = discord.ClientException("uncached parent")
                else:
                    setattr(ch.permissions_for.return_value, reason, False)
                self.squad._recent.clear()
                msg = self.message(mid=102+i, channel=ch, uid=56+i, text="Koko, are you there?")
                await self.squad._handle(0,settings.APP_IDS[0],True,msg)
                msg.reply.assert_not_awaited()
        self.model.assert_not_awaited()

    async def test_post_locked_during_generation_discards_unsent_answer(self):
        ch = self.forum_post()
        async def locked(*args, **kwargs):
            ch.locked = True
            return "This draft must stay local."
        self.model.side_effect = locked
        msg = self.message(channel=ch,text="Koko, can we discuss this?")
        await self.squad._handle(0,settings.APP_IDS[0],True,msg)
        self.model.assert_awaited_once()
        msg.reply.assert_not_awaited()
        self.assertFalse(self.squad._voices[0].history)

    async def test_individual_bot_losing_access_during_auto_reply_stays_quiet(self):
        self.squad._listeners = {0: self.squad._listeners[0]}
        async def muted(*args, **kwargs):
            ch = self.channels[0]
            ch.permissions_for.side_effect = lambda obj: discord.Permissions(
                view_channel=True, read_message_history=True, send_messages=obj is not ch.guild.me)
            return "Do not post this."
        self.model.side_effect = muted
        await self.deliver()
        await self.finish_timers()
        self.model.assert_awaited_once()
        self.assertFalse(self.sent())
        self.assertFalse(self.squad._voices[0].history)

    async def test_read_only_news_does_not_ping_even_when_koko_can_write(self):
        self.squad._channels.all_public = True
        for i, ch in enumerate(self.channels):
            ch.permissions_for.side_effect = lambda role, ch=ch, idx=i: discord.Permissions(
                view_channel=True, read_message_history=True,
                send_messages=(idx==0 and role is ch.guild.me))
        await self.deliver(text="A new paper on model evaluations is out today.")
        await self.finish_timers()
        self.model.assert_not_awaited()
        self.assertFalse(self.sent())

    async def test_read_only_channel_change_during_wait_aborts_timer(self):
        await self.deliver()
        for ch in self.channels:
            ch.permissions_for.side_effect = lambda role, ch=ch: discord.Permissions(
                view_channel=True, read_message_history=True, send_messages=role is ch.guild.me)
        await self.finish_timers()
        self.model.assert_not_awaited()
        self.assertFalse(self.sent())

    async def test_one_permitted_account_owns_followup(self):
        for i, channel in enumerate(self.channels):
            if i != 4:
                channel.permissions_for.return_value.send_messages = False
        await self.deliver()
        await self.finish_timers()
        self.assertEqual(len(self.sent()), 1)
        self.channels[4].send.assert_awaited_once()
        self.assertEqual(self.squad.follow.active(settings.TEST_CHANNEL_ID, 22, 4), 4)

    async def test_gateway_echo_before_send_response_does_not_drop_followup(self):
        async def send(*args, **kwargs):
            await self.deliver(mid=102, text=args[0], uid=settings.APP_IDS[4], bot=True)
            await asyncio.sleep(0)

        self.squad._listeners = {4: self.squad._listeners[4]}
        self.channels[4].send.side_effect = send
        await self.deliver()
        await self.finish_timers()
        self.assertEqual(len(self.sent()), 1)
        self.assertEqual(self.squad.follow.active(settings.TEST_CHANNEL_ID, 22, 4), 4)

    async def test_new_speaker_during_send_does_not_reopen_old_route(self):
        async def send(*args, **kwargs):
            await self.deliver(mid=102, text="Thanks!", uid=33)
            await asyncio.sleep(0)

        self.squad._listeners = {4: self.squad._listeners[4]}
        self.channels[4].send.side_effect = send
        await self.deliver()
        await self.finish_timers()
        self.assertEqual(len(self.sent()), 1)
        self.assertIsNone(self.squad.follow.active(settings.TEST_CHANNEL_ID, 22, 4))

    async def test_recheck_quiet_after_generation(self):
        async def delayed(*args, **kwargs):
            self.latest = self.message(mid=102, text="Someone replied while the AI was busy.", uid=33)
            return "Generated too late"

        self.model.side_effect = delayed
        await self.deliver()
        await self.finish_timers()
        self.model.assert_awaited_once()
        self.assertFalse(self.sent())
        self.assertFalse(any(voice.history for voice in self.squad._voices))


if __name__ == "__main__":
    unittest.main()
