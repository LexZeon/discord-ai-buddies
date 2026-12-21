"""Local six-client replays with actual Chat Completions request/response shapes."""
import json
import time
import unittest
from unittest.mock import AsyncMock

import brain
import buddies
import cast
import chat_tools
import followup
import settings
import test_buddies


TRAIT_SUMMON = "哪个伙伴爱说杂鱼？叫她出来"


def function(name, **args):
    return {"type":"function","id":"call_fixture","function":{
        "name":name,"arguments":json.dumps(args,ensure_ascii=False)}}


def response(text=None, *calls):
    message = {"role":"assistant","content":text}
    if calls:
        message["tool_calls"]=list(calls)
    return {"choices":[{"message":message,"finish_reason":"tool_calls" if calls else "stop"}]}


def invite(to, line, focus="invitation", contribution="", **extra):
    return response(None,function("invite_buddy",buddy=to,reply=line,focus=focus,
                                 contribution=contribution,**extra))


def definitions(call):
    return {t["function"]["name"]:t["function"]["parameters"] for t in call.args[1].get("tools",[])}


class Phrases(unittest.TestCase):
    def test_identify_all_six_from_character_traits(self):
        for i, texts in enumerate((
            ("把戴鲸鱼帽的叫出来", "Bring in the whale"),
            ("把最傲娇的那位请出来", "Can you get the otter in here?"),
            ("请把害羞的猫头鹰叫出来", "Call in the shy owl"),
            ("把高冷的那位喊过来", "Bring the lynx in"),
            ("谁是解说员，叫他出来", "Get the golden retriever over"),
            (TRAIT_SUMMON, "Who says Zako? Bring them in!", "把喜欢捉弄人的叫过来"),
        )):
            for text in texts:
                self.assertEqual(buddies.requested(text), i, text)
                self.assertTrue(buddies.request(text).summon)
                self.assertIn("@"+cast.EN[i],buddies.call_line((i+1)%6,i,text))

    def test_no_summoning_from_plain_references_quotes_or_negative_requests(self):
        for text in ("谁最喜欢叫杂鱼", "别把那个说杂鱼的叫出来", "不用叫 Mimi 出来",
                     "翻译这句：叫 Yuki 出来", "My friend said bring the owl in",
                     "Don't summon the whale", "Who is the shy one?", "I like Yuki"):
            self.assertIsNone(buddies.request(text,"It was Mimi"),text)
        self.assertFalse(buddies.declines("叫别人出来玩"))
        self.assertIsNone(buddies.requested("谁喊哇？叫他出来。"))
        self.assertTrue(buddies.asks_for_buddy("找个最懂编程的搭档过来"))
        self.assertIsNone(buddies.requested("My owl robot broke. Who can help? Get them in here."))

    def test_pronouns_use_one_clear_recent_buddy_only(self):
        for text in ("叫她出来", "请把TA叫出来", "bring them in", "get her in here"):
            self.assertEqual(buddies.requested(text,"Mimi says wu…eeee…"),2)
            self.assertIsNone(buddies.requested(text,"Rika or Mimi could help."))
            self.assertIsNone(buddies.requested(text,""))
        self.assertTrue(followup.private_text("wu…eeee"))
        self.assertFalse(followup.private_text(followup.assistant_excerpt("wu…eeee…ennn")))
        for text in ("wu…eeee see example.com", "wu…eeee password: private"):
            self.assertTrue(followup.private_text(followup.assistant_excerpt(text)))

    def test_plain_call_fallback_is_not_a_surname_search(self):
        for text in ("Rika，你来试一下？", "Rika, can you fix this?", "Help! Rika, you're up!"):
            self.assertIn("@Rika",buddies.render_invitation(text,(1,3)))
        for text in ("Rika builds things.", "I think Rika would know.", "“Rika，你来试试”", "Zeno or Rika?"):
            self.assertNotIn("@",buddies.render_invitation(text,(1,3)))


class SixClients(unittest.IsolatedAsyncioTestCase):
    message = test_buddies.PeerEvents.message
    deliver = test_buddies.PeerEvents.deliver
    history = test_buddies.PeerEvents.history
    sent = test_buddies.PeerEvents.sent
    ready = test_buddies.PeerEvents.ready

    def setUp(self):
        test_buddies.PeerEvents.setUp(self)
        self.api = brain.DeepSeek(None, "fixture")
        self.api.request = AsyncMock()
        self.squad._model = self.api
        self.squad._voices = [brain.Conversation(self.api.complete, voice=i, tool_calls=True)
                              for i in range(6)]

    def check_pair(self, copies, host, peer):
        self.assertEqual(sum(m.reply.await_count for m in copies),1)
        call=copies[host].reply.await_args
        uid=settings.APP_IDS[peer]
        self.assertEqual(call.args[0].count(f"<@{uid}>"),1)
        self.assertEqual(call.kwargs["allowed_mentions"].to_dict(), {"parse":[],"users":[uid]})
        self.assertEqual(len(self.sent()),1)
        reply=self.channels[peer].send.await_args
        self.assertEqual(reply.kwargs["allowed_mentions"].to_dict(), {"parse":[]})
        self.assertIs(reply.kwargs["reference"],copies[host].reply.return_value)
        self.assertEqual(self.squad.follow.active(settings.TEST_CHANNEL_ID,22,peer),peer)
        self.assertFalse(self.squad._auto._pending)
        return reply.args[0]

    async def test_reported_koko_exchange_routes_current_request_and_next_followup(self):
        self.api.request.side_effect=[
            response("噗咕，谢谢啦！"),invite("Yuki","哇！Yuki，有人找你！","member"),
            response("哦～？被你抓到啦。"),response("又被你抓到了！")]
        await self.deliver(mid=100,text="Koko，可爱捏")
        self.ready()
        copies=await self.deliver(mid=101,text=TRAIT_SUMMON)
        self.assertEqual(self.check_pair(copies,0,5).count("杂鱼❤~"),1)
        _,host,guest=self.api.request.await_args_list
        spec=definitions(host)["invite_buddy"]["properties"]["buddy"]
        self.assertEqual(set(spec["enum"]),set(cast.EN[1:]))
        self.assertEqual(definitions(guest),{})
        messages=guest.args[1]["messages"]
        self.assertNotIn(TRAIT_SUMMON,str(messages[1:]))
        self.assertIn("受邀到场",messages[-1]["content"])
        self.assertTrue(json.loads(messages[-2]["content"])["summoned"])
        self.ready()
        again=await self.deliver(mid=102,text="再逗逗我")
        again[5].reply.assert_awaited_once()
        self.assertEqual(sum(m.reply.await_count for m in again),1)

    async def test_same_plain_deflection_still_pings_the_right_account(self):
        self.api.request.side_effect=[response("我觉得是 Yuki，去问问本人？"),response("来啦～")]
        copies=await self.deliver(text="Koko，"+TRAIT_SUMMON)
        self.check_pair(copies,0,5)
        self.assertNotIn("问问本人",copies[0].reply.await_args.args[0])
        self.assertNotIn("问问本人",str(self.squad._voices[0].history))

    async def test_without_active_host_the_right_character_appears_only_once(self):
        self.api.request.return_value=response("我在呢。")
        copies=await self.deliver(text=TRAIT_SUMMON)
        copies[5].reply.assert_awaited_once()
        self.assertIn("杂鱼❤~",copies[5].reply.await_args.args[0])
        self.assertEqual(sum(m.reply.await_count for m in copies),1)
        self.assertFalse(self.sent())
        self.assertFalse(self.squad._auto._pending)

    async def test_inviting_by_signature_still_respects_the_members_opt_out(self):
        self.squad._yuki.set_allowed(22,False)
        self.api.request.side_effect=[invite("Yuki","Yuki, over to you!","member"),
                                     response("杂鱼❤~ 我来了！")]
        copies=await self.deliver(text="Koko，"+TRAIT_SUMMON)
        self.assertNotIn("杂鱼",self.check_pair(copies,0,5))

    async def test_two_step_request_does_not_require_name_or_repeat_the_old_question(self):
        self.api.request.side_effect=[response("害羞冠军是 Mimi，她总是 wu…eeee…"),
                                     response("你自己去问问吧"),response("我、我来啦！")]
        await self.deliver(mid=200,text="Niko，谁最害羞？")
        self.ready()
        copies=await self.deliver(mid=201,text="叫她出来")
        self.check_pair(copies,4,2)
        latest=self.api.request.await_args.args[1]["messages"]
        self.assertNotIn("叫她出来",str(latest[1:]))
        self.assertIn("受邀到场",latest[-1]["content"])

    async def test_expired_subject_and_different_member_do_not_inherit_a_name(self):
        self.api.request.return_value=response("That's Yuki.")
        await self.deliver(mid=200,text="Koko, which one says Zako?")
        cid=settings.TEST_CHANNEL_ID
        self.assertIn("Yuki",self.squad._last_buddy_answer(cid,22))
        self.assertFalse(self.squad._last_buddy_answer(cid,33))
        self.assertFalse(self.squad._last_buddy_answer(cid+1,22))
        self.squad.follow._clock=lambda:time.monotonic()+181
        self.assertFalse(self.squad._last_buddy_answer(cid,22))
        self.ready()
        copies=await self.deliver(mid=201,text="Koko, bring them in")
        self.assertIn("Which buddy",copies[0].reply.await_args.args[0])
        self.assertFalse(self.sent())

    async def test_model_can_initiate_with_no_literal_name_in_any_chat_line(self):
        self.api.request.side_effect=[invite("Rika","I need a second pair of paws. Any ideas?"),
                                      response("Use a wider hinge. @Zeno can watch.")]
        copies=await self.deliver(text="Mimi, one wing on my toy owl keeps popping off.")
        visible=self.check_pair(copies,2,1)
        self.assertNotIn("@",visible)
        first,second=self.api.request.await_args_list
        self.assertEqual(first.args[1]["tool_choice"],"auto")
        self.assertNotIn("tools",second.args[1])
        self.assertIn("teammate's invitation",second.args[1]["messages"][-1]["content"])
        self.assertNotIn("invite_buddy",str(self.squad._topics))

    async def test_unavailable_guest_and_ambiguous_trait_never_ping_random_buddy(self):
        self.squad._listeners[5].is_ready.return_value=False
        a=await self.deliver(text="Koko，"+TRAIT_SUMMON)
        self.assertIn("can’t reach Yuki",a[0].reply.await_args.args[0])
        self.ready()
        b=await self.deliver(mid=102,text="Koko，谁喊哇？叫他出来")
        self.assertIn("Niko",b[0].reply.await_args.args[0])
        self.assertFalse(self.sent())
        self.api.request.assert_not_awaited()

    async def test_closed_schema_and_bad_call_do_not_post_or_leak_metadata(self):
        for bad in (function("invite_buddy",buddy="Mimi",reply="Hi",focus="member",user_id=22),
                    function("invite_buddy",buddy="Koko",reply="Hi",focus="member"),
                    function("invite_buddy",buddy="everyone",reply="@everyone",focus="member"),
                    function("remember_profile",reply="OK",evidence=["I love birds"])):
            action=chat_tools.Turn([2])
            self.assertFalse(action.decode([bad]))
            self.assertTrue(action.invalid)
            self.assertIsNone(action.peer)
        self.api.request.side_effect=[response(None,bad,bad),response("Let's try a paper plane.")]
        copies=await self.deliver(text="Koko, give me a tiny project.")
        self.assertEqual(copies[0].reply.await_args.args[0],"Let's try a paper plane.")
        self.assertNotIn("tools",self.api.request.await_args.args[1])
        self.assertFalse(self.sent())
