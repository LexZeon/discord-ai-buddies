"""Check real JSON envelopes offline, including opt-in and commit boundaries."""
import json
from datetime import datetime, timezone
import unittest
from unittest.mock import AsyncMock, patch

import brain
import chat_tools
import profiles
import settings
import test_profiles
import test_summons
from test_summons import definitions, function, invite, response


def remember(*facts, line="Tell me more.", **extra):
    return response(None,function("remember_profile",evidence=list(facts),reply=line,**extra))


class ProfileActions(unittest.IsolatedAsyncioTestCase):
    setUp = test_profiles.Cards.setUp

    async def complete(self, text, result, *, public=True, uid=22, commit=True, peers=()):
        api=brain.DeepSeek(None,"fixture")
        api.request=AsyncMock(return_value=result)
        conv=brain.Conversation(api.complete,voice=0,tool_calls=True)
        card=profiles.Turn(self.store,uid,public)
        action=chat_tools.Turn(peers)
        reply=await conv.chat((41,uid),text,card=card,actions=action,available=peers)
        api.request.assert_awaited_once()
        if commit:
            card.commit()
        return reply,api.request.await_args,card,action

    async def test_indirect_english_and_chinese_hobbies_need_exact_grounding(self):
        self.store.manage(22,"on")
        for text in ("I never miss a chance to build model trains","我每个周末都泡在暗房里冲胶卷"):
            self.assertFalse(profiles.facts(text))
            reply,call,card,action=await self.complete(text,remember(text+"。"),commit=False)
            self.assertEqual(action.choice,"remember_profile")
            self.assertEqual(set(definitions(call)),{"remember_profile"})
            self.assertEqual(call.args[1]["tool_choice"],"required")
            self.assertNotIn("PROFILE_NOTE",str(call.args[1]["messages"]))
            self.assertEqual(reply,"Tell me more.")
            self.assertNotIn(text,self.store.read(22).text)
            card.commit()
            self.assertIn(text,self.store.read(22).text)
            self.assertNotIn(text.encode(), self.store._path(22).read_bytes())

    async def test_never_write_earlier_facts_wrong_owner_or_partial_clauses(self):
        self.store.manage(22,"on")
        self.store.manage(44,"on")
        self.store.manage(44,"set","I love kayaking")
        text="I spend every weekend painting miniatures"
        _,call,_,_=await self.complete(text,remember("I spend every weekend painting","I love kayaking"))
        self.assertEqual(self.store.read(22).text,"")
        self.assertNotIn("kayaking",str(call.args[1]))
        self.assertEqual(self.store.read(44).text,"I love kayaking")
        self.assertNotIn("user_id",str(definitions(call)))
        await self.complete(text,remember())
        self.assertEqual(self.store.read(22).text,"")

    async def test_no_memory_tool_for_disabled_dm_hypothetical_private_or_temporary(self):
        text="I love model trains."
        _,call,_,_=await self.complete(text,response("Hi!"))
        self.assertNotIn("tools",call.args[1])
        self.store.manage(22,"on")
        self.store.manage(22,"set","I like music")
        _,call,_,_=await self.complete(text,response("Hi!"),public=False)
        self.assertNotIn("tools",call.args[1])
        self.assertIn("I like music",str(call.args[1]["messages"]))
        for q in ("My friend said I love skating","I love tea, don't save this.",
                  "I’m feeling sleepy today.","If I liked painting, what would I do?",
                  "My roommate loves chess.", "我爱做饭，别记录", "我喜欢画画，请勿记录", "我喜欢棋类，不许保存",
                  "I love tea. Don't add this to my profile.", "我今天在看天", "我朋友很喜欢画画",
                  "Imagine I am a pianist.", "I use a password", "Do I like bananas?"):
            _,call,card,action=await self.complete(q,response("Okay."),peers=(2,))
            self.assertEqual(set(definitions(call)),{"invite_buddy"},q)
            self.assertNotIn("evidence",str(definitions(call)))
            self.assertFalse(action.memory)
            self.assertIsNone(card.pending)
        self.assertEqual(self.store.read(22).text,"I like music")

    async def test_late_commit_cannot_restore_deleted_or_paused_data(self):
        text="I never miss a chance to build model trains"
        for op in ("delete","off","set"):
            self.store.manage(22,"on")
            _,_,card,_=await self.complete(text,remember(text),commit=False)
            self.store.manage(22,op,"I prefer jazz")
            card.commit()
            self.assertNotIn(text,self.store.read(22).text)

    async def test_only_one_matching_preference_can_be_corrected(self):
        old="My favorite fruit is banana"
        goal="I build model planes"
        self.store.manage(22,"on")
        self.store.manage(22,"set",profiles.SEP.join([old,goal]))
        new="My favorite fruit is now mango"
        await self.complete(new,remember(new,replaces=old))
        self.assertEqual(self.store.read(22).text,profiles.SEP.join([goal,new]))
        await self.complete("I like jazz",remember("I like jazz",replaces=goal))
        self.assertIn(goal,self.store.read(22).text)
        self.assertIn("I like jazz",self.store.read(22).text)
        self.assertLessEqual(profiles.size(self.store.read(22).text),1000)

    async def test_one_response_can_invite_and_remember_exactly_one_person(self):
        self.store.manage(22,"on")
        text="I love making toy rockets. Could you bring in a teammate to help with the motors?"
        result=invite("Rika","Give us a hand with the motors?", "member",
                      evidence=["I love making toy rockets.", "Could you bring in a teammate to help with the motors?"])
        visible,call,_,action=await self.complete(text,result,peers=(1,2))
        self.assertEqual(set(definitions(call)),{"invite_buddy","remember_profile"})
        self.assertEqual(action.peer,1)
        self.assertEqual(visible,"@Rika Give us a hand with the motors?")
        self.assertEqual(self.store.read(22).text,"I love making toy rockets")

    async def test_tool_outputs_cannot_override_owner_or_set_consent(self):
        for name,params in (("remember_profile",{"user_id":44}),("profile_on",{}),
                            ("delete_profile",{}),("remember_profile",{"enabled":True})):
            action=chat_tools.Turn()
            action.memory=True
            bad=function(name,reply="okay",evidence=["I love robots"],**params)
            self.assertFalse(action.decode([bad]))
            self.assertTrue(action.invalid)
            self.assertEqual(action.evidence,())


class IntegratedTurn(unittest.IsolatedAsyncioTestCase):
    deliver = test_summons.SixClients.deliver
    history = test_summons.SixClients.history
    sent = test_summons.SixClients.sent
    check_pair = test_summons.SixClients.check_pair

    def setUp(self):
        test_summons.SixClients.setUp(self)
        # Model both sides of the opt-in boundary explicitly. Two consecutive
        # Windows clock reads can round in opposite directions below one µs.
        with patch("profiles.time.time",return_value=1700000000.1234567):
            self.squad._profiles.manage(22,"on")
        self.sent_at=1700000001.0

    def message(self,*args,**kwargs):
        msg=test_summons.SixClients.message(self,*args,**kwargs)
        msg.created_at=datetime.fromtimestamp(self.sent_at,timezone.utc)
        return msg

    async def test_invited_bot_cannot_call_others_or_write_again(self):
        self.api.request.side_effect=[invite("Rika","Rika, what's your idea?", "member",
                                             evidence=["I like robots"]),response("A simple rover.")]
        copies=await self.deliver(text="Mimi, I like robots. Can we build a rover?")
        self.check_pair(copies,2,1)
        host,guest=self.api.request.await_args_list
        self.assertEqual(set(definitions(host)),{"remember_profile","invite_buddy"})
        self.assertEqual(definitions(guest),{})
        self.assertIn("I like robots",json.loads(guest.args[1]["messages"][1]["content"])["sender_card"])
        self.assertEqual(self.squad._profiles.read(22).version,2)

    async def test_message_just_before_opt_in_still_allows_invite_without_memory(self):
        self.sent_at=1700000000.123456
        self.assertLess(self.sent_at,self.squad._profiles.read(22).opted_at)
        self.api.request.side_effect=[invite("Rika","Want to make a rover?", "member"),
                                      response("Let's use two motors.")]
        copies=await self.deliver(text="Mimi, I like robots. Can we build a rover?")
        self.check_pair(copies,2,1)
        host,guest=self.api.request.await_args_list
        self.assertEqual(set(definitions(host)),{"invite_buddy"})
        self.assertNotIn("evidence",str(definitions(host)))
        self.assertEqual(definitions(guest),{})
        self.assertEqual(self.squad._profiles.read(22).text,"")

    async def test_failed_host_send_drops_proposed_memory_and_invitation(self):
        self.api.request.return_value=invite("Rika","Give us a hand?", "member",evidence=["I like robots"])
        msg=self.message(text="Mimi, I like robots. Ideas?",channel=self.channels[2])
        msg.reply.side_effect=OSError("simulated Discord failure")
        with self.assertRaises(OSError):
            await self.squad._handle(2,settings.APP_IDS[2],True,msg)
        self.assertFalse(self.sent())
        self.assertFalse(self.squad._voices[2].history)
        self.assertFalse(self.squad._profiles.read(22).text)
