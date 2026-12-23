"""Check real JSON envelopes offline: inviting a guest never touches a member's note."""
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


class ProfileActions(unittest.IsolatedAsyncioTestCase):
    setUp = test_profiles.Cards.setUp

    async def complete(self, text, result, *, peers=()):
        api=brain.DeepSeek(None,"fixture")
        api.request=AsyncMock(return_value=result)
        conv=brain.Conversation(api.complete,voice=0,tool_calls=True)
        card=profiles.Turn(self.store,22,True)
        action=chat_tools.Turn(peers)
        reply=await conv.chat((41,22),text,card=card,actions=action,available=peers)
        api.request.assert_awaited_once()
        card.commit()
        return reply,api.request.await_args,card,action

    async def test_remembering_never_changes_how_a_buddy_answers(self):
        text="I love making toy rockets. Could you bring in a teammate to help with the motors?"
        for enabled in (False,True):
            if enabled:
                self.store.manage(22,"on")
            _,call,_,_=await self.complete(text,response("Hi!"))
            self.assertNotIn("tools",call.args[1])
            visible,call,_,action=await self.complete(text,invite("Rika","Give us a hand with the motors?","member"),peers=(1,2))
            self.assertEqual(set(definitions(call)),{"invite_buddy"})
            self.assertNotIn("evidence",str(definitions(call)))
            self.assertEqual((action.peer,visible),(1,"@Rika Give us a hand with the motors?"))
            self.assertEqual(self.store.read(22).text,"I love making toy rockets" if enabled else "")
        self.assertIn("I love making toy rockets",str(call.args[1]["messages"]))

    async def test_tool_outputs_cannot_reach_a_note_or_set_consent(self):
        for name,params in (("remember_profile",{"evidence":["I love robots"]}),("profile_on",{}),("delete_profile",{}),
                            ("invite_buddy",{"buddy":"Rika","evidence":["I love robots"]})):
            action=chat_tools.Turn((1,))
            self.assertFalse(action.decode([function(name,reply="okay",**params)]))
            self.assertTrue(action.invalid)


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
        self.api.request.side_effect=[invite("Rika","Rika, what's your idea?", "member"),response("A simple rover.")]
        copies=await self.deliver(text="Mimi, I like robots. Can we build a rover?")
        self.check_pair(copies,2,1)
        host,guest=self.api.request.await_args_list
        self.assertEqual(set(definitions(host)),{"invite_buddy"})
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
        self.assertEqual(definitions(guest),{})
        self.assertEqual(self.squad._profiles.read(22).text,"")

    async def test_failed_host_send_drops_proposed_memory_and_invitation(self):
        self.api.request.return_value=invite("Rika","Give us a hand?", "member")
        msg=self.message(text="Mimi, I like robots. Ideas?",channel=self.channels[2])
        msg.reply.side_effect=OSError("simulated Discord failure")
        with self.assertRaises(OSError):
            await self.squad._handle(2,settings.APP_IDS[2],True,msg)
        self.assertFalse(self.sent())
        self.assertFalse(self.squad._voices[2].history)
        self.assertFalse(self.squad._profiles.read(22).text)
