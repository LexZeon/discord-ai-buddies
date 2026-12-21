"""Offline checks of bilingual character direction and its conversation boundaries."""

import re
import unittest
from unittest.mock import AsyncMock

import acting
import brain
import cast


MIMI = cast.EN.index("Mimi")
HAN = re.compile(r"[\u3400-\u9fff]")
TICS = re.compile(r"唔|噗咕|嘁|叮咚|嘻嘻|别急，听我说|"
                  r"\b(?:wu+|e{4,}|en{3,}|bloop|tch|mm|ding|hehe)\b", re.I)


def exchange(question, answer):
    return [{"role": "user", "content": question},
            {"role": "assistant", "content": answer}]


class ActingTests(unittest.TestCase):
    def test_tiny_social_replies_keep_each_voice_and_language(self):
        for text in ("Hey!", "hi there 👋", "*poke*", "hahaha!", "You're so cute!", "😂"):
            with self.subTest(message=text):
                prompts = [acting.cue(i, text, []) for i in range(6)]
                self.assertEqual(len(set(prompts)), 6)
                for prompt in prompts:
                    self.assertNotRegex(prompt, HAN)
                    self.assertIn("one tiny phrase", prompt)
                    self.assertIn("single emoji", prompt)
                    self.assertIn("follow-up questions", prompt)
                self.assertIn("wu…? 🦉", prompts[MIMI])
        for text in ("你好呀！", "在吗？", "戳一下", "哈哈哈😂", "你也太可爱了！"):
            with self.subTest(message=text):
                prompts = [acting.cue(i, text, []) for i in range(6)]
                self.assertEqual(len(set(prompts)), 6)
                for prompt in prompts:
                    self.assertIn("只回一个", prompt)
                    self.assertIn("不加说明", prompt)
                    self.assertIn("例行反问", prompt)
                self.assertIn("唔……？🦉", prompts[MIMI])

    def test_short_answer_hints_yield_to_context_or_real_questions(self):
        for text in ("Hey! How does it work?", "Why?", "Nice, but what comes next?",
                     "你好呀！我想找队友", "那怎么做？", "戳一下屏幕会发生什么？",
                     "哈哈，我今天其实很难过", "I feel upset", "We won!", "项目跑通了！"):
            with self.subTest(message=text):
                cue = acting.cue(MIMI, text, [])
                self.assertNotIn("one tiny phrase", cue)
                self.assertNotIn("只回一个", cue)
        self.assertIn("delighted", acting.cue(MIMI, "We won!", []))
        self.assertIn("很开心", acting.cue(MIMI, "项目跑通了！", []))
        self.assertIn("useful detail", acting.cue(MIMI, "What comes next?", []))
        self.assertIn("有用的细节", acting.cue(MIMI, "那怎么做？", []))
        self.assertNotIn("wu…? 🦉", acting.cue(MIMI, "Hey!", exchange("Hey", "wu…? 🦉")))
        self.assertNotIn("只回一个", acting.cue(MIMI, "你好呀！", exchange("我好难过", "我在。")))

    def test_distinct_characters_in_both_languages(self):
        self.assertEqual(len(cast.EN), 6)
        zh = [acting.cue(i, "你在干嘛呀？", []) for i in range(6)]
        en = [acting.cue(i, "What are you doing? 🎉", []) for i in range(6)]
        self.assertEqual(len(set(zh)), 6)
        self.assertEqual(len(set(en)), 6)
        for i, (animal_zh, animal_en) in enumerate([
            ("鲸鱼", "whale"), ("海獭", "otter"), ("猫头鹰", "owl"),
            ("猞猁", "lynx"), ("金毛", "retriever"), ("猫", "cat"),
        ]):
            with self.subTest(name=cast.EN[i]):
                self.assertIn(animal_zh, zh[i])
                self.assertIn(animal_en, en[i].lower())
                self.assertNotRegex(en[i], HAN)

    def test_mimi_has_individual_sounds_without_stacking(self):
        zh = acting.cue(MIMI, "要不要一起玩？", [])
        en = acting.cue(MIMI, "Want to join us?", [])
        self.assertIn("唔", zh)
        self.assertIn("一种", zh)
        for sound in (r"\bwu+\b", r"\be{4,}\b", r"\ben{3,}\b"):
            self.assertRegex(en, sound)
        self.assertIn("never stack", en.lower())
        self.assertNotRegex(en, HAN)

    def test_surprise_and_a_request_to_be_serious(self):
        self.assertIn("delighted", acting.cue(MIMI, "Seriously? We won!", []))
        self.assertNotRegex(acting.cue(MIMI, "Please take this seriously.", []), TICS)

    def test_serious_question_overrides_playful_history(self):
        history = exchange("We won!", "wu… hooray!")
        for i, name in enumerate(cast.EN):
            for question in ("我好难过，别开玩笑", "I am really upset, please be serious",
                             "请写一段代码", "Please debug my traceback"):
                with self.subTest(name=name, question=question):
                    cue = acting.cue(i, question, history)
                    self.assertNotRegex(cue, TICS)
                    if HAN.search(question):
                        self.assertIn("认真", cue)
                    else:
                        self.assertNotRegex(cue, HAN)
                        self.assertIn("serious", cue.lower())

    def test_followup_mood_and_avoiding_a_repeated_opener(self):
        for question, win, distress, opener in (
            ("还有呢？", "终于成功了", "我好难过", "唔……"),
            ("And then?", "We won!", "I am really upset", "ennn…"),
        ):
            with self.subTest(question=question):
                first = acting.cue(MIMI, question, [])
                happy = acting.cue(MIMI, question, exchange(win, "🎉"))
                gentle = acting.cue(MIMI, question, exchange(distress, "🤍"))
                self.assertEqual(len({first, happy, gentle}), 3)
                self.assertNotRegex(gentle, TICS)
                self.assertNotEqual(happy, acting.cue(MIMI, question, exchange(win, opener)))
                self.assertEqual(acting.cue(MIMI, question, []), first)


class ConversationDirection(unittest.IsolatedAsyncioTestCase):
    async def test_system_prompt_uses_only_the_current_conversation(self):
        tick = 0
        model = AsyncMock(return_value="唔……")
        mimi = brain.Conversation(model, clock=lambda: tick, voice=MIMI)
        zeno = brain.Conversation(model, clock=lambda: tick, voice=3)
        key = (11, 22)
        private = "终于跑通了！私人的小项目"
        await mimi.chat(key, private)
        question = "What comes next?"
        for voice, current, expected in (
            (mimi, key, exchange(private, "唔……")),
            (mimi, (11, 33), []),
            (mimi, (44, 22), []),
            (zeno, key, []),
        ):
            with self.subTest(name=cast.EN[voice.voice], key=current):
                tick += 10
                await voice.chat(current, question)
                messages = model.await_args.args[0]
                self.assertEqual(messages[1:-1], expected)
                self.assertEqual(messages[0]["role"], "system")
                prompt = messages[0]["content"]
                self.assertNotRegex(prompt, HAN)
                self.assertIn(acting.cue(voice.voice, question, expected), prompt)
        mimi.forget(22)
        tick += 10
        await mimi.chat(key, question)
        messages = model.await_args.args[0]
        self.assertEqual(messages[1:-1], [])
        self.assertIn(acting.cue(MIMI, question, []), messages[0]["content"])


if __name__ == "__main__":
    unittest.main()
