"""Public speaker attribution, bounded excerpts and in-character replies."""
import json
import unittest
from unittest.mock import AsyncMock

import acting
import brain
import nearby
import settings
import test_nearby
import yuki


class QuoteTests(unittest.TestCase):
    setUp = test_nearby.NearbyContext.setUp
    message = test_nearby.NearbyContext.message

    def select(self, *messages):
        return nearby.select(messages, self.current, include_others=True)

    def test_mimi_robot_plan_preserves_both_roles_within_the_same_budget(self):
        plan = ("Ennn… Rika! She can turn a box of spare parts into something useful. If we start with a model train, "
                "a miniature loading dock and some track, she could handle the soldering iron. "
                "I'd just bring my wiring diagram and a bag of spare switches for us to try together.")
        self.assertNotIn("wiring diagram", plan[:nearby.MAX_TEXT])
        row, = self.select(self.message(3, plan, speaker=test_nearby.MIMI))
        self.assertEqual(row["speaker"], "Mimi")
        self.assertTrue(row["excerpted"])
        self.assertLessEqual(len(row["text"]), 180)
        for word in ("Rika", "soldering iron", "I'd just bring", "wiring diagram", "…"):
            self.assertIn(word, row["text"])
        member, = self.select(self.message(3, plan))
        self.assertEqual(member["text"], plan[:180])
        self.assertTrue(member["excerpted"])

    def test_mentions_keep_the_writer_and_the_buddy_distinct(self):
        for tag in ("<@{}>", "<@!{}>"):
            ask = "Any ideas, " + tag.format(settings.APP_IDS[5]) + "?"
            row, = self.select(self.message(3, ask, speaker=settings.APP_IDS[4]))
            self.assertEqual(row["speaker"], "Niko")
            self.assertEqual(row["addressed_to"], "Yuki")
            self.assertEqual(row["text"], "Any ideas, Yuki?")
            self.assertNotIn(str(settings.APP_IDS[5]), str(row))
            self.assertFalse(self.select(self.message(3, ask)))

    def test_do_not_expose_unknown_mentions_or_sensitive_message_tails(self):
        call = f"Over to <@{settings.APP_IDS[4]}>"
        for tail in (f" and <@{test_nearby.OTHER}>", " and <@&123>", " and <#123>",
                     " hello" * 70 + " password: example", " https://example.org/"):
            post = self.message(3, call + tail, speaker=test_nearby.MIMI)
            self.assertFalse(self.select(post), tail)
        self.assertFalse(self.select(self.message(3, call, speaker=test_nearby.OTHER, bot=True)))

    def test_multilingual_excerpts_obey_both_limits(self):
        for text in ("猫头鹰借来了一张图纸" * 26, "the little owl has a diagram " * 11):
            quotes = self.select(*(self.message(i, text, speaker=test_nearby.MIMI) for i in range(1, 26)))
            self.assertLessEqual(len(quotes), nearby.LIMIT)
            self.assertLessEqual(sum(len(r["text"]) for r in quotes), nearby.MAX_TOTAL)
            self.assertTrue(all(0 < len(r["text"]) <= 180 and r["excerpted"] for r in quotes))
            self.assertTrue(quotes[-1]["text"].endswith(text.strip()[-10:]))


class RequestTests(unittest.TestCase):
    def test_challenges_have_different_expected_actions(self):
        for intent, requests in (
            ("laugh", ("I bet you can't make me laugh 😸", "Can u make me giggle?",
                       "Tell me a terrible joke.", "我赌你逗不笑我", "给我讲个冷笑话")),
            ("blush", ("I bet you can’t make me blush 😼", "Make me blush", "你敢不敢让我脸红？")),
            ("tease", ("Could you tease me a bit?", "Tease me", "Please roast me", "逗逗我")),
        ):
            for text in requests:
                self.assertEqual(acting.performance(text), intent, text)

    def test_negations_quotes_and_unrelated_topics_never_force_an_act(self):
        for text in ("Don't tease me.", "I am sad, tease me.", "Do not make me blush", "Stop teasing me",
                     "You make me laugh", "Why did you tease me?", "Tell me what a joke is.",
                     'Translate "make me laugh"', "My friend said tease me", "Explain training and inference.",
                     "我最近压力大，别逗我", "不要再逗逗我了", "她说让我脸红", "你逗我笑了"):
            self.assertEqual(acting.performance(text), "", text)


class PromptTests(unittest.IsolatedAsyncioTestCase):
    async def test_brief_comparison_keeps_one_sentence_per_concept(self):
        model = AsyncMock(return_value="Training adjusts weights. Inference applies them.")
        voice = brain.Conversation(model, voice=3)
        text = "Explain training vs inference in two sentences."
        await voice.chat((10, 22), text)
        messages = model.await_args.args[0]
        self.assertIn("sentence one to the first concept", messages[0]["content"])
        self.assertEqual(messages[-1]["content"], text)

    async def test_pronouns_in_prose_survive_role_mapping_and_followup(self):
        model = AsyncMock(return_value="You booked a surprise in advance? 😼")
        voice = brain.Conversation(model, clock=lambda: 1000, voice=5)
        key = (10, 22)
        prior = [{"role":"user", "content":"Tell me a terrible joke."},
                 {"role":"assistant", "content":"Why did the knight bring a fan? To keep the armor cool."}]
        voice.history[key] = (990, prior)
        speaker = {"speaker":"you", "kind":"member", "display_name":"Sunny"}
        rows = [dict(speaker, text="Can you tell a joke?"),
                {"speaker":"Niko", "reply_to":"you", "reply_to_line":1, "text":"Yuki, you are up."}]
        question = "Could you tease me a bit?"
        visible = await voice.chat(key, question, scene={"current_speaker":speaker}, nearby_chat=rows)
        messages = model.await_args.args[0]
        self.assertEqual(model.await_count, 1)
        self.assertIn("The person requested the previous joke", messages[0]["content"])
        self.assertNotIn("Sunny", messages[0]["content"])
        quote = json.loads(messages[-2]["content"])
        self.assertEqual(quote["current_speaker"]["speaker"], "asker")
        self.assertEqual(quote["responding_bot"], "Yuki")
        self.assertEqual(quote["recent_chat"][1]["reply_to"], "asker")
        self.assertEqual(quote["recent_chat"][1]["reply_to_line"], 1)
        self.assertEqual(quote["recent_chat"][1]["text"], "Yuki, you are up.")
        self.assertEqual(quote["recent_chat"][0]["text"], "Can you tell a joke?")
        self.assertEqual(speaker["speaker"], "you")
        self.assertEqual(rows[1]["reply_to"], "you")
        self.assertEqual(voice.history[key][1], prior + [
            {"role":"user","content":question}, {"role":"assistant","content":visible}])

    async def test_explicit_transfer_and_spontaneous_invitation_have_different_tasks(self):
        for switch in (True, False):
            model = AsyncMock(return_value="Hey, would you like the mic?")
            voice = brain.Conversation(model, voice=5)
            scene = dict(invited_by="Niko", invitation="Would you like a mic?", requested_switch=switch)
            await voice.chat((10, 22), "Tell me a joke.", scene=scene)
            messages = model.await_args.args[0]
            self.assertEqual("one complete joke" in messages[0]["content"], switch)
            self.assertEqual(messages[-1]["content"] == "Tell me a joke.", switch)

    async def test_challenges_keep_exact_question_and_respect_personal_opt_out(self):
        for text, instruction in (("I bet you can't make me laugh 😸", "punchline in the same reply"),
                                  ("I bet you can't get me to blush 😸", "specific, sweet compliment"),
                                  ("Tease me", "single affectionate roast")):
            model = AsyncMock(return_value="Oh, Zako ❤~ there you are.")
            voice = brain.Conversation(model, voice=5)
            reply = await voice.chat((10, 22), text, allow_zako=False)
            messages = model.await_args.args[0]
            self.assertNotIn(yuki.EN, reply)
            self.assertIn(instruction, messages[0]["content"])
            self.assertNotIn("I owe you candy", messages[0]["content"])
            self.assertEqual(messages[-1], {"role":"user","content":text})

    async def test_different_focus_for_hypothetical_support_and_factual_topics(self):
        for text, instruction in (("Who would you secretly save a seat for?", "hypothetical choice"),
                                  ("I am overwhelmed with school lately.", "personal schedule"),
                                  ("Explain training vs inference in two sentences.", "qualify the comparison")):
            model = AsyncMock(return_value="OK")
            voice = brain.Conversation(model, voice=1)
            await voice.chat((10, 22), text)
            self.assertIn(instruction, model.await_args.args[0][0]["content"])


if __name__ == "__main__":
    unittest.main()
