"""Synthetic, offline tests for a single guest in a busy public channel."""
import asyncio
import json
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import brain
import buddies
import followup
import name_call
import settings
import test_summons as fixtures


class InvitationWords(unittest.TestCase):
    def test_verb_is_normalized_only_in_a_complete_short_request(self):
        for s in ("@ them out", "Please @ them!", "＠他们", "叫他们出来", "帮我 @ 他们一下"):
            text=buddies.normalize_ping(s)
            self.assertFalse(followup.private_text(text),s)
            self.assertEqual(buddies.shortlist(text,"Niko, Mimi, Niko and Zeno",0),(4,2,3))
            self.assertEqual(buddies.requested(text,"I think it's Rika."),1)
        for s in ("Koko, @ them", "Rika @ them out!", "Niko，@他们"):
            self.assertTrue(name_call.safe(s),s)
            self.assertNotIn("@",buddies.normalize_ping(s))
        for s in ("Koko foo@them.example", "Koko @everyone", "Koko @here", "Koko <@123>",
                  "Koko <@&321>", "Koko @ another", "Koko @ them out example.com",
                  "Koko: don't @ them", "Koko > @ them", "Koko @ them\n@here",
                  "Koko @ them mail@example.org", "Koko @ them #private", "Koko @ them /abc"):
            self.assertEqual(buddies.normalize_ping(s),s,s)
            self.assertFalse(name_call.safe(s),s)
        self.assertTrue(followup.private_text("@ them out"))
        self.assertFalse(buddies.shortlist("tag them","Mimi or Rika?",0))
        self.assertFalse(buddies.shortlist("bring her in","Mimi and Rika",0))

    def test_microphone_by_trait_and_plain_direct_calls(self):
        for s,i in (("Pass the microphone to whoever teases the most",5),
                    ("Hand the mic to the best teaser",5),
                    ("Give the floor to the quiet lynx",3),
                    ("把麦克风交给最会捉弄人的那位",5),
                    ("把话筒递给害羞的猫头鹰",2)):
            self.assertTrue(buddies.asks_for_buddy(s),s)
            self.assertEqual(buddies.requested(s),i,s)
        for s in ("Don't hand the mic to the prankster", "I said pass the mic to the cat",
                  "Translate 'give the floor to the owl'", "别把话筒给猫头鹰", "A cute cat."):
            self.assertFalse(buddies.asks_for_buddy(s),s)
            self.assertIsNone(buddies.request(s),s)
        self.assertIn("@Yuki",buddies.render_invitation("Yuki, come show us!",(1,5)))
        self.assertNotIn("@",buddies.render_invitation("Yuki is funny.",(1,5)))


class BusyRoom(unittest.IsolatedAsyncioTestCase):
    setUp=fixtures.SixClients.setUp
    message=fixtures.SixClients.message
    deliver=fixtures.SixClients.deliver
    history=fixtures.SixClients.history
    sent=fixtures.SixClients.sent
    ready=fixtures.SixClients.ready
    check_pair=fixtures.SixClients.check_pair

    def seed(self, answer="Niko is fast, Mimi is precise and Zeno is calm."):
        key=(settings.TEST_CHANNEL_ID,22)
        self.squad._speaker[key[0]]=(100,22,time.monotonic())
        self.squad._published(key,100,0,"Who can run a puzzle night?",answer)
        self.squad.follow.start(*key,0,0)

    async def test_plural_uses_only_confirmed_names_and_passes_the_actual_subject(self):
        self.seed()
        self.api.request.side_effect=[fixtures.invite("Mimi","Mimi, your move!","member"),
                                      fixtures.response("I can make a crossword!")]
        copies=await self.deliver(text="@ them out")
        self.check_pair(copies,0,2)
        host,guest=self.api.request.await_args_list
        enum=fixtures.definitions(host)["invite_buddy"]["properties"]["buddy"]["enum"]
        self.assertEqual(enum,["Niko","Mimi","Zeno"])
        self.assertNotIn("@",host.args[1]["messages"][-1]["content"])
        msgs=guest.args[1]["messages"]
        scene=json.loads(msgs[-2]["content"])
        self.assertIn("Who can run a puzzle night?",str(host.args[1]["messages"]))
        self.assertNotIn("referent",scene)
        self.assertTrue(scene["summoned"])
        self.assertNotIn("requested_switch",scene)
        self.assertIn("You have arrived",msgs[-1]["content"])
        self.assertNotIn("ping them",str(msgs[1:]))
        self.assertNotIn("Who can run",str(msgs[1:]))
        self.assertFalse(fixtures.definitions(guest))

    async def test_repeated_host_name_and_plain_answer_still_create_one_real_mention(self):
        self.seed()
        self.squad._listeners[4].is_ready.return_value=False
        self.api.request.side_effect=[fixtures.response("I have an idea!"),fixtures.response("A riddle!")]
        copies=await self.deliver(text="Koko, please @ them out")
        self.check_pair(copies,0,2)
        self.assertEqual(self.api.request.await_count,2)

    async def test_real_mention_and_single_referent(self):
        self.seed("The good commentator is Niko.")
        self.api.request.side_effect=[fixtures.response("That sounds fun."),fixtures.response("Whoa!")]
        msg=self.message(text=f"<@{settings.APP_IDS[0]}> @ them")
        msg.mentions=[NS(id=settings.APP_IDS[0])]
        await self.squad._handle(0,settings.APP_IDS[0],True,msg)
        self.check_pair([msg],0,4)

    async def test_no_leak_to_another_member_or_old_or_ambiguous_subject(self):
        self.seed()
        other=await self.deliver(text="Koko, @ them out",uid=55)
        self.assertIn("Which buddy",other[0].reply.await_args.args[0])
        self.seed("Mimi or Zeno?")
        unclear=await self.deliver(mid=102,text="Koko, @ them")
        self.assertIn("Which buddy",unclear[0].reply.await_args.args[0])
        self.ready()
        self.seed()
        self.squad.follow._clock=lambda:time.monotonic()+181
        old=await self.deliver(mid=103,text="Koko, @ them out")
        self.assertIn("Which buddy",old[0].reply.await_args.args[0])
        self.assertFalse(self.sent())
        self.api.request.assert_not_awaited()

    async def test_model_cannot_expand_the_list(self):
        self.seed()
        self.api.request.side_effect=[fixtures.invite("Yuki","Yuki, hello!"),fixtures.response("Okay.")]
        copies=await self.deliver(text="Koko @ them")
        self.assertEqual(copies[0].reply.await_args.kwargs["allowed_mentions"].to_dict(),{"parse":[]})
        self.assertFalse(self.sent())

    async def test_normalized_gate_and_confirmed_discord_reply_are_distinct_steps(self):
        self.seed()
        async def gate(complete,text,candidates,active,excerpts):
            self.assertEqual(text,"Koko, ping them")
            self.assertEqual(candidates,(0,))
            return 0
        async def post(*args,**kwargs):
            await self.deliver(mid=102,uid=55,text="Just got here.")
            return NS(id=103)
        self.api.request.side_effect=[fixtures.invite("Zeno","Zeno, any ideas?","member"),
                                      fixtures.response("How about a logic grid?")]
        msg=self.message(text="Koko @ them")
        msg.reply.side_effect=post
        with patch.object(name_call,"decide",gate):
            await self.squad._handle(0,settings.APP_IDS[0],True,msg)
        self.assertEqual(self.channels[3].send.await_args.kwargs["reference"].id,103)
        self.assertEqual(len(self.sent()),1)
        self.assertIsNone(self.squad.follow.active(settings.TEST_CHANNEL_ID,22,3))

    async def test_busy_guests_are_excluded_before_the_model_selects_one(self):
        self.seed()
        for i in (4,2):
            self.squad._voices[i].day=brain.now().date()
            self.squad._voices[i].daily=200
        self.api.request.side_effect=[fixtures.invite("Zeno","Zeno, any ideas?","member"),
                                      fixtures.response("Try a maze.")]
        copies=await self.deliver(text="@ them out")
        self.check_pair(copies,0,3)
        schema=fixtures.definitions(self.api.request.await_args_list[0])
        self.assertEqual(schema["invite_buddy"]["properties"]["buddy"]["enum"],["Zeno"])

    async def test_timeout_after_post_is_one_safe_notice_without_any_new_route_or_memory(self):
        self.api.request.side_effect=[fixtures.invite("Zeno","Zeno, best counterpoint?"),
                                      brain.ServiceError("never display a provider response","timeout")]
        copies=await self.deliver(text="Rika, start a debate.")
        guest=self.channels[3].send.await_args
        self.assertEqual(len(self.sent()),1)
        self.assertEqual(guest.args[0],brain.CHAT_ERRORS["timeout"])
        self.assertIs(guest.kwargs["reference"],copies[1].reply.return_value)
        self.assertEqual(guest.kwargs["allowed_mentions"].to_dict(),{"parse":[]})
        self.assertFalse(self.squad._voices[3].history)
        self.assertEqual(self.squad.follow.active(settings.TEST_CHANNEL_ID,22,1),1)

    async def test_no_hollow_mention_when_budget_runs_out(self):
        self.squad._recent.extend((time.monotonic(),99) for _ in range(29))
        self.api.request.return_value=fixtures.invite("Zeno","Zeno, any ideas?")
        copies=await self.deliver(text="Rika, find a second opinion.")
        call=copies[1].reply.await_args
        self.assertNotIn("@",call.args[0])
        self.assertIn("can’t reach Zeno",call.args[0])
        self.assertEqual(call.kwargs["allowed_mentions"].to_dict(),{"parse":[]})
        self.assertFalse(self.sent())
        self.assertEqual(self.api.request.await_count,1)

    async def test_other_author_arrives_while_host_is_thinking(self):
        async def generate(url,body):
            if "tools" in body:
                await self.deliver(mid=102,uid=55,text="Just stopping by.")
                return fixtures.response("I nominate Yuki. Yuki, come show us a trick!")
            return fixtures.response("Got your ribbon! 😼")
        self.api.request.side_effect=generate
        copies=await self.deliver(text="Koko, hand the mic to whoever is the best teaser.")
        self.assertIn(f"<@{settings.APP_IDS[5]}>",copies[0].reply.await_args.args[0])
        self.assertEqual(len(self.sent()),1)
        self.assertIs(self.sent()[0].kwargs["reference"],copies[0].reply.return_value)
        self.assertIsNone(self.squad.follow.active(settings.TEST_CHANNEL_ID,22,5))
        self.assertEqual(self.squad._speaker[settings.TEST_CHANNEL_ID][:2],(102,55))
        self.assertNotIn(settings.TEST_CHANNEL_ID,self.squad._topics)

    async def test_committed_spontaneous_guest_keeps_reference_without_stealing_the_next_chat(self):
        entered,go=asyncio.Event(),asyncio.Event()
        async def generate(url,body):
            if "tools" not in body:
                entered.set()
                await go.wait()
                return fixtures.response("I'd argue the opposite. @Niko, next?")
            if body["messages"][-1]["content"]=="choose a debate partner":
                return fixtures.invite("Zeno","Zeno, can you defend the other side?")
            return fixtures.response("A leaf is a good bookmark.")
        self.api.request.side_effect=generate
        batch=[self.message(channel=c,text="Rika, choose a debate partner") for c in self.channels]
        jobs=asyncio.gather(*(self.squad._handle(i,settings.APP_IDS[i],True,m) for i,m in enumerate(batch)))
        try:
            await asyncio.wait_for(entered.wait(),2)
            for j in range(3):
                await self.deliver(mid=102+j,uid=55,text=f"Passing by {j}")
            await self.deliver(mid=105,uid=55,text="Mimi, pick a bookmark")
        finally:
            go.set()
            await jobs
        self.assertIn(f"<@{settings.APP_IDS[3]}>",batch[1].reply.await_args.args[0])
        self.assertEqual(sum(m.reply.await_count for m in batch),1)
        self.assertEqual(len(self.sent()),1)
        guest=self.channels[3].send.await_args
        self.assertIs(guest.kwargs["reference"],batch[1].reply.return_value)
        self.assertEqual(guest.kwargs["allowed_mentions"].to_dict(),{"parse":[]})
        self.assertNotIn("@",guest.args[0])
        cid=settings.TEST_CHANNEL_ID
        self.assertEqual(self.squad.follow.active(cid,55,2),2)
        self.assertIsNone(self.squad.follow.active(cid,22,3))
        self.assertEqual(self.squad._topics[cid][-1].user,55)
        self.assertEqual(self.api.request.await_count,3)

    async def _cancel_guest(self,mode):
        host=self.message(text="Rika, pick a debate partner")
        host.reply.return_value=NS(id=109)
        async def generate(url,body):
            if "tools" in body:
                return fixtures.invite("Zeno","Zeno, your argument?")
            if mode=="stop":
                await self.deliver(mid=111,uid=22,text="stop")
            elif mode=="supersede":
                # A fresh message to a human supersedes without starting a
                # new AI classification inside this simulated API call.
                change=self.message(mid=111,uid=22,text="<@42> one more idea")
                change.mentions=[NS(id=42)]
                await self.squad._handle(1,settings.APP_IDS[1],True,change)
            elif mode=="offline":
                self.squad._listeners[3].is_ready.return_value=False
            else:
                self.squad._cancel_message(settings.TEST_CHANNEL_ID,109 if mode=="host" else 101)
            return fixtures.response("This must never be posted.")
        self.api.request.side_effect=generate
        await self.squad._handle(1,settings.APP_IDS[1],True,host)
        self.assertIn(f"<@{settings.APP_IDS[3]}>",host.reply.await_args.args[0])
        self.assertEqual(self.api.request.await_count,2)
        self.assertFalse(self.sent())
        self.assertFalse(self.squad._voices[3].history)

    async def test_stop(self):
        await self._cancel_guest("stop")

    async def test_same_author_supersedes(self):
        await self._cancel_guest("supersede")

    async def test_guest_disconnected(self):
        await self._cancel_guest("offline")

    async def test_edit_or_delete_source(self):
        await self._cancel_guest("source")

    async def test_edit_or_delete_invitation(self):
        await self._cancel_guest("host")
