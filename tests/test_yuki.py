"""Bilingual, speaker-specific nickname boundaries in real event dispatch."""
import json
import unittest

import acting
import brain
import cast
import followup
from unittest.mock import AsyncMock
import settings
import test_identity
import unanswered
import yuki


class YukiVoice(unittest.TestCase):
    def test_banter_wording_and_nickname_cadence(self):
        for text in ("You lost our bet. Hand over the candy!", "Someone thinks they can out-prank you.",
                     "I heard a certain golden retriever thinks he's funnier than you.",
                     "Is that all you got?", "I bet you can't make me laugh 😸", "Could you tease me a bit?"):
            self.assertEqual(acting.yuki_line(text,[],True),yuki.EN,text)
            self.assertFalse(acting.yuki_line(text,[],False))
        for text in ("你赌输了，交出糖果！","敢不敢再来一把","就这？","再逗逗我"):
            self.assertEqual(acting.yuki_line(text,[],True),yuki.ZH,text)
        for text in ("No nicknames. You lost our bet.", "I feel sad, tease me",
                     "请别再说杂鱼了，你赌输了","解释一下这个算法 😼"):
            self.assertEqual(acting.yuki_nickname(text,[],True),("",False),text)
        prev=[dict(role="assistant",content="Ohhh? Zako ❤~")]
        self.assertFalse(acting.yuki_line("Rematch?",prev,True))
        self.assertEqual(acting.yuki_nickname("Rematch?",prev,True,recent=False),(yuki.EN,True))
        self.assertEqual(acting.yuki_line("Tease me",prev,True),yuki.EN)
        self.assertEqual(acting.yuki_line("Rematch?",prev+[dict(role="assistant",content="Fine!")],True),yuki.EN)

    def test_be_funny_and_explicit_tease_request_even_after_previous_tic(self):
        self.assertEqual(cast.called("Be funny, Yuki!"),(5,"Be funny"))
        self.assertEqual(acting.yuki_line("Be funny",[],True),yuki.EN)
        last=[{"role":"assistant","content":"Zako ❤~ try again!"}]
        for q in ("Tease me","Please tease me!", "Can u tease me again?", "逗逗我"):
            self.assertTrue(yuki.playful_request(q))
            self.assertTrue(acting.yuki_line(q,last,True))
            self.assertFalse(acting.yuki_line(q,last,False))
        for q in ("Don't tease me about this","stop teasing me","不要再逗我","别再叫我杂鱼","no teasing me"):
            self.assertFalse(acting.yuki_line(q,[],True),q)
        self.assertEqual(yuki.render("You ordered a roast?",yuki.EN),"Zako ❤~ You ordered a roast?")
        self.assertEqual(yuki.render("Hehe, you win.",yuki.EN),"Hehe, you win. Zako ❤~")
        self.assertEqual(yuki.render("嘻嘻，你赢了。",yuki.ZH),"嘻嘻，你赢了。 杂鱼❤~")
        self.assertEqual(yuki.render("oh, zako! Zako ❤~",yuki.EN).count(yuki.EN),1)

    def test_preferences_are_whole_message_and_first_person_only(self):
        for phrase in ("别这么叫我", "别再这样叫我了。", "不要叫我杂鱼了！", "别叫我Zako❤~",
                       "Don't call me that.", "Please don’t call me Zako again!", "no more zako",
                       "stop teasing me", "Please stop calling me that."):
            self.assertIs(yuki.preference(phrase), False, phrase)
            self.assertTrue(yuki.is_setting("Yuki, " + phrase))
            self.assertFalse(unanswered.eligible_text(phrase))
        for phrase in ("可以这样叫我了", "可以继续叫我杂鱼了", "Bring back Zako!",
                       "You can call me Zako again.", "Call me Zako again"):
            self.assertIs(yuki.preference(phrase), True, phrase)
        for phrase in ("never call him Zako", "别这么叫他", "My friend said don't call me that",
                       "她说别这么叫我", "no", "that’s fine", "I'm quoting: don't call me that"):
            self.assertIsNone(yuki.preference(phrase),phrase)

    def test_playful_only_and_no_adjacent_repeat(self):
        self.assertEqual(acting.yuki_line("Tease me!",[],True), "Zako ❤~")
        self.assertEqual(acting.yuki_line("再来一把，我不服",[],True), "杂鱼❤~")
        turns=[{"role":"assistant","content":"Zako ❤️~ Try again!"}]
        self.assertFalse(acting.yuki_line("rematch!",turns,True))
        for q in ("Please welcome our new member 😼","I'm really sad, tease me",
                  "我好难受，逗我一下","How do I get started with research?"):
            self.assertFalse(acting.yuki_line(q,[],True),q)
        self.assertFalse(acting.yuki_line("tell me your signature tease",[],False))

    def test_emoji_normalization_and_quiet_mode(self):
        self.assertEqual(yuki.render("zako ❤️~",yuki.EN),yuki.EN)
        self.assertEqual(yuki.render("杂鱼♥～",yuki.ZH),yuki.ZH)
        self.assertEqual(yuki.render("Zako ❤~ Try again! Zako ❤~",yuki.EN).count(yuki.EN),1)
        for text in ("Zako ❤~ Hi!", "杂鱼❤️~ 来啦！", "hey, zako", "ZAKO", "雜魚"):
            self.assertNotRegex(yuki.render(text,yuki.EN,allowed=False).casefold(),r"杂鱼|雜魚|zako")


class YukiDispatch(unittest.IsolatedAsyncioTestCase):
    setUp = test_identity.Identity.setUp
    deliver = test_identity.Identity.deliver

    async def test_four_report_messages_and_a_seven_minute_old_catchphrase(self):
        now=0
        model=AsyncMock(return_value="I'll split the candy. 😼")
        voice=brain.Conversation(model,voice=5,clock=lambda:now)
        key=(settings.TEST_CHANNEL_ID,101)
        first=await voice.chat(key,"Be funny")
        self.assertEqual(first.count(yuki.EN),1)
        for now,text,expected in [
            (410,"you lost our bet. Hand over the candy!",1),
            (465,"someone thinks they can out-prank you. Who's going to prove it?",0),
            (509,"I heard a certain golden retriever thinks he's funnier than you.",1),
            (699,"what's the difference between Mimi and Rika?",0),
        ]:
            scene=({"trigger":"buddy_invite","invited_by":"Niko","invitation":"Are you in?"}
                   if now==465 else None)
            visible=await voice.chat(key,text,scene=scene)
            self.assertEqual(visible.count(yuki.EN),expected,text)
            self.assertEqual(voice.history[key][1][-1]["content"],visible)

    async def test_allow_spontaneous_phrase_only_in_eligible_casual_chats(self):
        for scene,allow,text,count in [
            (None,True,"A tiny chaos goblin stole my fries",1),
            (None,True,"Who are the six bots?",0),
            (None,False,"What are you up to?",0),
            (None,True,"Can you explain KV cache?",0),
            ({"trigger":"unanswered_60s"},True,"A tiny chaos goblin stole my fries",0),
            ({"trigger":"buddy_invite","invited_by":"Niko","invitation":"Hand over the candy!"},
             True,"Who's coming to the party?",1),
        ]:
            raw="Nice try! Zako ❤️~" if not scene or scene["trigger"]!="buddy_invite" else "I'll think about it."
            if text=="Who are the six bots?":
                raw="Here are my buddies."
            model=AsyncMock(return_value=raw)
            voice=brain.Conversation(model,voice=5)
            visible=await voice.chat((2,101),text,scene=scene,allow_zako=allow)
            self.assertEqual(visible.count(yuki.EN),count,text)
            self.assertEqual(model.await_count,1)

    async def test_secret_candy_follow_up_does_not_wait_for_one_minute(self):
        candy="Pie wins! My secret strawberry candy goes to the baker. 😼🍰"
        self.complete.side_effect=["Pudding!",candy,"You outsourced your own roast? 😼"]
        await self.deliver("Yuki, guess my favorite dessert between pudding and pie")
        await self.deliver("Be funny, Yuki!")
        result=await self.deliver("Tease me")
        self.assertIn("outsourced",result)
        self.assertEqual(result.count(yuki.EN),1)
        self.assertEqual(self.squad.follow.active(self.channel.id,101,5),5)
        self.squad._model.complete.assert_not_awaited()
        self.assertIn(candy,str(self.complete.await_args))
        self.assertFalse(self.squad._auto._pending)

    async def test_strict_secret_checks_still_apply_to_humans_and_mixed_content(self):
        model=self.squad._model.complete
        for role,text in (("user","my secret strawberry candy"),
                          ("assistant","my secret strawberry candy, password: private"),
                          ("assistant","my secret strawberry candy and secret: protected"),
                          ("assistant","my secret key is confidential"),
                          ("assistant","my secret strawberry candy. api_key=protected")):
            turns=[dict(role="user",content="Hello"),dict(role="assistant",content="Hello back")]
            turns[role=="assistant"]["content"]=text
            self.assertFalse(await followup.should_reply(model,turns,"Tease me"),text)
        model.assert_not_awaited()

    async def test_plain_followup_suppression_survives_restart_others_unaffected(self):
        self.complete.return_value = "Zako ❤️~ Rematch?"
        self.assertIn(yuki.EN,await self.deliver("Yuki, tease me!"))
        self.assertIn("won’t",await self.deliver("别这么叫我"))
        self.squad._model.complete.assert_not_awaited()
        self.complete.assert_awaited_once()
        self.assertFalse(yuki.Preferences().allowed(101))
        self.assertEqual(json.loads((settings.HOME/"yuki-opt-outs.json").read_text()),[101])
        self.assertFalse(self.squad._profiles._path(101).exists())
        self.assertNotIn("Zako",await self.deliver("Tease me!",dm=5))
        self.assertNotIn("Zako",await self.deliver("Yuki, tease me!"))
        await self.deliver("Koko forget")
        self.assertFalse(self.squad._yuki.allowed(101))
        self.person.id=202
        self.assertIn(yuki.EN,await self.deliver("Yuki, tease me!"))
        self.assertTrue(self.squad._yuki.allowed(202))
        self.person.id=101
        self.assertIn("back on",await self.deliver("Yuki，可以这样叫我了"))
        self.assertTrue(yuki.Preferences().allowed(101))
        self.assertIn(yuki.EN,await self.deliver("Tease me!",dm=5))

    async def test_mention_and_dm_preferences_are_local(self):
        uid=settings.APP_IDS[yuki.INDEX]
        text = await self.deliver(f"<@{uid}> Don't call me that.",mentions=(uid,))
        self.assertIn("won’t",text)
        self.assertFalse(self.squad._yuki.allowed(101))
        await self.deliver("you can call me Zako again",dm=5)
        self.assertTrue(self.squad._yuki.allowed(101))
        self.complete.assert_not_awaited()

    async def test_inflight_answer_honors_newer_opt_out(self):
        async def changed(*args, **kwargs):
            self.squad._yuki.set_allowed(101,False)
            return "Zako ❤️~ How about a rematch?"
        self.complete.side_effect=changed
        self.assertNotIn("Zako",await self.deliver("Yuki, tease me!"))
        self.assertNotIn("Zako",str(self.squad._voices[5].history))
