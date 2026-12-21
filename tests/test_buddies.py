"""Human-triggered, one-hop peer invitations using six distinct client sessions."""
import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import discord

import acting
import brain
import buddies
import cast
import nearby
import settings
import test_auto_flow
import yuki


class Language(unittest.TestCase):
    def test_all_six_are_known_and_voice_specific_in_both_languages(self):
        for name in cast.EN:
            self.assertIn(name,buddies.direction())
        for text in ("how's it going?", "今天过得好吗？"):
            cues={acting.vocal_direction(i,text,[]) for i in range(6)}
            self.assertEqual(len(cues),6)
            self.assertNotIn("",cues)
        for text in ("I feel sad and overwhelmed.","Give me code","请解释 KV cache","我很难过"):
            self.assertFalse(acting.vocal_direction(2,text,[]))

    def test_explicit_speaker_changes_and_negatives(self):
        for text in ("😅I want Yuki to answer", "Can Yuki answer this?", "请柚希接话",
                     "😭 Could Yuki take the next turn instead?", "Could Yuki go next please?",
                     "能让柚希接下一句吗", "让Yuki接着说吧", "Could we have Yuki take this one?",
                     "我想让Yuki来回答","Ask Yuki", "I'd like Yuki to respond instead"):
            self.assertEqual(buddies.requested(text),5,text)
        for text in ("They said ask Yuki", "Don't ask Yuki", "Do you agree with Yuki?",
                     "I like Yuki", "Niko and Yuki", "Yuki is here", "I want Yuki to stop"):
            self.assertIsNone(buddies.requested(text),text)

    def test_allowlist_and_plain_text(self):
        for text in ("@Yuki, what's your bet?", "来听听@柚希 的想法", "＠YUKI pick a side!"):
            self.assertEqual(buddies.choose(text,(1,5)),5,text)
            self.assertEqual(buddies.tagged(text,5,42).count("<@42>"),1)
            self.assertNotIn("@",buddies.plain(text))
        for text in ("Yuki is our friend", "x@Yuki.example", "try @Yukiko", "@Koko", "@everyone",
                     "hey @Zeno", '"@Yuki" is how to call them', "@Yuki @Rika", "> @Yuki", chr(96)+"@Yuki"+chr(96)):
            self.assertIsNone(buddies.choose(text,(1,5)),text)
        self.assertTrue(buddies.declines("Don't invite anyone"))

    def test_invitation_keeps_the_line_budget_and_reindexes_links(self):
        self.enterContext(patch.object(nearby,"LIMIT",8))
        rows=[dict(speaker="someone",text="x"*130) for i in range(8)]
        rows[4].update(reply_to_line=1,reply_to="A")
        rows[7].update(reply_to_line=5,reply_to="B")
        kept=nearby.with_invitation(rows,"q"*180)
        self.assertEqual(len(kept),7)
        self.assertNotIn("reply_to_line",kept[3])
        self.assertEqual(kept[-1]["reply_to_line"],4)
        self.assertEqual(rows[-1]["reply_to_line"],5)
        self.assertLessEqual(180+sum(len(r["text"]) for r in kept),nearby.MAX_TOTAL)


class PeerEvents(unittest.IsolatedAsyncioTestCase):
    message=test_auto_flow.AutoFlow.message
    deliver=test_auto_flow.AutoFlow.deliver
    history=test_auto_flow.AutoFlow.history
    sent=test_auto_flow.AutoFlow.sent

    def setUp(self):
        test_auto_flow.AutoFlow.setUp(self)
        self.squad._auto._delay=60
        for ch in self.channels:
            ch.name="test-bot"

    def ready(self):
        self.squad._recent.clear()
        for v in self.squad._voices:
            v.last.clear()

    async def test_spontaneous_tag_with_no_human_instruction_and_one_hop_only(self):
        self.model.side_effect=["That's going to be close. @Yuki, place your bet!","I bet two candies! @Niko, next?"]
        copies=await self.deliver(text="Koko, two snails are racing!")
        self.assertEqual(sum(m.reply.await_count for m in copies),1)
        call=copies[0].reply.await_args
        self.assertIn(f"<@{settings.APP_IDS[5]}>",call.args[0])
        self.assertEqual(call.kwargs["allowed_mentions"].to_dict(),{"parse":[],"users":[settings.APP_IDS[5]]})
        self.assertEqual(len(self.sent()),1)
        guest=self.channels[5].send.await_args
        self.assertEqual(guest.kwargs["allowed_mentions"].to_dict(),{"parse":[]})
        self.assertNotIn("@",guest.args[0])
        self.assertIs(guest.kwargs["reference"],copies[0].reply.return_value)
        self.assertFalse(self.squad._auto._pending)
        self.assertEqual(self.model.await_count,2)
        req=self.model.await_args.args[0]
        scene=json.loads(req[-2]["content"])
        self.assertEqual(scene["invited_by"],"Koko")
        self.assertIn("place your bet",scene["invitation"])
        self.assertEqual(scene["original_member_question"],"two snails are racing!")
        self.assertIn("teammate's invitation",req[-1]["content"])
        self.assertEqual(self.squad._voices[5].history[(settings.TEST_CHANNEL_ID,22)][1][-2]["content"],
                         "two snails are racing!")
        self.assertEqual(self.squad.follow.active(settings.TEST_CHANNEL_ID,22,5),5)
        self.assertIsNone(self.squad.follow.active(settings.TEST_CHANNEL_ID,22,0))
        self.ready()
        self.model.side_effect=["A very speedy snail!"]
        after=await self.deliver(mid=103,text="why?")
        after[5].reply.assert_awaited_once()
        self.assertEqual(sum(m.reply.await_count for m in after),1)

    async def test_niko_hands_back_original_tease_request(self):
        key=(settings.TEST_CHANNEL_ID,22)
        self.squad._speaker[key[0]]=(100,22,0)
        self.squad._published(key,100,4,"Tease me","Let me borrow that microphone.")
        self.squad.follow.start(*key,4,4)
        self.model.side_effect=["Yuki, the floor is yours. 🎤","Who ordered a roast? 😼"]
        copies=await self.deliver(text="😅I want Yuki to answer")
        self.assertEqual(self.model.await_count,2)
        self.assertIn(f"<@{settings.APP_IDS[5]}>",copies[4].reply.await_args.args[0])
        self.assertIn(yuki.EN,self.channels[5].send.await_args.args[0])
        self.assertEqual(self.model.await_args.args[0][-1]["content"],"Tease me")
        self.assertEqual(self.squad.follow.active(*key,5),5)
        self.assertEqual(len(self.sent()),1)

    async def test_emoji_switch_then_tease_goes_to_yuki_without_rescue(self):
        self.model.side_effect=["A bad joke.", "Yuki, your turn!", "A worse joke.", "Nice try!"]
        await self.deliver(text="Niko, tell me a terrible joke.")
        self.ready()
        switch=await self.deliver(mid=102,text="😭 Could Yuki take the next turn instead?")
        self.assertEqual(sum(m.reply.await_count for m in switch),1)
        self.assertEqual(switch[4].reply.await_args.kwargs["allowed_mentions"].to_dict(),
                         {"parse":[],"users":[settings.APP_IDS[5]]})
        self.assertEqual(self.model.await_args.args[0][-1]["content"],"tell me a terrible joke.")
        self.assertTrue(json.loads(self.model.await_args.args[0][-2]["content"])["requested_switch"])
        self.assertEqual(len(self.sent()),1)
        self.ready()
        tease=await self.deliver(mid=103,text="Could you tease me a bit?")
        self.assertEqual(sum(m.reply.await_count for m in tease),1)
        self.assertEqual(tease[5].reply.await_args.args[0].count(yuki.EN),1)
        self.assertEqual(self.model.await_count,4)
        self.assertFalse(self.squad._auto._pending)
        self.assertEqual(self.squad.follow.active(settings.TEST_CHANNEL_ID,22,5),5)

    async def test_private_note_stays_with_human_guest_cannot_write_again(self):
        for owner in (22,33):
            self.squad._profiles.manage(owner,"on")
        self.squad._profiles.manage(33,"set","never include bananas")
        self.model.side_effect=["Nice! @Zeno, ideas?\n[[PROFILE_NOTE]] I like robots",
                                "Try wheels.\n[[PROFILE_NOTE]] I like fruit"]
        copies=await self.deliver(text="Mimi, I like robots.")
        req=self.model.await_args.args[0]
        self.assertIn("I like robots",json.loads(req[1]["content"])["sender_card"])
        self.assertNotIn("never include bananas",str(self.model.await_args_list))
        self.assertNotIn("PROFILE_NOTE",req[0]["content"])
        self.assertEqual(self.squad._profiles.read(22).text,"I like robots")
        self.assertEqual(self.squad._profiles.read(22).version,2)
        self.assertNotIn("PROFILE_NOTE",copies[2].reply.await_args.args[0])
        self.assertEqual(self.channels[3].send.await_args.args[0],"Try wheels.")

    async def test_no_loops_from_real_bot_echo_webhooks_foreign_servers_or_dms(self):
        for extra in ("bot","webhook","foreign"):
            msg=self.message(text=f"<@{settings.APP_IDS[5]}> go on")
            msg.mentions=[NS(id=settings.APP_IDS[5])]
            if extra=="bot":
                msg.author=NS(id=settings.APP_IDS[0],bot=True)
            if extra=="webhook":
                msg.webhook_id=123
            if extra=="foreign":
                msg.guild=NS(id=-1)
            await self.squad._handle(5,settings.APP_IDS[5],True,msg)
            msg.reply.assert_not_awaited()
        self.model.assert_not_awaited()
        dm=self.message(text="I want Yuki to answer",channel=Mock(spec=discord.DMChannel,id=999,guild=None))
        self.model.return_value="@Yuki, reply?"
        await self.squad._handle(4,settings.APP_IDS[4],True,dm)
        dm.reply.assert_awaited_once()
        self.assertNotIn("@",dm.reply.await_args.args[0])
        self.assertFalse(self.sent())

    async def test_unavailable_self_and_unapproved_mention_get_no_ping(self):
        self.squad._listeners[5].is_ready.return_value=False
        self.model.side_effect=["@Yuki, hey!", "@Koko, hi!","@everyone hi!","@Niko, pick!"]
        for index,text in enumerate(("Koko, bet on one", "Koko, one more", "Koko, go on", "Koko, don't tag anyone")):
            self.ready()
            copies=await self.deliver(mid=101+index,text=text)
            self.assertEqual(copies[0].reply.await_args.kwargs["allowed_mentions"].to_dict(),{"parse":[]})
        self.assertFalse(self.sent())

    async def test_cancelled_or_failed_guest_keeps_only_confirmed_message(self):
        self.model.side_effect=["@Yuki, a wager?", "I'm in!"]
        self.channels[5].send.side_effect=OSError("offline")
        copies=await self.deliver(text="Niko, who's ready for a race?")
        copies[4].reply.assert_awaited_once()
        self.assertTrue(self.squad._voices[4].history)
        self.assertFalse(self.squad._voices[5].history)
        self.assertEqual(self.squad.follow.active(settings.TEST_CHANNEL_ID,22,4),4)
        self.ready()
        self.channels[5].send.reset_mock()
        async def disappearing(messages):
            if "buddy_invite" in str(messages):
                self.squad._cancel_message(settings.TEST_CHANNEL_ID,102)
                return "Do not post me."
            return "@Yuki, wanna bet?"
        self.model.side_effect=disappearing
        await self.deliver(mid=102,text="Niko, try something funny")
        self.channels[5].send.assert_not_awaited()
        self.assertFalse(self.squad._voices[5].history)
