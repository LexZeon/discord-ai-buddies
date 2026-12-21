"""Offline checks for shared delayed replies. No Discord client, credentials or model."""

import asyncio
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

import unanswered


def msg(mid=10, cid=20, uid=30, bot=False, **changes):
    return NS(id=mid, channel=NS(id=cid), author=NS(id=uid, bot=bot), **changes)


class TextTests(unittest.TestCase):
    def test_open_conversation(self):
        for text in ("Hey everyone!", "Anyone building a demo?", "新同学来报到", "求组队！", "你好"):
            self.assertTrue(unanswered.eligible_text(text), text)

    def test_six_cheer_is_an_expression_not_a_general_numeric_exception(self):
        for text in ("6", "66", "666", "6666", " ６６６！ ", "666😂", "👏 666 👏", "666啊", "666～"):
            self.assertTrue(unanswered.eligible_text(text), text)
        for text in ("1666", "6660", "6 6 6", "666666", "666-123", "666.1",
                     "123", "１２３４５６", "666 123", "666\n123", "666\u200b",
                     "666 @here", "666 no reply", "666别回", "> 666", "!666", "/666",
                     "PIN 666", "验证码 666", "666 https://example.org"):
            self.assertFalse(unanswered.eligible_text(text), text)

    def test_skip_noise_addressing_commands_links_stop_and_secrets(self):
        for text in (None, "", "/ping", "!debug", "Koko hello",
                     "墨墨在吗", "@everyone hi", "Please ask <@111> first.", "＠staff hello",
                     "<#12345>", "Koko roles", "问卷", "morning on", "Stop!", "先不聊了。",
                     "Please don't reply to this", "这个不用回复", "https://example.org/",
                     "Look at example.com", "test@example.org", "my api_key = ...",
                     "我的验证码是 123456", "Call (123) 456-7890", "a" * 1501):
            self.assertFalse(unanswered.eligible_text(text), text)


class QuietPeriod(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.reply = AsyncMock()
        self.queue = unanswered.Unanswered(self.reply)
        self.addAsyncCleanup(self.queue.close)
        self.timers = []

        async def sleep(delay):
            gate = asyncio.Event()
            self.timers.append((delay, gate))
            await gate.wait()

        # Mock only the module's delay. Other tasks and asyncio itself keep a real clock.
        loop_api = NS(get_running_loop=asyncio.get_running_loop, current_task=asyncio.current_task,
                      create_task=asyncio.create_task, gather=asyncio.gather, sleep=sleep)
        self.enterContext(patch.object(unanswered, "asyncio", loop_api))

    async def advance(self, i):
        self.timers[i][1].set()
        await asyncio.sleep(0)

    async def test_six_clients_wait_once_and_ignore_late_duplicates(self):
        for _ in range(6):
            self.queue.observe(msg(), True)
        await asyncio.sleep(0)
        self.assertEqual([delay for delay, _ in self.timers], [60])
        self.reply.assert_not_awaited()
        self.assertTrue(self.queue.current(msg()))
        await self.advance(0)
        self.reply.assert_awaited_once_with(msg())
        self.assertFalse(self.queue.current(msg()))
        self.queue.observe(msg(), True)
        self.queue.observe(msg(9), True)
        await asyncio.sleep(0)
        self.assertEqual(len(self.timers), 1)

    async def test_burst_restarts_delay_and_stale_events_do_not_replace_it(self):
        self.queue.observe(msg(), True)
        await asyncio.sleep(0)
        self.queue.observe(msg(12), True)
        self.queue.observe(msg(11, uid=44), False)
        await self.advance(0)
        self.reply.assert_not_awaited()
        self.assertTrue(self.queue.current(msg(12)))
        await self.advance(1)
        self.reply.assert_awaited_once_with(msg(12))

    async def test_bot_webhook_reply_or_command_cancels_pending(self):
        for i, (changes, eligible) in enumerate((
                (dict(bot=True), True), (dict(webhook_id=3), True),
                (dict(reference=NS()), True), (dict(mentions=[NS(id=10)]), True),
                (dict(uid=44), False), ({}, False))):
            self.queue.observe(msg(cid=i), True)
            await asyncio.sleep(0)
            self.queue.observe(msg(11, cid=i, **changes), eligible)
            self.assertFalse(self.queue.current(msg(11, cid=i)))
            await self.advance(i)
        self.reply.assert_not_awaited()

    async def test_edits_deletes_and_other_channels(self):
        self.queue.observe(msg(), True)
        self.queue.observe(msg(12, cid=22), True)
        await asyncio.sleep(0)
        self.queue.cancel(20, 10)
        self.queue.cancel(22, 11)
        self.queue.observe(msg(), True)
        self.queue.cancel(33, 25)
        self.queue.observe(msg(25, cid=33), True)
        await self.advance(0)
        await self.advance(1)
        self.reply.assert_awaited_once_with(msg(12, cid=22))
        self.assertFalse(self.queue.current(msg(25, cid=33)))

    async def test_newer_delete_before_message_cancels_old_timer(self):
        self.queue.observe(msg(101),True)
        await asyncio.sleep(0)
        self.queue.cancel(20,102)
        self.queue.observe(msg(102),True)
        await self.advance(0)
        self.reply.assert_not_awaited()

    async def test_new_activity_during_generation_cannot_send_old_result(self):
        started = asyncio.Event()
        sent = []

        async def slow(message):
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                pass  # Simulate a model that returns a result despite cancellation.
            if self.queue.current(message):
                sent.append(message)

        self.reply.side_effect = slow
        self.queue.observe(msg(), True)
        await asyncio.sleep(0)
        await self.advance(0)
        self.assertTrue(started.is_set())
        self.queue.observe(msg(11, uid=45), True)
        await asyncio.sleep(0)
        self.assertTrue(self.queue.current(msg(11)))
        self.assertFalse(sent)

    async def test_shutdown_cancels_and_releases_every_timer(self):
        self.queue.observe(msg(), True)
        await asyncio.sleep(0)
        await self.queue.close()
        self.queue.observe(msg(11), True)
        await self.advance(0)
        self.reply.assert_not_awaited()
        self.assertFalse(self.queue.current(msg(11)))
        self.assertFalse(self.queue._latest)
        self.assertIsNone(self.queue._sweep)

    async def test_claim_once_and_ignore_own_echo_during_send(self):
        sent = []

        async def send(message):
            if self.queue.claim(message):
                self.queue.observe(msg(11, uid=40, bot=True), False)
                await asyncio.sleep(0)  # The gateway already saw this send.
                sent.append(message.id)

        self.reply.side_effect = send
        self.queue.observe(msg(), True)
        await asyncio.sleep(0)
        self.assertFalse(self.queue.claim(msg(9)))
        await self.advance(0)
        self.assertFalse(self.queue.claim(msg()))
        await asyncio.sleep(0)
        self.assertEqual(sent, [10])


if __name__ == "__main__":
    unittest.main()
