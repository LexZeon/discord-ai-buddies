import json
import unittest
from unittest.mock import AsyncMock

import followup
from followup import FollowUps, should_reply, stops


TURNS = [
    {"role": "user", "content": "How do I compare two models?"},
    {"role": "assistant", "content": "Start with the same held-out examples."},
]
GREETING = [
    {"role": "user", "content": "Hi"},
    {"role": "assistant", "content": "wu…? 🦉"},
]
OPINIONS = (
    "u agree?", " U   AGREE?! ", "do you agree", "Do u agree with that?", "you agree?",
    "WDYT", "What do you think?", "what about u", "how about you?", "wbu!", "HBU?",
    "你同意吗", "你认同吗？", "你觉得呢", "你怎么看？", "你呢", "那，你呢？",
)
CLARIFICATIONS = ("why?", "How so?", "WDYM", "what do u mean?", "为什么？", "为啥", "什么意思", "怎么说呢？")
OTHER = (
    "I agree", "you agree.", "agree", "I think you agree", "we agree?", "Does she agree?",
    "do you agree, Alex?", "what about Alex?", "what do you think about tomorrow's game?",
    "Bob, wdyt?", "Why is the sky blue?", "我同意", "你同意了。", "你觉得呢，阿明？", "他怎么看？",
)


class Routing(unittest.TestCase):
    def test_opinion_recognizer_is_specific(self):
        self.assertTrue(callable(getattr(followup, "asks_opinion", None)))
        for text in OPINIONS:
            self.assertTrue(followup.asks_opinion(text), text)
        for text in (*OTHER, *CLARIFICATIONS, "stop", "", None, "<@42> u agree?", "!wdyt"):
            self.assertFalse(followup.asks_opinion(text), text)

    def setUp(self):
        self.t = 0
        self.routes = FollowUps(clock=lambda: self.t)

    def test_window_no_implicit_renewal(self):
        self.routes.start(1, 2, 3, 0)
        self.t = 179.999
        self.assertEqual(self.routes.active(1, 2, 3), 0)
        self.t = 180
        self.assertIsNone(self.routes.active(1, 2, 3))

    def test_takeover_isolation_and_clear(self):
        self.routes.start(1, 2, 3, 0)
        self.routes.start(2, 2, 3, 1)
        self.routes.start(1, 3, 3, 2)
        self.t = 120
        self.routes.start(1, 2, 4, 4)
        self.assertIsNone(self.routes.active(1, 2, 3))
        self.assertEqual(self.routes.active(1, 2, 4), 4)
        self.routes.end(2, 2)
        self.assertIsNone(self.routes.active(2, 2, 3))
        self.t = 181
        self.routes.purge()
        self.assertIsNone(self.routes.active(1, 3, 3))
        self.assertEqual(self.routes.active(1, 2, 4), 4)
        self.routes.start(5, 2, 0, 2)
        self.routes.start(1, 5, 3, 1)
        self.routes.forget(2)
        self.assertIsNone(self.routes.active(1, 2, 4))
        self.assertIsNone(self.routes.active(5, 2, 0))
        self.assertEqual(self.routes.active(1, 5, 3), 1)

    def test_stops(self):
        for text in ("谢谢啦！", "拜拜", "Thanks!", "bye 👋", "Stop replying.", "别回复了"):
            self.assertTrue(stops(text), text)
        for text in ("How to stop training?", "怎么停止程序", "别的模型呢？"):
            self.assertFalse(stops(text))


class Classification(unittest.IsolatedAsyncioTestCase):
    async def test_six_cheer_continues_only_a_valid_exchange(self):
        model = AsyncMock(side_effect=AssertionError("No classification call is needed"))
        for text in ("666", "６６６！", "666🔥", "👏666", "666啊"):
            self.assertTrue(await should_reply(model, GREETING, text), text)
        for text in ("123", "666666", "666.0", "666 no reply", "<@42> 666", "> 666", "验证码 666"):
            self.assertFalse(await should_reply(model, GREETING, text), text)
        for turns in ([], GREETING[:1], [{"role":"assistant","content":"password: hidden"}]):
            self.assertFalse(await should_reply(model, turns, "666"))
        model.assert_not_awaited()

    async def test_cache_question_keeps_zeno_despite_token_in_reply(self):
        turns = [
            {"role":"user","content":"what is the kv cache for"},
            {"role":"assistant","content":"A KV cache keeps keys and values for earlier tokens. That avoids recomputing past attention projections during decoding."},
        ]
        model = AsyncMock(side_effect=TimeoutError())
        for q in ("y not call it a qkv cache", "why isn’t it QKV cache?", "why not cache Q",
                  "y?", "why?", "how so?", "u agree?", "what do u mean?"):
            self.assertTrue(await should_reply(model, turns, q), q)
        model.assert_not_awaited()
        for q in ("why not try pizza?", "why is it so hot?", "Alex, why not cache Q?",
                  "why not cache Q, everyone?", "y its not basketball season"):
            self.assertFalse(await should_reply(model, turns, q),q)
        self.assertEqual(model.await_count,5)

    async def test_technical_vocabulary_and_credential_labels_stay_distinct(self):
        for text in ("what is a token?", "Every new token needs a fresh Q/K/V projection.",
                     "The next token is predicted from previous tokens.", "token embeddings",
                     "why does each token need a query?", "What is the token count?",
                     "KV cache stores tensors from every token it's already seen.",
                     "Attention uses older keys. For the new token we just project once.",
                     "A transformer can run token by token without redoing past work.",
                     "The next token may surprise you!", "A new token’s attention is computed.",
                     "How much does KV memory grow per token?", "The current token's query changes."):
            self.assertFalse(followup.private_text(text),text)
        model=AsyncMock(return_value='{"reply":true}')
        for text in ("token=placeholder","token: hidden","token：hidden","my token is private",
                     "BOT_TOKEN = dummy","Discord token hidden","refresh token is missing",
                     "new token abc123","token embeddings and token: hidden",
                     "LLM development, the new token abc123", "attention and my token is hidden",
                     "KV cache. Here’s the token = hidden", "KV cache and Discord token here",
                     "a new token only computes a query. secret: hidden","API key: hidden"):
            self.assertTrue(followup.private_text(text),text)
            self.assertFalse(await should_reply(model,TURNS,text))
            history = [TURNS[0], {"role":"assistant","content":text}]
            self.assertFalse(await should_reply(model,history,"why not cache Q?"))
        model.assert_not_awaited()

    async def test_opinion_after_greeting_works_even_if_classifier_would_decline(self):
        model = AsyncMock(return_value='{"reply":false}')
        for question in OPINIONS:
            self.assertTrue(await should_reply(model, GREETING, question), question)
        model.assert_not_awaited()

    async def test_short_clarification_does_not_need_classifier(self):
        model = AsyncMock(side_effect=TimeoutError())
        for question in CLARIFICATIONS:
            self.assertTrue(await should_reply(model, TURNS, question), question)
        model.assert_not_awaited()

    async def test_other_messages_still_use_context(self):
        model = AsyncMock(return_value='{"reply":false}')
        for text in OTHER:
            self.assertFalse(await should_reply(model, TURNS, text), text)
        self.assertEqual(model.await_count, len(OTHER))

    async def test_direct_question_still_checks_privacy_history_and_stops(self):
        model = AsyncMock(return_value='{"reply":true}')
        for text in ("stop", "先不聊了。", "<@42> u agree?", "u agree? https://example.org",
                     "u agree? password: hidden", "> wdyt", "!why", "why?" + "!" * 501):
            self.assertFalse(await should_reply(model, GREETING, text), text)
        for turns in (None, [], GREETING[:1], [None], [GREETING[-1], GREETING[-1]],
                      [{"role": "system", "content": "hi"}, GREETING[-1]],
                      [GREETING[0], {"role": "assistant", "content": " "}],
                      [{"role": "user", "content": "密码"}, GREETING[-1]],
                      [GREETING[0], {"role": "assistant", "content": "password: hidden"}]):
            for question in ("u agree?", "什么意思？"):
                self.assertFalse(await should_reply(model, turns, question), turns)
        model.assert_not_awaited()

    async def test_local_filter(self):
        model = AsyncMock(return_value='{"reply":true}')
        for text in ("", "🙏", "Thanks!", "see you", "https://example.org", "www.example.org",
                     "<@77> what?", "<#123> news", "你好 @here", "/ask news", "!ping",
                     "secret=xyz", "password: foo", "sk-" + "x" * 18, "验证码 123456",
                     "> hey", "“小鱼”", "ok", "清空", "a" * 501):
            self.assertFalse(await should_reply(model, TURNS, text), text)
        for turns in (None, [], [None], TURNS[:1], [{"role": "system", "content": "go"}]):
            self.assertFalse(await should_reply(model, turns, "How?"))
        sensitive = [{"role": "user", "content": "password: xyz"}, TURNS[-1]]
        self.assertFalse(await should_reply(model, sensitive, "How?"))
        model.assert_not_awaited()

    async def test_context_and_schema(self):
        model = AsyncMock(return_value='{"reply":true}')
        turns = [{"role": "user", "content": "older private turn"}, *TURNS]
        self.assertTrue(await should_reply(model, turns, "那样本怎么挑？"))
        args = model.await_args
        self.assertTrue(args.kwargs["json_mode"])
        self.assertLessEqual(args.kwargs["max_tokens"], 64)
        self.assertNotIn("older private turn", str(args))
        payload = json.loads(args.args[0][1]["content"])
        self.assertEqual(payload["candidate"], "那样本怎么挑？")
        self.assertEqual(payload["assistant"], TURNS[-1]["content"])

    async def test_fail_closed(self):
        for value in ('{"reply":false}', '{"reply":1}', '{"reply":"yes"}', "true", None,
                      '{"reply":false,"reply":true}',
                      "malformed", {"reply": True, "uncertain": True}, TimeoutError()):
            model = AsyncMock(side_effect=[value])
            self.assertFalse(await should_reply(model, TURNS, "How many examples?"))


if __name__ == "__main__":
    unittest.main()
