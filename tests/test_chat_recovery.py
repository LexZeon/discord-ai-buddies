"""Only blank chat responses retry. User-visible operational messages stay in English."""
import asyncio
import unittest
from unittest.mock import AsyncMock,patch

import brain
import test_identity


def reply(value, finish="stop"):
    return {"choices":[{"message":{"content":value},"finish_reason":finish}]}


class EmptyCompletion(unittest.IsolatedAsyncioTestCase):
    async def test_internal_note_alone_is_not_a_chat_reply(self):
        model=brain.DeepSeek(None,"stub")
        model.request=AsyncMock(side_effect=[reply("[[PROFILE_NOTE]] I like tea"),reply("Tea time!")])
        with patch.object(brain.asyncio,"sleep",AsyncMock()):
            self.assertEqual(await model.complete([]),"Tea time!")
        self.assertEqual(model.request.await_count,2)

    async def test_blank_then_normal_text_retries_once_without_json(self):
        model = brain.DeepSeek(None,"stub")
        model.request=AsyncMock(side_effect=[reply("  "),reply("Here’s a project!")])
        with patch.object(brain.asyncio,"sleep",AsyncMock()):
            self.assertEqual(await model.complete([]),"Here’s a project!")
        self.assertEqual(model.request.await_count,2)
        self.assertNotIn("response_format", model.request.await_args.args[1])

    async def test_no_retry_on_classifier_invalid_filter_or_provider_errors(self):
        for responses,mode,code in [
            ([reply(None)],True,"empty"),
            ([reply("","content_filter")],False,"invalid"),
            ([{}],False,"invalid"),
            ([brain.ServiceError("sensitive","setup")],False,"setup"),
            ([brain.ServiceError("sensitive","busy")],False,"busy"),
            ([brain.ServiceError("sensitive","network")],False,"network"),
            ([reply(""),reply("")],False,"empty"),
        ]:
            model=brain.DeepSeek(None,"stub")
            model.request=AsyncMock(side_effect=responses)
            with patch.object(brain.asyncio,"sleep",AsyncMock()),self.assertRaises(brain.ServiceError) as err:
                await model.complete([],json_mode=mode)
            self.assertEqual(model.request.await_count,len(responses))
            self.assertEqual(err.exception.code,code)
            self.assertNotIn("sensitive",brain.chat_error(err.exception))
            self.assertNotRegex(brain.chat_error(err.exception),r"[\u3400-\u9fff]")


class Feedback(unittest.IsolatedAsyncioTestCase):
    setUp = test_identity.Identity.setUp
    deliver = test_identity.Identity.deliver

    async def test_english_controls_and_chinese_conversation(self):
        for command in ("帮助","清空","我的档案","开启档案","关闭档案","删除档案"):
            self.assertNotRegex(await self.deliver(command,dm=1),r"[\u3400-\u9fff]")
        self.complete.return_value="好呀，画个小机器人吧。"
        self.assertIn("机器人",await self.deliver("Mimi，今天画什么好呢？"))

    async def test_no_false_connection_error_or_ghost_write(self):
        await self.deliver("profile on",dm=5)
        for exc,expected in [(brain.ServiceError("hidden","empty"),"empty answer"),
                             (asyncio.TimeoutError(),"timed out"),(ValueError("hidden"),"finish this reply")]:
            self.complete.side_effect=exc
            result=await self.deliver("Koko, I love building toy rockets. Ideas?")
            self.assertIn(expected,result)
            self.assertNotIn("hidden",result)
            self.assertNotRegex(result,r"[\u3400-\u9fff]")
            self.assertEqual(self.squad._profiles.read(101).text,"")
