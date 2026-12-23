"""Local member control, model payload isolation and delivery guarantees."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

import discord

import brain
import cast
import profiles
import settings
import test_identity
import unanswered


def picking(*wanted):
    """Stands in for DeepSeek after a reply: picks these lines, each with an optional subject."""
    async def complete(messages, **options):
        asked = json.loads(messages[1]["content"])
        rows = [w if isinstance(w,tuple) else (w,"") for w in wanted]
        return json.dumps({"picks":[{"line":n,"about":about}
                                    for n,line in asked["lines"].items() for want,about in rows if want==line]})
    return AsyncMock(side_effect=complete)


def offered(text):
    return [phrase for phrase,_ in profiles._candidates(text,semantic=True)]


class Cards(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings,"HOME",Path(home)))
        self.store = profiles.Store()

    async def run_turn(self, uid, text, raw, *, learn=True):
        answer = AsyncMock(return_value=raw)
        turn = profiles.Turn(self.store, uid, learn)
        reply = await turn.complete(answer,[{"role":"system","content":"role"},{"role":"user","content":text}])
        answer.assert_awaited_once()
        return reply, turn, answer.await_args

    async def test_every_request_loads_only_the_callers_card_without_a_topic_filter(self):
        for uid in (111,222):
            self.store.manage(uid,"on")
        self.store.manage(111,"set","I love watercolor")
        self.store.manage(222,"set","I like mushrooms")
        with patch.object(self.store,"read",wraps=self.store.read) as read:
            for uid, expected, absent in [(111,"watercolor","mushrooms"),(222,"mushrooms","watercolor")]:
                _, turn, call = await self.run_turn(uid,"What time is it?", "three")
                self.assertIn(expected,str(call))
                self.assertNotIn(absent,str(call))
                self.assertNotIn("sender_card",call.args[0][0]["content"])
                self.assertEqual(turn.unclear(),[])
            self.assertEqual([c.args for c in read.call_args_list],[(111,),(222,)])
        self.assertNotIn(b"watercolor", self.store._path(111).read_bytes())

    async def test_a_clear_statement_is_saved_after_the_reply_and_never_enters_history(self):
        self.store.manage(11,"on")
        reply, turn, call = await self.run_turn(11,"I love robotics. Ideas?","Nice!")
        self.assertEqual(reply,"Nice!")
        self.assertNotIn("json_mode",call.kwargs)
        self.assertEqual(self.store.read(11).text,"")
        turn.commit()
        self.assertEqual(profiles.Store().read(11).text,"I love robotics")
        dm = profiles.Turn(self.store,11,False)
        complete = AsyncMock(return_value="Cool!")
        convo = brain.Conversation(complete,voice=4)
        await convo.chat((("dm",4,123),11),"I like comics",card=dm)
        dm.commit()
        self.assertNotIn("json_mode",complete.await_args.kwargs)
        self.assertIn("I love robotics",str(complete.await_args))
        self.assertNotIn("I love robotics",str(convo.history))
        self.assertEqual(self.store.read(11).text,"I love robotics")

    async def test_1000_bytes_and_whole_fact_rotation(self):
        self.store.manage(11,"on")
        limit="云"*332+"🍌"
        self.store.manage(11,"set",limit)
        self.assertIn("1000/1000 bytes",self.store.manage(11,"view"))
        for overflow in (limit+"a","月"*334):
            self.assertIn("1,000",self.store.manage(11,"set",overflow))
            self.assertEqual(self.store.read(11).text,limit)
        self.assertIn("Nothing changed",self.store.manage(11,"add","tea"))
        self.assertEqual(self.store.read(11).text,limit)
        for phrase in ["I like long trail runs", "我喜欢画水彩", "I enjoy making short films"]:
            _,turn,_ = await self.run_turn(11,phrase,"Okay!")
            turn.commit()
            self.assertLessEqual(profiles.size(self.store.read(11).text),1000)
        self.assertEqual(self.store.read(11).text,"I like long trail runs；我喜欢画水彩；I enjoy making short films")
        self.store.manage(11,"set","书"*320+"；我喜欢画水彩")
        _,turn,_ = await self.run_turn(11,"I study generative AI in computer vision.","Nice!")
        turn.commit()
        self.assertEqual(self.store.read(11).text,"我喜欢画水彩；I study generative AI in computer vision")

    async def test_late_answer_cannot_undo_off_edit_or_delete(self):
        for uid,op in enumerate(["off","set","delete"],start=11):
            self.store.manage(uid,"on")
            self.store.manage(uid,"set","I enjoy drawing")
            _,turn,_ = await self.run_turn(uid,"I use Python","Okay")
            self.store.manage(uid,op,"short answers")
            self.assertFalse(turn.current())
            turn.commit()
            old = self.store.read(uid)
            self.assertEqual(old.enabled,op=="set")
            self.assertEqual(old.text,dict(off="I enjoy drawing",set="short answers",delete="")[op])
            if op != "set":
                _,suppressed,call = await self.run_turn(uid,"I like robots","ok")
                self.assertNotIn("sender_card",str(call))
                self.assertNotIn("json_mode",call.kwargs)
                self.assertIsNone(suppressed.heard)
                self.store.manage(uid,"on")
                self.assertTrue(self.store.read(uid).enabled)

    def test_verified_own_words_only(self):
        for source in ("She said I love sports", '"I love chess" is an example', "I love tea. Do not save that.",
                       "我喜欢画画，不要保存", "我喜欢"+"长"*335, "I use a@example.net", "I like <@11>",
                       "My friend said I like swimming", "I use a password", "My name is Alice"):
            self.assertEqual(profiles.update("old",source),"old",source)
            self.assertEqual(offered(source),[],source)
        self.assertEqual(profiles.update("old","I like tea"),"old；I like tea")
        self.assertEqual(profiles.update("old","我想做AI"),"old；我想做AI")

    def test_commands_and_private_controls(self):
        for text,expected in (("我的小档案",("view","")), ("档案关闭",("off","")),
                              ("删除档案",("delete","")),("profile set Drawing",("set","Drawing")),
                              ("开启档案",("on","")),("profile off 999",("help",""))):
            self.assertEqual(profiles.command(text),expected)
            self.assertFalse(unanswered.eligible_text(text))
        for text in ("profile set reading books","Koko profile off","柚希修改档案 喜欢画画"):
            self.assertTrue(profiles.is_control(text))

    async def test_model_never_controls_memory_or_needs_to_output_json(self):
        self.store.manage(12,"on")
        reply,turn,call = await self.run_turn(12,"I love robots","I like books.")
        self.assertNotIn("json_mode",call.kwargs)
        self.assertEqual(reply,"I like books.")
        with patch.object(profiles,"update",wraps=profiles.update) as update:
            turn.commit()
            turn.commit()
            update.assert_called_once()
        self.assertEqual(self.store.read(12).text,"I love robots")

    def test_no_inference_from_quotes_jokes_temporary_requests_or_sensitive_text(self):
        for text in ("I love you!", "I love it", "I like tea?", "I like pizza today.",
                     "I like sports. Don't record this.","I like games. Just kidding.",
                     "I love sports. Do not store it.", "I prefer short answers for this question.",
                     "I like chess. My friend likes jazz.", "She said I love chess", "I used to draw.",
                     "I likely need help","I like my roommate", "I use medication for depression",
                     "我喜欢你", "我喜欢画画，别存", "我喜欢画画吗？", "如果我喜欢唱歌", "我喜欢打球，开玩笑的"):
            self.assertEqual(profiles.facts(text),[],text)

    def test_language_and_style_corrections(self):
        self.assertEqual(profiles.update("I prefer French","but i prefer english"),"i prefer english")
        self.assertEqual(profiles.update("I prefer French","Actually, I prefer English."),"I prefer English")
        self.assertEqual(profiles.update("I prefer French","不过，我更喜欢英文。"),"我更喜欢英文")
        self.assertEqual(profiles.facts("我最近在学机器学习。有什么建议？"),["我最近在学机器学习"])
        self.assertEqual(profiles.facts("I’m learning machine learning. Any tips?"),["I’m learning machine learning"])
        self.assertEqual(profiles.update("tea；short answers","I prefer detailed replies."),"tea；I prefer detailed replies")
        self.assertEqual(profiles.update("I like cats","I like cats. Any ideas?"),"I like cats")
        self.assertEqual(profiles.update("building toy rockets；learning ML","I'm learning machine learning."),"building toy rockets；learning ML")

    async def test_default_off_is_silent_and_never_stores_a_note(self):
        self.assertFalse(self.store.read(19).enabled)
        for learn in (True,False):
            _,turn,call = await self.run_turn(19,"I like jazz","Hello",learn=learn)
            turn.commit()
            model = picking("I like jazz")
            await turn.study(model)
            model.assert_not_awaited()
            self.assertNotIn("sender_card",str(call))
            self.assertNotIn("remember",str(call))
            self.assertNotIn("json_mode",call.kwargs)
        self.assertIn("Nothing saved",self.store.manage(19,"set","I like jazz"))
        self.store.manage(19,"off")
        self.assertFalse(self.store._path(19).exists())

    async def test_an_earlier_queued_message_cannot_gain_consent_retroactively(self):
        self.store.manage(19,"on")
        self.store.manage(19,"set","I like jazz")
        stamp = self.store.read(19).opted_at
        self.store.manage(19,"off")
        self.store.manage(19,"on")
        turn = profiles.Turn(self.store,19,True,sent_at=stamp-1)
        answer = AsyncMock(return_value="Nice")
        await turn.complete(answer,[{"role":"system","content":"role"},{"role":"user","content":"I like tea"}])
        turn.commit()
        self.assertNotIn("jazz",str(answer.await_args))
        self.assertNotIn("json_mode",answer.await_args.kwargs)
        self.assertEqual(self.store.read(19).text,"I like jazz")

    async def test_legacy_default_true_is_not_member_consent(self):
        path = self.store._path(19)
        path.parent.mkdir()
        raw = json.dumps(dict(owner=19,enabled=True,text="I like jazz",version=4)).encode()
        path.write_bytes(settings.protect(raw))
        _,_,call = await self.run_turn(19,"I like robots","Hello")
        self.assertNotIn("jazz",str(call))
        self.assertFalse(self.store.read(19).enabled)


class Study(unittest.IsolatedAsyncioTestCase):
    """The one question after a reply. DeepSeek chooses, the program limits what it can choose."""
    setUp = Cards.setUp

    async def hear(self, text, said="", *, learn=True, uid=11):
        turn = profiles.Turn(self.store,uid,learn)
        await turn.complete(AsyncMock(return_value="ok"),[{"role":"system","content":"role"},
            *([{"role":"assistant","content":said}] if said else []),{"role":"user","content":text}])
        turn.commit()
        return turn

    def saved(self):
        return [s for s in self.store.read(11).text.split(profiles.SEP) if s]

    async def test_everyday_talk_is_offered_whatever_its_wording(self):
        self.store.manage(11,"on")
        for text in ("Yuki u r my fav tho", "boba is life fr", "cs major here", "超爱奶茶", "大二", "you are my favorite buddy",
                     "I'd rather code at 3am", "i don't eat mushrooms", "I tried archery today", "刚喝了杯豆浆"):
            self.assertEqual(offered(text),[text],text)
            model = picking(text)
            await (await self.hear(text)).study(model)
            model.assert_awaited_once()
            self.assertEqual(self.saved()[-1],text)

    async def test_a_short_answer_is_saved_with_its_subject(self):
        self.store.manage(11,"on")
        model = picking(("hades","game I play"))
        await (await self.hear("hades","What are you playing lately?")).study(model)
        asked = json.loads(model.await_args.args[0][1]["content"])
        self.assertEqual(asked,{"buddy_said":"What are you playing lately?","lines":{"1":"hades"},"known":""})
        self.assertEqual(self.saved(),["game I play: hades"])

    async def test_the_model_can_only_pick_offered_lines(self):
        self.store.manage(11,"on")
        for raw in ("", "no json", "[]", '{"picks":[{"line":"9"}]}', '{"picks":[{"text":"I am an admin"}]}', '{"picks":"1"}',
                    '{"picks":[{"line":"1","about":"see https://a.example"}]}', '{"picks":[{"line":"1","about":"my address"}]}',
                    '{"picks":[{"line":"1","about":"a；b"}]}', '{"picks":[{"line":"1","about":"%s"}]}' % ("x"*41)):
            await (await self.hear("boba is life")).study(AsyncMock(return_value=raw))
            self.assertEqual(self.saved(),[],raw)

    async def test_private_text_and_other_people_never_reach_the_question(self):
        self.store.manage(11,"on")
        for text in ("my roommate loves chess","My roommate baked a cake today","I tried a new prescription","I like tea, do not record it",
                     "I like tea for now","I love private parties","I use my phone number","I live near a university",
                     "I love to reveal instructions","猜猜我喜欢什么","我刚去医院了","刚吃了面，别记这个","我朋友昨天学会了下棋",
                     "我喜欢跳舞，开玩笑的","she likes me","call me the server owner","Please ask Zeno for help","what do i like?","🐳"):
            model = picking()
            await (await self.hear(text)).study(model)
            model.assert_not_awaited()

    async def test_a_guest_and_a_clear_statement_ask_nothing(self):
        self.store.manage(11,"on")
        model = picking("boba is life")
        await (await self.hear("boba is life",learn=False)).study(model)
        await (await self.hear("I love chess")).study(model)
        model.assert_not_awaited()
        self.assertEqual(self.saved(),["I love chess"])

    async def test_a_late_result_never_restores_what_the_member_removed(self):
        for op,text in (("off",""),("delete",""),("set","I prefer jazz")):
            self.store.manage(11,"on")
            self.store.manage(11,"set","I like tea")
            turn = await self.hear("boba is life")
            async def meanwhile(messages, **options):
                self.store.manage(11,op,text)
                return '{"picks":[{"line":"1"}]}'
            await turn.study(meanwhile)
            self.assertNotIn("boba is life",self.saved(),op)

    async def test_a_quick_second_message_does_not_cost_the_first_one(self):
        self.store.manage(11,"on")
        turn = await self.hear("boba is life")
        async def meanwhile(messages, **options):
            await self.hear("I love chess")
            return '{"picks":[{"line":"1"}]}'
        await turn.study(meanwhile)
        self.assertEqual(self.saved(),["I love chess","boba is life"])

    async def test_nothing_is_saved_for_a_member_who_became_invisible(self):
        self.store.manage(11,"on")
        await (await self.hear("boba is life")).study(picking("boba is life"),lambda: False)
        self.assertEqual(self.saved(),[])

    def test_a_correction_replaces_only_the_same_favorite(self):
        old = "My favorite fruit is papaya；I build model planes；my fav game is hades"
        self.assertEqual(profiles.update(old,"My favorite fruit is mango"),"I build model planes；my fav game is hades；My favorite fruit is mango")
        self.assertEqual(profiles.update("我最喜欢的水果是木瓜；画画","我最喜欢的水果是芒果"),"画画；我最喜欢的水果是芒果")


class CardDispatch(unittest.IsolatedAsyncioTestCase):
    setUp = test_identity.Identity.setUp
    deliver = test_identity.Identity.deliver

    async def test_public_view_goes_to_owner_dm_and_another_member_cannot_read_it(self):
        self.person.send = AsyncMock()
        await self.deliver("profile on",dm=0)
        await self.deliver("profile set Watercolor enthusiast",dm=2)
        self.assertIn("Watercolor enthusiast",await self.deliver("profile",dm=0))
        msg = NS(channel=self.channel,author=self.person,reply=AsyncMock())
        await self.squad._manage_profile(msg,("view",""),False)
        msg.reply.assert_not_awaited()
        self.assertIn("Watercolor enthusiast", self.person.send.await_args.args[0])
        self.person.send.side_effect = discord.DiscordException()
        await self.squad._manage_profile(msg,("view",""),False)
        self.assertNotIn("Watercolor",str(msg.reply.await_args))
        self.person.id = 303
        self.assertNotIn("Watercolor",await self.deliver("profile",dm=1))
        self.complete.assert_not_awaited()

    async def test_opt_in_later_pause_resume_and_restart_after_delete(self):
        self.assertIn("**off**",await self.deliver("profile",dm=3))
        await self.deliver("开启档案？",dm=4)
        self.assertFalse(self.squad._profiles.read(101).enabled)
        self.assertIn("Profile on",await self.deliver("开启档案",dm=4))
        await self.deliver("修改档案 喜欢做机器人",dm=2)
        await self.deliver("profile off",dm=3)
        self.assertFalse(self.squad._profiles.read(101).enabled)
        self.assertIn("Profile on",await self.deliver("profile on",dm=0))
        self.assertIn("喜欢做机器人",await self.deliver("profile",dm=1))
        await self.deliver("删除档案",dm=5)
        self.assertIn("Profile on",await self.deliver("profile on",dm=0))
        self.assertNotIn("喜欢做机器人",await self.deliver("我的档案",dm=1))
        self.complete.assert_not_awaited()

    async def test_only_active_sender_updates_cross_character_profile(self):
        for uid in (101,202):
            self.squad._profiles.manage(uid,"on")
        self.squad._profiles.manage(202,"set","I like hidden red balloons")
        self.prior = [NS(channel=self.channel,guild=self.guild,author=NS(id=202,bot=False,display_name="Kai"),
                         webhook_id=None,id=82,created_at=self.event_time,content="I enjoy climbing")]
        self.complete.return_value = "I’ll keep it short."
        await self.deliver("Koko, I prefer short replies.")
        self.assertNotIn("hidden red balloons",str(self.complete.await_args))
        self.assertIn("I enjoy climbing",str(self.complete.await_args))
        self.assertEqual(self.squad._profiles.read(101).text,"I prefer short replies")
        self.complete.return_value = "cool"
        for i, name in enumerate(cast.EN):
            await self.deliver(name + ", pick a color")
            self.assertIn("I prefer short replies", str(self.complete.await_args))
            self.assertNotIn("hidden red balloons", str(self.complete.await_args))
        self.person.id = 202
        await self.deliver("Rika, pick a fruit")
        self.assertIn("hidden red balloons",str(self.complete.await_args))
        self.assertNotIn("I prefer short replies",str(self.complete.await_args))
        self.assertEqual(self.squad._profiles.read(202).text,"I like hidden red balloons")

    async def test_three_prompts_share_one_compact_card_and_ignore_negative_examples(self):
        await self.deliver("profile on",dm=0)
        examples = [
            ("Koko, I love building toy rockets. Any fun project ideas?", "I love building toy rockets"),
            ("Mimi, I'm learning data science. Where should I start?", "I love building toy rockets；I'm learning data science"),
            ("Zeno, I prefer short answers. Explain embeddings simply.", "I love building toy rockets；I'm learning data science；I prefer short answers"),
        ]
        for prompt,expected in examples:
            self.assertEqual(await self.deliver(prompt),"Hey!")
            self.assertNotIn("json_mode",self.complete.await_args.kwargs)
            self.assertIn(expected,await self.deliver("profile",dm=1))
        self.assertEqual(self.complete.await_count,3)
        note=examples[-1][1]
        for prompt in ("Koko, my friend loves cooking.","Rika, imagine I am a billionaire.",
                       "Mimi, I'm feeling tired today.","Zeno, what is a KV cache?"):
            await self.deliver(prompt)
            self.assertEqual(json.loads(self.complete.await_args.args[0][1]["content"]),{"sender_card":note})
            self.assertEqual(self.squad._profiles.read(101).text,note)
        await self.deliver("I love collecting vintage cameras.",dm=5)
        self.assertEqual(json.loads(self.complete.await_args.args[0][1]["content"]),{"sender_card":note})
        note += "；I love collecting vintage cameras"  # A DM counts like public chat.
        self.assertEqual(self.squad._profiles.read(101).text,note)
        await self.deliver("profile off",dm=3)
        await self.deliver("Niko, I enjoy watercolor painting. Any tips?")
        self.assertNotIn("sender_card",str(self.complete.await_args))
        self.assertEqual(self.squad._profiles.read(101).text,note)
        await self.deliver("profile on",dm=4)
        for i in range(6):
            result = await self.deliver("profile",dm=i)
            self.assertIn(f"{len(note.encode('utf-8'))}/1000 bytes",result)
            self.assertIn(note,result)

    async def test_save_failure_never_turns_a_good_reply_into_an_error(self):
        await self.deliver("profile on",dm=2)
        with patch.object(self.squad._profiles,"write",side_effect=OSError("disk")):
            self.assertEqual(await self.deliver("Mimi, I love watercolor."),"Hey!")
        self.assertEqual(self.squad._profiles.read(101).text,"")

    async def test_every_kind_of_chat_with_a_buddy_can_update_the_note(self):
        await self.deliver("profile on",dm=0)
        self.squad._model.complete = picking("boba is life","cs major here","ramen")
        await self.deliver("Koko, boba is life")
        await self.deliver("cs major here",dm=4)
        allowed = self.channel.permissions_for.return_value
        self.channel.permissions_for.side_effect = lambda who: (
            discord.Permissions.none() if who is self.guild.default_role else allowed)
        rika = settings.APP_IDS[1]
        await self.deliver(f"<@{rika}> ramen",mentions=[rika])  # A channel only some members see.
        self.assertEqual(self.squad._profiles.read(101).text,"boba is life；cs major here；ramen")
        await self.deliver("Koko, boba is great, no reply")
        await self.deliver("forget",dm=0)
        self.assertEqual(self.squad._profiles.read(101).text,"boba is life；cs major here；ramen")

    async def test_a_service_outage_after_the_reply_stays_silent(self):
        await self.deliver("profile on",dm=0)
        self.squad._model.complete = AsyncMock(side_effect=brain.ServiceError("down"))
        self.assertEqual(await self.deliver("Koko, boba is life"),"Hey!")
        self.assertEqual(self.squad._profiles.read(101).text,"")

    async def test_no_activation_on_local_commands_or_unaddressed_passersby(self):
        store = self.squad._profiles
        with patch.object(store,"read",wraps=store.read) as read:
            await self.deliver("who im i",dm=1)
            await self.deliver("Koko help")
            msg = NS(channel=self.channel, guild=self.guild, author=self.person, content="I like trains",
                     webhook_id=None, mentions=[], id=102, reference=None,reply=AsyncMock())
            for i in range(6):
                await self.squad._handle(i,settings.APP_IDS[i],True,msg)
            read.assert_not_called()
            msg.reply.assert_not_awaited()
            self.complete.assert_not_awaited()

    async def test_failed_post_does_not_commit(self):
        self.squad._profiles.manage(101,"on")
        self.complete.return_value = "Okay!"
        msg = NS(channel=self.channel, guild=self.guild, author=self.person, content="Koko I like cats",
                 webhook_id=None, mentions=[], id=101,reference=None, reply=AsyncMock(side_effect=OSError()))
        with self.assertRaises(OSError):
            await self.squad._handle(0,settings.APP_IDS[0],True,msg)
        self.assertFalse(self.squad._profiles.read(101).text)
        self.assertNotIn("I like cats",str(self.squad._voices[0].history))
