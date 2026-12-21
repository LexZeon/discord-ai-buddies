"""Offline scenarios for name routing, Discord Reply and language-specific voices."""
import asyncio
import json
import re
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import discord

import acting
import brain
import cast
import name_call
import service
import settings
import short_chat
import test_auto_flow


FIRST_REQUEST = ("Okay Rika, I want you to help plan a new space-themed bot for a board game, "
                 "could you write its first line about a missing satellite?")
SECOND_REQUEST = ("Okay Rika let's say our game needs a single answer, "
                  "should the station have a garden or an observatory?")


def result(name):
    return json.dumps({"speaker":name})


class Names(unittest.IsolatedAsyncioTestCase):
    def test_discord_py_resolves_real_reply_type_even_without_a_mention(self):
        channel=Mock(spec=discord.TextChannel,id=settings.TEST_CHANNEL_ID,
                     guild=NS(id=settings.GUILD_ID,get_member=lambda i:None))
        state=Mock()
        state.store_user=lambda item,**kw:NS(bot=item.get("bot",False),id=int(item["id"]))

        def payload(mid,user,text,bot=False):
            return dict(id=str(mid),channel_id=str(channel.id),guild_id=str(channel.guild.id),type=0,
                        author=dict(id=str(user),username="Example",discriminator="0",avatar=None,bot=bot),
                        mentions=[],mention_roles=[],mention_everyone=False,pinned=False,attachments=[],
                        embeds=[],flags=0,content=text,tts=False,edited_timestamp=None)
        for i in range(6):
            for ping in (True,False):
                parent=payload(777,settings.APP_IDS[i],"Mm…",True)
                data=payload(778,222,"how did you learn French?")
                data.update(type=19,message_reference=dict(channel_id=str(channel.id),
                            guild_id=str(channel.guild.id),message_id="777"),referenced_message=parent)
                if ping:
                    data["mentions"]=[parent["author"]]
                msg=discord.Message(state=state,channel=channel,data=data)
                self.assertEqual(len(msg.mentions),int(ping))
                self.assertEqual(service._replied_buddy(msg),i)

    def test_whole_names_and_mixed_scripts(self):
        self.assertEqual(cast.mentioned("Okay Rika and RIKA, Yuki 😼"), (1,5))
        self.assertEqual(cast.mentioned("原来你是阿拓，呐Koko也来试试，柚希呢"), (1,0,5))
        self.assertEqual(cast.mentioned("okay ｒｉｋａ what now"),(1,))
        self.assertEqual(cast.mentioned("Yukiko Rikard Koko_1 Niko22 aMimi ZenoBot"),())
        for i in range(6):
            self.assertEqual(cast.mentioned(f"🤔 {cast.EN[i].upper()}? {cast.NAMES[i]}呀"),(i,))

    def test_privacy_and_control_limits(self):
        for text in ("hey Rika my password is qwerty", "no reply Rika", "Rika sk-"+"x"*26,
                     "oh Rika profile set reading", "hey Rika https://example.org/",
                     "/help Yuki", "> Hey Koko", "email@rika.example", "Mimi 验证码 666",
                     "hey <@321> call Niko", "Mimi别回复", "Rika 12345678"):
            self.assertFalse(name_call.safe(text),text)
        for text in (FIRST_REQUEST,SECOND_REQUEST,"I meant to ask someone else Rika","ok @Rika, thoughts?",
                     "Koko, how do token embeddings work?"):
            self.assertTrue(name_call.safe(text),text)

    async def test_decision_can_only_select_a_candidate_or_the_active_buddy(self):
        for bad in ('{"speaker":"Koko"}','{"speaker":"Rika","invite":"Yuki"}',
                    '{"speaker":"Yuki","speaker":"Rika"}','{"speaker":true}',
                    '{"speaker":1}', '{"speaker":"<@111>"}', 'Rika', None, "{}", "[]",result(None),
                    result("x"*170),TimeoutError(),brain.ServiceError("busy","busy")):
            model=AsyncMock(side_effect=[bad])
            self.assertIsNone(await name_call.decide(model,SECOND_REQUEST,(1,),None,[]),bad)
            model.assert_awaited_once()
        decision=await name_call.decide(AsyncMock(return_value=result("Zeno")),"do you agree with Mimi?",(2,),3,[])
        self.assertEqual(decision,3)

    async def test_anonymous_gate_only_sees_allowed_context_and_raw_question(self):
        model=AsyncMock(return_value=result("rika"))
        row=dict(speaker="you",kind="member",text="Do we need a gym?",display_name="Secret Label",
                 sent_at="2025-02-10 12:00",channel="general",id=338,reply_to="Rika")
        self.assertEqual(await name_call.decide(model,SECOND_REQUEST,(1,),None,[row]),1)
        msgs=model.await_args.args[0]
        self.assertEqual(model.await_args.kwargs,{"max_tokens":32,"json_mode":True})
        self.assertNotIn(SECOND_REQUEST,msgs[0]["content"])
        data=json.loads(msgs[1]["content"])
        self.assertEqual(data["message"],SECOND_REQUEST)
        self.assertEqual(data["recent"],[dict(speaker="asker",kind="member",text=row["text"],reply_to="Rika")])
        self.assertEqual(data["candidates"],{"Rika":"阿拓"})


class Gateway(unittest.IsolatedAsyncioTestCase):
    message=test_auto_flow.AutoFlow.message
    deliver=test_auto_flow.AutoFlow.deliver
    history=test_auto_flow.AutoFlow.history
    finish_timers=test_auto_flow.AutoFlow.finish_timers
    sent=test_auto_flow.AutoFlow.sent

    def setUp(self):
        test_auto_flow.AutoFlow.setUp(self,real_router=True)
        self.squad._auto._delay=60
        self.squad._channels.all_public=True
        self.cid=settings.TEST_CHANNEL_ID
        for ch in self.channels:
            ch.name="test-bot"

    def ready(self):
        self.squad._recent.clear()
        for v in self.squad._voices:
            v.last.clear()

    def check_one(self, copies, expected):
        self.assertEqual([i for i,m in enumerate(copies) if m.reply.await_count],[expected])
        copies[expected].reply.assert_awaited_once()
        self.assertFalse(copies[expected].reply.await_args.kwargs["mention_author"])
        self.assertFalse(self.squad._auto._pending)
        self.assertFalse(self.sent())

    async def test_interleaved_member_questions_and_voice_ownership(self):
        self.model.side_effect=[result("Rika"),"I can help draft it.",
                                result("Rika"),"Both could work.",
                                result("Rika"),"Fair!",'{"mode":"emoji","text":"😅"}',
                                result("Rika"),"I would pick the garden."]
        await self.deliver(mid=100,uid=33,text="There is a map on the wall")
        self.check_one(await self.deliver(mid=101,uid=22,text=FIRST_REQUEST),1)
        await self.deliver(mid=102,uid=33,text="maybe some plants")
        self.ready()
        self.check_one(await self.deliver(mid=103,uid=22,text="Rika, how would you design a space station"),1)
        self.check_one(await self.deliver(mid=104,uid=33,text="I meant to ask someone else Rika"),1)
        self.ready()
        self.check_one(await self.deliver(mid=105,uid=33,text="😭"),1)
        self.ready()
        self.check_one(await self.deliver(mid=106,uid=22,text=SECOND_REQUEST),1)
        self.assertEqual(self.model.await_count,9)
        self.assertEqual(self.squad.follow.active(self.cid,22,1),1)
        self.assertIsNone(self.squad.follow.active(self.cid,33,1))
        final=self.model.await_args.args[0]
        self.assertEqual(final[-1]["content"],SECOND_REQUEST)
        self.assertEqual(json.loads(final[-2]["content"])["trigger"],"name")
        self.assertNotIn("Fair!",str(final))

    async def test_simultaneous_gateways_share_one_judgement_one_read_one_reply(self):
        for i in range(6):
            self.ready()
            q=f"Hold up, {cast.EN[i]}, what do you mean?"
            self.model.side_effect=[result(cast.EN[i]),"I'll explain."]
            copies=[self.message(mid=131+i,channel=ch,text=q) for ch in self.channels]
            await asyncio.gather(*(self.squad._handle(n,settings.APP_IDS[n],True,copies[n])
                                   for n in reversed(range(6))))
            self.check_one(copies,i)
            await self.squad._handle(i,settings.APP_IDS[i],True,copies[i])
            copies[i].reply.assert_awaited_once()
            self.assertEqual(self.model.await_count,(i+1)*2)
        self.assertEqual(sum(ch.history.call_count for ch in self.channels),6)

    async def test_comments_timeout_and_malformed_decision_never_ping_or_read_profile(self):
        self.model.side_effect=[result(None),result("Zeno"),"broken",TimeoutError()]
        with patch.object(self.squad._profiles,"read",side_effect=AssertionError("profile leaked")):
            for j,text in enumerate(("Rika said that.","We saw Rika earlier.",
                                     "I heard about Rika","Rika is really funny")):
                copies=await self.deliver(mid=101+j,text=text)
                self.assertFalse(any(m.reply.called for m in copies))
                self.assertFalse(self.squad._auto._pending)
                self.assertFalse(self.sent())
        self.assertEqual(self.model.await_count,4)
        self.assertFalse(self.squad.follow._routes)
        self.assertFalse(any(v.history for v in self.squad._voices))

    async def test_named_member_and_discussed_person_are_distinct(self):
        self.model.side_effect=[result("Zeno"),"I agree with Mimi.",result("Zeno"),"Yes."]
        self.check_one(await self.deliver(text="Mimi said this. Zeno, do you agree?"),3)
        self.ready()
        self.check_one(await self.deliver(mid=102,text="Do you agree with Mimi?"),3)
        gate=json.loads(self.model.await_args_list[2].args[0][-1]["content"])
        self.assertEqual(gate["active"],"Zeno")
        self.assertEqual(list(gate["candidates"]),["Mimi"])

    async def test_reply_by_another_person_does_not_cancel_a_direct_call(self):
        started,release=asyncio.Event(),asyncio.Event()
        async def model(messages,**kwargs):
            if kwargs.get("json_mode"):
                started.set()
                await release.wait()
                return result("Rika")
            return "Yes, good question."
        self.model.side_effect=model
        pending=asyncio.create_task(self.deliver(text=FIRST_REQUEST))
        await asyncio.wait_for(started.wait(),2)
        await self.deliver(mid=102,uid=33,text="They don't actually have agent abilities")
        release.set()
        copies=await asyncio.wait_for(pending,2)
        copies[1].reply.assert_awaited_once()
        self.assertEqual(self.model.await_count,2)
        self.assertIsNone(self.squad.follow.active(self.cid,22,1))
        self.assertEqual(self.squad._speaker[self.cid][1],33)
        self.assertEqual(self.squad._auto._pending[self.cid][0],102)

    async def test_cancel_edit_delete_and_rights_before_and_after_decision(self):
        for j,when in enumerate(("read","judge","reply","rights","stop")):
            self.ready()
            mid=201+j*10
            async def read(_):
                if when=="read":
                    self.squad._cancel_message(self.cid,mid)
                return []
            async def model(messages,**kw):
                if kw.get("json_mode"):
                    if when=="judge":
                        self.squad._cancel_message(self.cid,mid)
                    if when=="stop":
                        await self.deliver(mid=mid+1,text="stop")
                    if when=="rights":
                        for ch in self.channels:
                            ch.permissions_for.return_value.send_messages=False
                    return result("Rika")
                self.squad._cancel_message(self.cid,mid)
                return "Must be discarded."
            self.model.side_effect=model
            self.squad._nearby=read
            self.model.reset_mock()
            copies=await self.deliver(mid=mid,text=SECOND_REQUEST)
            self.assertFalse(any(m.reply.called for m in copies),when)
            self.assertEqual(self.model.await_count,{"read":0,"reply":2}.get(when,1),when)
            self.assertFalse(self.squad._voices[1].history)
            for ch in self.channels:
                ch.permissions_for.return_value.send_messages=True

    async def test_protected_messages_never_reach_name_judge(self):
        for j, text in enumerate(("Oh Rika no reply", "Rika, my password is secret",
                                  "hey Rika, look at https://example.org", "Rika API key: example",
                                  "Koko help", "Zeno, who am I?", "Rika stop", "Koko forget")):
            self.ready()
            await self.deliver(mid=101+j,text=text)
        self.model.assert_not_awaited()
        self.assertFalse(self.squad._auto._pending)

    async def test_no_expanded_routing_on_ineligible_sources(self):
        for kind in ("webhook","other","dm_name_disabled","bot","foreign","attachment","role",
                     "private","roles","read_only","sticker","mention_everyone"):
            for i,ch in enumerate(self.channels):
                m=self.message(mid=500+i,text="Well then Rika, what now?",channel=ch)
                if kind=="webhook": m.webhook_id=333
                if kind=="other": m.mentions=[NS(id=333)];m.content="<@333> tell Rika later"
                if kind=="bot": m.author.bot=True
                if kind=="foreign": m.guild=NS(id=443)
                if kind=="attachment": m.attachments=[object()]
                if kind=="role": m.role_mentions=[object()]
                if kind=="private": ch.permissions_for.return_value.view_channel=False
                if kind=="roles": ch.id=settings.ROLES_CHANNEL_ID
                if kind=="read_only": ch.permissions_for.return_value.send_messages=False
                if kind=="sticker": m.stickers=[object()]
                if kind=="mention_everyone": m.mention_everyone=True
                await self.squad._handle(i,settings.APP_IDS[i],kind!="dm_name_disabled",m)
                m.reply.assert_not_awaited()
                ch.permissions_for.return_value.view_channel=True
                ch.permissions_for.return_value.send_messages=True
                ch.id=self.cid
        self.model.assert_not_awaited()

    def reply_message(self, i, *, mid=201, text="how did you learn French?", ping=False, target=1, parent_id=177):
        ch=self.channels[i]
        m=self.message(mid=mid,uid=33,text=text,channel=ch)
        m.type=discord.MessageType.reply
        parent=self.message(mid=parent_id,uid=settings.APP_IDS[target],text="Hmph, okay.",bot=True,channel=ch)
        m.reference=NS(type=discord.MessageReferenceType.default,channel_id=self.cid,
                       message_id=parent_id,guild_id=settings.GUILD_ID,resolved=parent)
        if ping:
            m.mentions=[parent.author]
        return m

    async def deliver_replies(self,copies):
        for i,m in enumerate(copies):
            await self.squad._handle(i,settings.APP_IDS[i],True,m)

    async def test_discord_reply_works_with_pings_on_or_off_without_an_existing_conversation(self):
        self.model.return_value="I can switch languages."
        for j,ping in enumerate((False,True)):
            self.ready()
            self.squad._speaker[self.cid]=(190,22,1)
            self.squad.follow.start(self.cid,22,1,1)
            copies=[self.reply_message(i,mid=201+j,ping=ping) for i in range(6)]
            await self.deliver_replies(copies)
            self.check_one(copies,1)
            self.assertEqual(self.squad.follow.active(self.cid,33,1),1)
            self.assertIsNone(self.squad.follow.active(self.cid,22,1))
            self.assertEqual(self.model.await_count,j+1)
            msgs=self.model.await_args.args[0]
            self.assertEqual(json.loads(msgs[-2]["content"])["trigger"],"reply")
            self.assertEqual(msgs[-1]["content"],"how did you learn French?")

    async def test_explicit_tag_wins_over_reply_link_and_plain_name(self):
        text=f"<@{settings.APP_IDS[2]}> do you agree with Rika?"
        copies=[self.reply_message(i,text=text,ping=True) for i in range(6)]
        for m in copies: m.mentions.append(NS(id=settings.APP_IDS[2]))
        await self.deliver_replies(copies)
        self.check_one(copies,2)
        self.model.assert_awaited_once()

    async def test_human_forward_missing_or_cross_channel_parent_does_not_start_a_chat(self):
        for j,kind in enumerate(("person","webhook","unresolved","foreign","forward","otherchannel","mismatch","optout")):
            copies=[self.reply_message(i,mid=201+j) for i in range(6)]
            for m in copies:
                parent=m.reference.resolved
                if kind=="person": parent.author=NS(id=123,bot=False)
                if kind=="webhook": parent.webhook_id=50
                if kind=="unresolved": m.reference.resolved=None
                if kind=="foreign": m.reference.guild_id=1
                if kind=="forward": m.reference.type=discord.MessageReferenceType.forward
                if kind=="otherchannel": m.reference.channel_id=544
                if kind=="mismatch": m.reference.message_id=2020
                if kind=="optout": m.content="no reply, just a note"
            await self.deliver_replies(copies)
            self.assertFalse(any(m.reply.called for m in copies),kind)
            self.assertFalse(self.squad._auto._pending,kind)
        self.model.assert_not_awaited()

    async def test_name_and_reply_in_quick_succession_are_delivered_once(self):
        with patch.object(brain,"COOLDOWN",0.15):
            self.model.side_effect=[result("Rika"),"I see.","Of course."]
            self.check_one(await self.deliver(mid=101,uid=33,text="Okay Rika what's new?"),1)
            copies=[self.reply_message(i) for i in range(6)]
            await self.deliver_replies(copies)
            self.check_one(copies,1)
            self.assertEqual(self.model.await_count,3)

    async def test_app_uses_exactly_one_check_before_a_profile_or_buddy_call(self):
        store=self.squad._profiles
        store.manage(22,"on")
        store.manage(22,"set","I like mangoes")
        self.model.side_effect=[result("Rika"),"Sure. @Zeno, any ideas?","Here's one."]
        copies=await self.deliver(text="Hey, is this ready, Rika? Please ask Zeno for help.")
        self.assertEqual(self.model.await_count,3)
        self.assertNotIn("I like mangoes",str(self.model.await_args_list[0]))
        self.assertIn("I like mangoes",str(self.model.await_args_list[1]))
        copies[1].reply.assert_awaited_once()
        self.channels[3].send.assert_awaited_once()
        self.assertEqual(len(self.sent()),1)
        self.assertFalse(self.squad._auto._pending)


class EnglishSounds(unittest.IsolatedAsyncioTestCase):
    def test_all_six_english_prompts_are_free_of_chinese_tics(self):
        for i in range(6):
            en=short_chat.prompt(i,"Wow",{"user":"说中文"}, {})
            self.assertIsNone(re.search(r"[\u3400-\u9fff]",en))
            self.assertIn("write in English",en)
            self.assertIn("write in Mandarin Chinese",short_chat.prompt(i,"哇",{},{}))

    async def test_rika_mixed_interjection_and_chinese_control(self):
        sample="The telescope is pointed at the ceiling. 唔, maybe try the balcony. 🦦"
        model=AsyncMock(side_effect=[json.dumps({"mode":"line","text":sample}),
                                     json.dumps({"mode":"line","text":"唔，才不是呢。🦦"}),
                                     json.dumps({"mode":"line","text":"我真的会说中文哦！"})])
        voice=brain.Conversation(model,voice=1)
        self.assertEqual(await voice.chat((1,11),"Wow",reaction={}),sample.replace("唔","Hmph"))
        self.assertEqual(await voice.chat((1,12),"哇",reaction={}),"唔，才不是呢。🦦")
        self.assertIsNone(await voice.chat((1,13),"Wow",reaction={}))
        self.assertNotIn((1,13),voice.history)

    async def test_sounds_preserve_translations_code_and_chinese_chat(self):
        for i,(sound,expected) in enumerate((("哇！","Wow!"),("唔,","Hmph,"),("唔…","wu…"),
                                           ("嗯，","Mm,"),("哇!","Whoa!"),("嘻嘻","Hehe"))):
            text=sound+" interesting."
            self.assertEqual(acting.english_sounds(text,i),expected+" interesting.")
        self.assertEqual(acting.english_sounds("The word '唔' means ...",1),"The word '唔' means ...")
        voice=brain.Conversation(AsyncMock(return_value="唔…"),voice=1)
        self.assertEqual(await voice.chat((1,101),"Translate Hmph into Chinese"),"唔…")
        self.assertEqual(await voice.chat((1,102),"你在干嘛？"),"唔…")
        self.assertEqual(await voice.chat((1,103),"How was your day?"),"Hmph…")
