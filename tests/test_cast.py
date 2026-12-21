import asyncio
import re
import unittest
from unittest.mock import AsyncMock
import cast
import brain
import settings

class Voices(unittest.IsolatedAsyncioTestCase):
    def test_address_at_the_end_without_a_comma(self):
        for i,name in enumerate(cast.EN):
            for question,suffix in (("which ai tool would you try first",""),("what does a kv cache do"," ❄️"),
                                    ("how are you","?"),("u agree","??"),("你觉得呢",""),
                                    ("Tell me a joke","!!"),("Give me your signature tease"," 😼")):
                text=f"{question} {name.lower()}{suffix}"
                self.assertEqual(cast.called(text),(i,question),text)
                hits = [cast.addressed(text,uid,set(),j,set(range(6)))
                        for j,uid in enumerate(settings.APP_IDS)]
                self.assertEqual([t for t in hits if t is not None],[(i,question)])
        self.assertEqual(cast.called("Rika, what do you think of Koko?"),(1,"what do you think of Koko?"))
        self.assertEqual(cast.called("this is amazing, Yuki!"),(5,"this is amazing"))

    def test_third_person_or_quoted_names_do_not_wake_a_bot(self):
        for q in ("I agree with Yuki", "u agree with Mimi?", "What about Yuki?",
                  "who is Zeno?", "who’s Koko?", "Have you met Rika?", "Can you ask Niko?",
                  "what do you think of Yuki?", "what did you tell Yuki", "I love Mimi",
                  "is this better than Koko?", "I'm talking about Rika", "what is a Yukiko",
                  "> what is the kv cache for zeno", "你同意 Yuki", "有人喜欢 Koko", "here comes Yuki"):
            self.assertIsNone(cast.called(q),q)

    def test_distinct_emoji_styles_in_both_languages(self):
        markers = {"Koko":"🐳", "Rika":"🦦", "Mimi":"🦉", "Zeno":"❄️", "Niko":"🐶", "Yuki":"😼"}
        self.assertEqual(len(cast.EMOJI_STYLES), len(markers))
        for i, name in enumerate(cast.EN):
            with self.subTest(voice=name):
                zh = cast.persona(i, "我做出来啦！")
                en = cast.persona(i, "I got it working! 🎉")
                for prompt in (zh, en):
                    self.assertNotIn("No more than one emoji", prompt)
                    self.assertIn(cast.EMOJI_STYLES[i][0], prompt)
                    self.assertEqual([n for n, icon in markers.items() if icon in prompt], [name])
                self.assertIn("大多数回复自然用 1 到 3 个 emoji", zh)
                self.assertIn("少用或不用", zh)
                self.assertIn("代码和命令", zh)
                self.assertIn("most casual replies", en)
                self.assertIn("1 to 3 emoji", en)
                self.assertIn("few or none", en)
                self.assertIn("code and commands", en)
                self.assertNotRegex(en, r"[\u3400-\u9fff]")

    async def test_english_prompt_after_chinese(self):
        for i,name in enumerate(cast.EN):
            t = [0.]
            complete = AsyncMock(return_value="Sure! 🎉")
            voice = brain.Conversation(complete, clock=lambda:t[0], voice=i)
            await voice.chat((1,1),"你好")
            self.assertIn(cast.NAMES[i], complete.await_args.args[0][0]["content"])
            t[0] += 2.
            response = await voice.chat((1,1),"How many people should we invite? 🎉")
            self.assertEqual(response, "Sure! 🎉")
            prompt = complete.await_args.args[0][0]["content"]
            self.assertIn(name, prompt)
            self.assertIn("entirely in English", prompt)
            self.assertNotRegex(prompt, r"[\u3400-\u9fff]")

    def test_names(self):
        self.assertEqual(len(cast.EN),6)
        for i,(en,cn,img) in enumerate(zip(cast.EN,cast.NAMES,cast.AVATARS,strict=True)):
            self.assertTrue(re.fullmatch(r'(?i)(?:[b-df-hj-np-tv-z][aeiou]){2}',en))
            self.assertTrue((settings.ASSETS/img).is_file())
            self.assertIn(en,cast.persona(i))
            self.assertEqual(cast.called(f"hey {en.upper()}, hi"),(i,"hi"))
            self.assertEqual(cast.called(f"{cn}在吗"),(i,"在吗"))
            self.assertEqual(cast.addressed(f"{en}，早报",123,set(),0,{0}), (i,"早报"))
            self.assertEqual(cast.addressed(f"<@!123> hi",123,{123},i,set()),(i,"hi"))
        for text in ("I met Koko yesterday","Nikola","今天吃大肥鱼怎么样","这是关于阿拓的报告","Yukiko","<@11> Koko"):
            self.assertIsNone(cast.addressed(text,123,set(),0,{0}))
    async def test_context_and_eviction(self):
        clock=[0]
        ai=AsyncMock(return_value="hello")
        v=brain.Conversation(ai,clock=lambda:clock[0])
        for i in range(7):
            clock[0]+=6
            await v.chat((11,2),f"test {i}")
        self.assertEqual(len(v.history[11,2][1]),8)
        clock[0]+=6
        await v.chat((12,2),"other")
        self.assertEqual(len(ai.call_args.args[0]),2)
        v.forget(2)
        self.assertFalse(v.history)
        await v.chat((10,1),"one")
        clock[0]+=1801
        v.purge()
        self.assertFalse(v.history)
    async def test_redact(self):
        ai=AsyncMock()
        await brain.Conversation(ai).chat((1,1),"sk-"+"x"*30)
        ai.assert_not_awaited()
    async def test_forget_inflight(self):
        ready,finish=asyncio.Event(),asyncio.Event()
        async def model(*args):
            ready.set()
            await finish.wait()
            return "already gone"
        v=brain.Conversation(model)
        t=asyncio.create_task(v.chat((1,1),"test"))
        await ready.wait()
        v.forget(1)
        finish.set()
        self.assertNotIn("already gone",await t)
        self.assertFalse(v.history)
