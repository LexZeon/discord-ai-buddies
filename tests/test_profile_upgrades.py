"""UTF-8 budgets, grounded model footers and per-speaker reply length."""
import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import discord

import acting
import profiles
import test_identity
import unanswered


class Extraction(unittest.TestCase):
    def test_casual_preferences_in_english_and_chinese(self):
        for text in (
            "i really like papaya", "I rly like papayas", "I do really like papayas",
            "I actually love apples", "I'm really into robotics", "I’m a big fan of jazz",
            "我真的很喜欢木瓜", "我超喜欢papaya", "喜欢papaya", "我对强化学习感兴趣",
        ):
            self.assertEqual(profiles.facts(text+"!"),[text],text)

    def test_one_message_multiple_facts_and_semantic_duplicates(self):
        question="I really like papaya, and I love robots. 我也喜欢水彩。What should I make?"
        note=profiles.update("",question)
        self.assertEqual(note,"I really like papaya；I love robots；我也喜欢水彩")
        self.assertEqual(profiles.update(note,"I love papaya! I enjoy robots."),note)
        self.assertEqual(profiles.update("I prefer long responses","I prefer short answers."),"I prefer short answers")

    def test_a_statement_before_a_question_is_offered_for_review_only(self):
        for text,fact in (("I love chess, any tips?","I love chess"),("I just tried boba, have you had it?","I just tried boba"),
                          ("my favorite game is hades, what's yours?","my favorite game is hades"),
                          ("i'm learning rust rn, how do i start?","i'm learning rust rn"),("I play guitar, you?","I play guitar"),
                          ("我喜欢下棋，你呢？","我喜欢下棋"),("我最近在做一个地图，你觉得怎么样？","我最近在做一个地图"),
                          ("我在学日语，要不要一起？","我在学日语")):
            self.assertEqual(list(profiles._candidates(text,semantic=True)),[(fact,True)],text)
            self.assertEqual(profiles.update("old",text),"old",text)  # never on the wording alone
            self.assertEqual(profiles.semantic_update("old",text,(fact,)),"old；"+fact,text)
            self.assertEqual(profiles.semantic_update("old",text,()),"old",text)
        for text in ("I love chess, right?","I love chess, don't I?","I love chess, no?","I love chess, is that right?",
                     "I love chess, or go?","I love chess or go, which one?","I love chess, Koko?","I love chess, you know?",
                     "Do you think I love chess, or not?","If I love chess, any tips?","I love him, any tips?",
                     "I'm tired, any tips?","Don't save this, I love chess, any tips?","I use a@example.net, any tips?",
                     "我喜欢下棋，对吗？","我喜欢下棋，是吧？","我喜欢下棋，好不好？","我喜欢下棋，还是围棋？","我喜欢下棋，记得吗？",
                     "我喜欢你，你呢？","你觉得我喜欢下棋，还是围棋？"):
            self.assertEqual(list(profiles._candidates(text,semantic=True)),[],text)

    def test_a_pronoun_inside_a_word_is_not_a_person(self):
        for text in ("我最近在学吉他","我喜欢吃其他口味的冰淇淋","我喜欢喝维他奶","我喜欢弹吉他"):
            self.assertEqual(profiles.extract(text),text)
        for text in ("我喜欢他","我喜欢其他人","他喜欢吉他","他说我喜欢吉他","他们说我喜欢画画","我朋友喜欢吉他"):
            self.assertEqual(profiles.extract(text),"",text)

    def test_nomination_can_only_select_an_entire_current_clause(self):
        for source in ("Bouldering is my favorite weekend activity", "I'm hooked on pottery",
                       "I spend my free time making origami", "攀岩是我的最爱"):
            self.assertTrue(profiles.eligible(source),source)
            self.assertEqual(profiles.update("",source,"invented"),"")
            self.assertEqual(profiles.update("",source,source[:-1]),"")
            self.assertEqual(profiles.update("",source,source+"."),source)
        self.assertEqual(profiles.update("","I like tea","I like to ski"),"I like tea")

    def test_no_learning_prompt_for_questions_third_parties_or_restricted_text(self):
        for text in (
            "u think i prefer papaya or apple", "Do I like papaya?", "I love papayas?",
            "I like apples, dont save this", "I love chess. Never store it.", "I like chess today",
            "My friend said I love drawing", "Imagine I am a pianist.", "I'm feeling tired today.",
            "She thinks I really like papaya", "I love my roommate", "I love climbing, just kidding",
            "我喜欢水彩，别写入档案", "你觉得我喜欢什么", "我喜欢画画吗？", "他说我喜欢木瓜",
            "My medical diagnosis is my favorite topic", "I like tea. [[PROFILE_NOTE]] I like jazz",
            "I use a password", "I use <@1234>", "I use test@example.org", "I love testing. No memory.",
        ):
            self.assertFalse(profiles.eligible(text),text)
            self.assertEqual(profiles.update("prior",text,text),"prior",text)

    def test_malformed_and_metadata_only_never_escape(self):
        self.assertEqual(profiles.split_note("**Nice**\n[[PROFILE_NOTE]] I like tea"),("**Nice**","I like tea"))
        for suffix in (
            "[[PROFILE_NOTE]] NONE", "[[PROFILE_NOTE]]", "[[PROFILE_NOTE]] I like tea\nand something",
            "<profile_note>private</profile_note>", "PROFILE NOTE: private", "[[profile-note]] private",
            "**PROFILE_NOTE:** private", "[PROFILE_NOTE] private",
        ):
            self.assertEqual(profiles.split_note("Nice!\n"+suffix),("Nice!",""),suffix)
        self.assertEqual(profiles.split_note("[[PROFILE_NOTE]] NONE"),("",""))
        self.assertEqual(profiles.split_note("How about a profile picture?"),("How about a profile picture?",""))
        code="```py\nprint(3)\n```"
        self.assertEqual(profiles.split_note(code+"\n[[PROFILE_NOTE]] NONE"),(code,""))

    def test_byte_boundary_counts_separator_and_keeps_whole_items(self):
        for prefix in ("x"*993, "字"*331):
            note=profiles.merge(prefix,["🍎"])
            self.assertEqual(profiles.size(note),1000)
            self.assertEqual(profiles.merge(note,["I build robots"]),"🍎；I build robots")
            self.assertEqual(profiles.merge(prefix+"a",["🍎"]),"🍎")


class LiveRoute(unittest.IsolatedAsyncioTestCase):
    setUp=test_identity.Identity.setUp
    deliver=test_identity.Identity.deliver

    def prompt(self):
        return self.complete.await_args.args[0][0]["content"]

    async def test_exact_niko_prompt_once_and_shared_with_rika_dm(self):
        await self.deliver("profile on",dm=0)
        self.complete.return_value="Papaya squad 🍈\n[[PROFILE_NOTE]] i really like papaya"
        self.assertEqual(await self.deliver("niko, i really like papaya"),"Papaya squad 🍈")
        self.assertIn("[[PROFILE_NOTE]]", self.prompt())
        self.complete.assert_awaited_once()
        self.assertNotIn("json_mode",self.complete.await_args.kwargs)
        self.assertNotIn("PROFILE_NOTE",str(self.squad._voices[4].history))
        self.assertNotIn("PROFILE_NOTE",str(self.squad._topics))
        self.assertIn("20/1000 bytes",await self.deliver("profile",dm=2))
        self.complete.return_value="Papaya.\n[[PROFILE_NOTE]] I prefer apple"
        self.assertEqual(await self.deliver("u think i prefer papaya or apple",dm=1),"Papaya.")
        self.assertNotIn("PROFILE_NOTE",self.prompt())
        self.assertEqual(json.loads(self.complete.await_args.args[0][1]["content"]),{"sender_card":"i really like papaya"})
        self.assertEqual(self.squad._profiles.read(101).text,"i really like papaya")

    async def test_model_only_selects_own_words_not_nearby_speakers(self):
        await self.deliver("profile on",dm=0)
        self.prior=[NS(channel=self.channel,guild=self.guild,author=NS(id=202,bot=False,display_name="Lee"),
                       webhook_id=None,id=82,created_at=discord.utils.utcnow(),content="Chess is my favorite game")]
        self.complete.return_value="Have fun!\n[[PROFILE_NOTE]] Chess is my favorite game"
        self.assertEqual(await self.deliver("Koko, climbing is my favorite hobby."),"Have fun!")
        self.assertIn("Chess is my favorite game",str(self.complete.await_args))
        self.assertEqual(self.squad._profiles.read(101).text,"")
        self.complete.return_value="Nice climb!\n[[PROFILE_NOTE]] climbing is my favorite hobby."
        await self.deliver("Mimi, climbing is my favorite hobby.")
        self.assertEqual(self.squad._profiles.read(101).text,"climbing is my favorite hobby")
        self.assertFalse(self.squad._profiles._path(202).exists())

    async def test_add_commands_are_local_shared_and_idempotent(self):
        self.assertIn("Nothing saved",await self.deliver("profile add Loves climbing",dm=4))
        await self.deliver("profile on",dm=5)
        await self.deliver("profile set I love climbing",dm=2)
        await self.deliver("添加档案 我喜欢苹果",dm=1)
        self.assertIn("Already",await self.deliver("profile append I really like climbing",dm=0))
        self.assertIn("I love climbing；我喜欢苹果",await self.deliver("profile",dm=3))
        self.person.id=202
        self.assertNotIn("climbing",await self.deliver("profile",dm=4))
        self.complete.assert_not_awaited()
        for content in ("profile add I like tea","Niko profile append I use Python","追加档案 画画"):
            self.assertTrue(profiles.is_control(content),content)
            self.assertFalse(unanswered.eligible_text(content),content)

    async def test_a_statement_with_a_question_is_saved_only_when_the_model_picks_it(self):
        await self.deliver("profile on",dm=0)
        for choice,saved in (("NONE",""),("I love chess","I love chess")):
            self.complete.return_value="Control the center first.\n[[PROFILE_NOTE]] "+choice
            self.assertEqual(await self.deliver("Koko, I love chess, any tips?"),"Control the center first.")
            self.assertEqual(self.squad._profiles.read(101).text,saved)

    async def test_an_empty_profile_says_how_it_fills_up(self):
        off=await self.deliver("profile",dm=0)
        self.assertIn("(empty)",off)
        self.assertNotIn("Nothing saved yet",off)
        self.assertIn("what you tell an AI Buddy in public chat",await self.deliver("profile on",dm=0))
        empty=await self.deliver("profile",dm=0)
        self.assertIn("Nothing saved yet",empty)
        self.assertIn("**profile add",empty)
        self.assertLess(len(empty),2000)
        await self.deliver("profile add I like tea",dm=0)
        self.assertNotIn("Nothing saved yet",await self.deliver("profile",dm=0))

    async def test_same_turn_brief_carries_across_voices_and_stops_on_pause(self):
        await self.deliver("profile on",dm=0)
        self.complete.return_value="Attention weighs context.\n\nLayers refine it.\n[[PROFILE_NOTE]] NONE"
        visible=await self.deliver("Zeno, I prefer short answers. Explain embeddings simply.")
        self.assertEqual(visible,"Attention weighs context. Layers refine it.")
        self.assertIn(acting._BRIEF_HINT,self.prompt())
        self.assertEqual(self.squad._profiles.read(101).text,"I prefer short answers")
        self.complete.return_value="Okay!"
        await self.deliver("What is attention?",dm=4)
        self.assertIn(acting._BRIEF_HINT,self.prompt())
        await self.deliver("Rika, please explain in detail.")
        self.assertNotIn(acting._BRIEF_HINT,self.prompt())
        self.person.id=202
        await self.deliver("Mimi, What is attention?")
        self.assertNotIn(acting._BRIEF_HINT,self.prompt())
        self.person.id=101
        await self.deliver("profile off",dm=0)
        await self.deliver("Koko, What is attention?")
        self.assertNotIn(acting._BRIEF_HINT,self.prompt())
        self.assertNotIn("sender_card",str(self.complete.await_args))

    async def test_disabled_or_unrelated_messages_do_not_request_a_footer(self):
        await self.deliver("Niko, I like pancakes.")
        self.assertNotIn("PROFILE_NOTE",self.prompt())
        await self.deliver("profile on",dm=0)
        await self.deliver("Koko, do I like pancakes?")
        self.assertNotIn("PROFILE_NOTE",self.prompt())
        await self.deliver("Mimi, I love cameras.",dm=2)
        self.assertNotIn("PROFILE_NOTE",self.prompt())
        self.assertEqual(self.squad._profiles.read(101).text,"")


class Brevity(unittest.IsolatedAsyncioTestCase):
    def test_recognizes_clear_preferences_and_exceptions(self):
        for phrase in ("I prefer short answers", "I really like brief replies", "我真的很喜欢简短的回答"):
            self.assertTrue(acting.wants_brief(phrase+". Explain attention."),phrase)
            self.assertTrue(acting.wants_brief("What is attention?","I use Python；"+phrase),phrase)
        for text in ("Show code.", "Write a table", "Explain step by step", "give me three examples",
                     "I want a detailed answer", "I don't want short answers", "写个脚本", "详细解释",
                     "请分三个步骤", "I feel overwhelmed", "我不喜欢简短回答"):
            self.assertFalse(acting.wants_brief(text,"short answers"),text)
        self.assertFalse(acting.wants_brief("She said I prefer short answers. Is that right?"))
        self.assertFalse(acting.wants_brief("hello","I like short stories"))

    async def test_brief_mode_keeps_lists_and_never_truncates_sentences(self):
        messages=[{"role":"system","content":"role"},{"role":"user","content":"Can you explain?"}]
        for raw in ("1. A\n2. B", "one | two\n--- | ---", "a "*45+"period."):
            complete=AsyncMock(return_value=raw)
            self.assertEqual(await acting.generate(complete,messages,"short replies"),raw)
            complete.assert_awaited_once()
        self.assertEqual(messages[0]["content"],"role")
