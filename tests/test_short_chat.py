"""Semantic short responses across six clients. No network or live accounts."""
import asyncio
import json
import unittest
from unittest.mock import AsyncMock

import brain
import followup
import settings
import short_chat
import test_auto_flow
import unanswered
from test_summons import response


def choice(mode, text=""):
    return json.dumps({"mode":mode,"text":text},ensure_ascii=False)


class Shapes(unittest.TestCase):
    def test_reactions_are_candidates_even_without_letters(self):
        for s in ("牛","草","？","？！？","!","...","😭","6666","lol","🤣","好","okay!","haha",
                  "哇","啊哈哈哈","哈哈","嗯","收到","ok","nice","gg","👍🏿","🧑‍💻","❤️","😵‍💫","没绷住",
                  "🫶🏽","😂😂","😼 lol 😼","😳？！","６６６６！","wow","yep","no","💯"):
            with self.subTest(s=s):
                self.assertTrue(short_chat.candidate(s))
                self.assertTrue(unanswered.eligible_text(s))

    def test_real_requests_still_reach_normal_chat(self):
        for s in ("Tease me", "Grok, is this true?", "u agree?", "Why?", "Koko 😭", "Hi",
                  "帮我找队友","你呢？","给点建议","我喜欢香蕉", "😅I want Yuki to answer",
                  "你能讲个笑话吗", "hi there", "English please", "Zeno, help", "lol can you help?"):
            self.assertFalse(short_chat.candidate(s),s)

    def test_silence_and_privacy_controls(self):
        for s in ("6666 no reply", "牛 别回", "stop 😭", "😭 别回", "谢谢啦！","<@111> 😢",
                  "/ok", "!lol", ".gg", "?role", '"6666"', "1234", "123456","666666",
                  "otp 6666", "验证码 6666", "😅\u200b", "😭\u200d", "🔐 sk-"+"x"*20, "🐈 www.test.net"):
            self.assertFalse(unanswered.eligible_text(s),s)

    def test_single_emoji_including_modifiers_and_joiners(self):
        for s in ("😂","🫶🏽","👍🏿","❤️","❄️","🧑‍💻","🐈‍⬛","👨‍👨‍👧","🏳️‍🌈","🇺🇸"):
            self.assertEqual(short_chat.visible(choice("emoji",s)),s)
        for s in ("🐳🐳","hi 👀",":heart:","<:bird:123456>","🍎 🎉","😃\u200d","🏾","abc",""):
            self.assertIsNone(short_chat.visible(choice("emoji",s)))

    def test_bad_decision_cannot_send_text_or_metadata(self):
        for s in (None,"", "hello", "SKIP", "null", "[]", '{"mode":"line","text":"a","text":"b"}',
                  choice("unknown","Here"), choice("skip","Psst"), choice("line",""),
                  '{"mode":"line","text":"hi","user_id":42}', '{"mode":"line","text":"hi","tool":"invite_buddy"}',
                  choice("line","Hello\nthere!"), choice("line","@everyone"), choice("line","＠here"),
                  choice("line","Hello <@42>"), choice("line","https://example.org"), choice("line","example.org"),
                  choice("line","[[PROFILE_NOTE]]"),choice("line","sender_card"),choice("line","Zako ❤~"),
                  choice("line","skip"),choice("line","🤩🤩"),choice("line","x"*101)):
            self.assertIsNone(short_chat.visible(s),s)
        self.assertEqual(short_chat.visible(choice("line","哇！接住啦 🐳")),"哇！接住啦 🐳")

    def test_punctuation_uses_this_speakers_language_only(self):
        scene = {"recent_chat":[{"speaker":"asker","kind":"member","text":"怎么修"},
                                {"speaker":"member1","kind":"member","text":"English please"}]}
        self.assertIn("write in Mandarin Chinese",short_chat.prompt(1,"？",{},scene))
        self.assertIn("write in English", short_chat.prompt(1,"😭",{"user":"I feel sad"},scene))


class Decisions(unittest.IsolatedAsyncioTestCase):
    message = test_auto_flow.AutoFlow.message
    deliver = test_auto_flow.AutoFlow.deliver
    sent = test_auto_flow.AutoFlow.sent
    history = test_auto_flow.AutoFlow.history
    finish_timers = test_auto_flow.AutoFlow.finish_timers

    def setUp(self):
        test_auto_flow.AutoFlow.setUp(self)
        self.cid = settings.TEST_CHANNEL_ID
        self.key = (self.cid,22)
        self.squad._channels.all_public = True
        self.api = brain.DeepSeek(None,"fake")
        self.api.request = AsyncMock(return_value=response(choice("skip")))
        self.squad._model = self.api
        self.squad._voices = [brain.Conversation(self.api.complete,voice=i,tool_calls=True) for i in range(6)]
        self.now = 10
        self.squad.follow = followup.FollowUps(clock=lambda:self.now)

    def arm(self, i=3):
        v = self.squad._voices[i]
        v.remember_local(self.key,"怎么修？","先把学习率调低一点。")
        self.squad.follow.start(*self.key,i,i)
        return v.history[self.key]

    def request(self):
        self.api.request.assert_awaited_once()
        payload=self.api.request.await_args.args[1]
        self.assertEqual(payload["response_format"],{"type":"json_object"})
        self.assertNotIn("tools",payload)
        self.assertLessEqual(payload["max_tokens"],120)
        return payload["messages"]

    async def test_active_silence_is_final_and_does_not_expire_or_refresh_the_route(self):
        before = self.arm()
        self.now += 160
        copies = await self.deliver(text="😭")
        await self.finish_timers()
        self.assertFalse(any(m.reply.called for m in copies))
        self.assertFalse(self.sent())
        self.assertFalse(self.squad._auto._pending)
        self.assertIs(self.squad._voices[3].history[self.key],before)
        self.assertEqual(self.squad.follow.active(*self.key,3),3)
        messages=self.request()
        self.assertEqual(messages[-1]["content"],"😭")
        context=json.loads(messages[-2]["content"])
        self.assertEqual(context["trigger"],"follow_up")
        self.assertEqual(context["last_exchange_with_you"]["assistant"],"先把学习率调低一点。")
        await self.deliver(text="😭")  # duplicate gateway delivery
        self.api.request.assert_awaited_once()
        self.assertFalse(self.squad._auto._pending)
        self.now += 21
        self.assertIsNone(self.squad.follow.active(*self.key,3))

    async def test_emoji_replies_once_from_current_buddy_and_renews(self):
        self.arm(5)
        self.now += 170
        self.api.request.return_value=response(choice("emoji","🐈‍⬛"))
        copies=await self.deliver(text="lol")
        await self.finish_timers()
        self.request()
        self.assertEqual([i for i,m in enumerate(copies) if m.reply.called],[5])
        sent=copies[5].reply.await_args
        self.assertEqual(sent.args[0],"🐈‍⬛")
        self.assertEqual(sent.kwargs["allowed_mentions"].to_dict(),{"parse":[]})
        self.assertFalse(sent.kwargs["mention_author"])
        self.assertFalse(self.sent())
        self.now += 20
        self.assertEqual(self.squad.follow.active(*self.key,5),5)
        self.assertEqual(self.squad._voices[5].history[self.key][1][-1]["content"],"🐈‍⬛")

    async def test_normal_question_after_skip_goes_to_same_buddy(self):
        self.arm(1)
        await self.deliver(text="👍")
        self.request()
        self.squad._recent.clear()
        self.squad._voices[1].last.clear()
        self.api.request.reset_mock()
        self.api.request.return_value=response("Start by halving the learning rate.")
        copies=await self.deliver(mid=102,text="why?")
        await self.finish_timers()
        self.api.request.assert_awaited_once()
        self.assertNotIn("response_format", self.api.request.await_args.args[1])
        copies[1].reply.assert_awaited_once()
        self.assertEqual(sum(c.reply.await_count for c in copies),1)
        self.assertFalse(self.sent())

    async def test_question_mark_is_not_rewritten_as_a_greeting(self):
        self.arm()
        self.api.request.return_value=response(choice("line","嗯，先把学习率减半。"))
        copies=await self.deliver(text="？")
        await self.finish_timers()
        self.assertEqual(self.request()[-1]["content"],"？")
        self.assertEqual(copies[3].reply.await_args.args[0],"嗯，先把学习率减半。")
        self.assertFalse(self.sent())

    async def test_quiet_channel_skip_does_not_ping_or_start_a_route(self):
        copies=await self.deliver(text="👍")
        self.assertEqual(len(self.squad._auto._pending),1)
        self.api.request.assert_not_awaited()
        await self.finish_timers()
        messages=self.request()
        self.assertEqual(json.loads(messages[-2]["content"])["trigger"],"unanswered_60s")
        self.assertFalse(self.sent())
        self.assertFalse(any(m.reply.called for m in copies))
        self.assertFalse(any(v.history for v in self.squad._voices))
        self.assertFalse(self.squad.follow._routes)

    async def test_quiet_channel_emoji_and_later_post_superseding_a_cheer(self):
        self.api.request.return_value=response(choice("emoji","🫶🏽"))
        await self.deliver(text="6666")
        await self.deliver(text="草",mid=102,uid=44)
        await self.finish_timers()
        self.assertEqual(self.request()[-1]["content"],"草")
        sent,=self.sent()
        self.assertEqual(sent.args[0],"<@44> 🫶🏽")
        self.assertEqual(sent.kwargs["reference"].id,102)
        self.assertEqual(sent.kwargs["allowed_mentions"].to_dict(),{"parse":[],"users":[44]})

    async def test_no_reply_controls_and_attached_content_never_reach_model(self):
        for j,(s,kw) in enumerate((("草 no reply",{}),("Stop 😭",{}),("!lol",{}),("666666",{}),
                                    ("😭",{"attachments":[object()]}),("牛",{"stickers":[object()]}))):
            self.arm()
            for i in range(6):
                m = self.message(text=s,mid=101+j,channel=self.channels[i])
                for k,v in kw.items():
                    setattr(m,k,v)
                self.latest=m
                await self.squad._handle(i,settings.APP_IDS[i],True,m)
                m.reply.assert_not_awaited()
            await self.finish_timers()
        self.api.request.assert_not_awaited()
        self.assertFalse(self.sent())

    async def test_ordinary_mention_keeps_normal_generation(self):
        self.api.request.return_value=response("Hi there!")
        copies=await self.deliver(text="Koko 6666")
        self.assertEqual(copies[0].reply.await_args.args[0],"Hi there!")
        self.assertNotIn("response_format",self.api.request.await_args.args[1])
        self.assertFalse(self.squad._auto._pending)

    async def test_skip_keeps_profile_unchanged_and_never_loads_a_bystanders(self):
        store=self.squad._profiles
        for uid,fact in ((22,"I like mangoes"),(99,"I like bikes")):
            store.manage(uid,"on")
            store.manage(uid,"set",fact)
        before=store.read(22)
        self.arm()
        self.squad._nearby=AsyncMock(return_value=[
            {"speaker":"member1","kind":"member","text":"How are you?","display_name":"Demo"},
        ])
        await self.deliver(text="嗯")
        body=str(self.request())
        self.assertIn("How are you?",body)
        self.assertIn("I like mangoes",body)
        self.assertNotIn("I like bikes",body)
        self.assertEqual(store.read(22),before)
        self.assertFalse(self.sent())

    async def test_late_decision_after_edit_is_discarded(self):
        before=self.arm()
        async def edit(*a,**kw):
            self.squad._cancel_message(self.cid,101)
            return response(choice("line","Don't send this."))
        self.api.request.side_effect=edit
        copies=await self.deliver(text="牛")
        self.request()
        self.assertFalse(any(m.reply.called for m in copies))
        self.assertFalse(self.sent())
        self.assertIs(self.squad._voices[3].history[self.key],before)

    async def test_deleted_during_context_fetch_does_not_reach_deepseek(self):
        self.arm()
        async def erase(message):
            self.squad._cancel_message(self.cid,message.id)
            return []
        self.squad._nearby=erase
        copies=await self.deliver(text="？")
        await self.finish_timers()
        self.api.request.assert_not_awaited()
        self.assertFalse(any(m.reply.called for m in copies))
        self.assertFalse(self.sent())

    async def test_message_to_another_person_cannot_use_the_active_route(self):
        self.arm()
        for i,ch in enumerate(self.channels):
            m=self.message(channel=ch,text="lol")
            m.reference=type("Reference",(),{"resolved":self.message(uid=88)})()
            self.latest=m
            await self.squad._handle(i,settings.APP_IDS[i],True,m)
        await self.finish_timers()
        self.api.request.assert_not_awaited()
        self.assertFalse(self.sent())

    async def test_empty_minute_or_error_does_not_trigger_a_retry(self):
        for n,answer in enumerate((response(""),response(choice("emoji","🐈🐈")),asyncio.TimeoutError())):
            self.squad._recent.clear()
            self.api.request.reset_mock()
            self.api.request.side_effect=[answer]
            for v in self.squad._voices:
                v.last.clear()
            await self.deliver(mid=101+n,text="lol")
            await self.finish_timers()
            self.request()
            self.assertFalse(self.sent())
            self.assertFalse(self.squad.follow._routes)

    async def test_private_channel_cannot_expand_short_message_processing(self):
        self.arm()
        for ch in self.channels:
            ch.permissions_for.return_value.view_channel=False
        await self.deliver(text="😂")
        await self.finish_timers()
        self.api.request.assert_not_awaited()
        self.assertFalse(self.sent())

    async def test_malformed_json_and_timeout_stay_silent(self):
        for n,item in enumerate((response("oops"),response(""),asyncio.TimeoutError(),response(choice("line","@everyone")))):
            before=self.arm()
            self.squad._recent.clear()
            self.squad._voices[3].last.clear()
            self.api.request.reset_mock()
            self.api.request.side_effect=[item]
            copies=await self.deliver(mid=101+n,text="😭")
            await self.finish_timers()
            self.request()
            self.assertFalse(any(m.reply.called for m in copies))
            self.assertFalse(self.sent())
            self.assertIs(self.squad._voices[3].history[self.key],before)
            self.assertEqual(self.squad.follow.active(*self.key,3),3)

    async def test_muted_while_deciding_never_sends(self):
        before=self.arm()
        async def muted(*a,**kw):
            self.channels[3].permissions_for.return_value.send_messages=False
            return response(choice("line","Don't send this."))
        self.api.request.side_effect=muted
        copies=await self.deliver(text="牛")
        self.assertFalse(any(m.reply.called for m in copies))
        self.assertFalse(self.sent())
        self.assertIs(self.squad._voices[3].history[self.key],before)

    async def test_unavailable_or_unrelated_context_never_starts_classification(self):
        self.arm()
        self.squad._voices[3].remember_local(self.key,"password: fake","Please keep it private.")
        await self.deliver(text="😂")
        await self.finish_timers()
        self.api.request.assert_not_awaited()
        self.assertFalse(self.sent())
