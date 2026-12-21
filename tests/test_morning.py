"""No Discord login, RSS or model calls. All settings live in a temporary directory."""

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as NS
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import discord

import brain
import morning
import settings


POST = "**AI Digest**\nPaper · 2026-01-01 · <https://arxiv.org/abs/example>\n\nQuestion?"


class MorningTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings, "HOME", Path(home)))
        self.now = datetime(2026, 1, 1, 8, tzinfo=brain.PACIFIC)
        self.enterContext(patch.object(brain, "now", side_effect=lambda: self.now))
        self.guild = NS(id=settings.GUILD_ID, owner_id=123, me=NS(id=settings.APP_IDS[0]))
        self.channel = Mock(spec=discord.TextChannel, id=45, guild=self.guild,
                            type=discord.ChannelType.text, send=AsyncMock())
        self.access = discord.Permissions(view_channel=True, send_messages=True)
        self.channel.permissions_for.return_value = self.access
        self.client = NS(user=NS(id=settings.APP_IDS[0]), get_channel=Mock(return_value=self.channel),
                         is_ready=Mock(return_value=True), is_closed=Mock(return_value=False))
        self.brief = AsyncMock(return_value=POST)
        self.schedule = morning.Schedule(self.client, self.brief)

    async def command(self, cmd="morning on", **kw):
        message = NS(**{"guild": self.guild, "channel": self.channel, "mentions": [],
                        "content": "Koko " + cmd, "author": NS(id=123, bot=False),
                        "webhook_id": None, **kw})
        return await self.schedule.command(message, cmd)

    async def test_disabled_by_default_only_named_koko_owner_commands(self):
        for changes in ({"author": NS(id=222, bot=False)}, {"guild": None}, {"webhook_id": 5},
                        {"guild": NS(id=1, owner_id=123)}, {"channel": NS(id=1)},
                        {"content": "morning on"}, {"content": "Mimi morning on"}):
            await self.command(**changes)
        self.client.user.id = settings.APP_IDS[1]
        await self.command()
        self.client.user.id = settings.APP_IDS[0]
        self.assertIn("off", await self.command("morning status"))
        await self.schedule.tick()
        self.brief.assert_not_awaited()
        self.assertFalse(list(settings.HOME.iterdir()))

    async def test_window_languages_mentions_and_restart(self):
        await self.command("开启早报", content=f"<@{self.client.user.id}> 开启早报", mentions=[self.client.user])
        self.assertIn("Chinese", await self.command("早报状态"))
        for hr in (7, 9):
            self.now = self.now.replace(hour=hr)
            await self.schedule.tick()
        self.brief.assert_not_awaited()
        self.now = self.now.replace(hour=8, minute=59)
        await self.schedule.tick()
        self.brief.assert_awaited_once_with("2026-01-01", "zh")
        self.channel.send.assert_awaited_once()
        sent = self.channel.send.await_args
        self.assertEqual(sent.args, (POST,))
        self.assertEqual(sent.kwargs["allowed_mentions"].to_dict(), {"parse": []})
        self.assertTrue(sent.kwargs["suppress_embeds"])
        await self.command("关闭早报")
        self.assertIn("off", await self.command("早报状态"))
        await self.command()
        other = morning.Schedule(self.client, self.brief)
        await other.tick()
        self.channel.send.assert_awaited_once()
        self.now += timedelta(days=1)
        await other.tick()
        self.brief.assert_awaited_with("2026-01-02", "en")
        self.assertEqual(self.channel.send.await_count, 2)

    async def test_require_ready_koko_and_source(self):
        await self.command()
        self.client.is_ready.return_value = False
        await self.schedule.tick()
        self.client.is_ready.return_value = True
        self.client.user.id = settings.APP_IDS[1]
        await self.schedule.tick()
        self.client.user.id = settings.APP_IDS[0]
        self.client.get_channel.return_value = None
        await self.schedule.tick()
        self.brief.assert_not_awaited()
        self.client.get_channel.return_value = self.channel
        self.brief.return_value = "Unavailable"
        await self.schedule.tick()
        self.channel.send.assert_not_awaited()
        self.brief.return_value = POST
        await self.schedule.tick()
        self.channel.send.assert_awaited_once()

    async def test_skip_unavailable_destination_before_generating(self):
        await self.command()
        self.access.send_messages = False
        await self.schedule.tick()
        self.access.send_messages = True
        self.access.view_channel = False
        await self.schedule.tick()
        self.access.view_channel = True
        self.guild.me = None
        await self.schedule.tick()
        self.brief.assert_not_awaited()
        self.guild.me = NS(id=settings.APP_IDS[0])
        await self.schedule.tick()
        self.brief.assert_awaited_once()
        self.channel.send.assert_awaited_once()

    async def test_recheck_destination_after_brief_generation(self):
        await self.command()
        async def withdrawn(*args):
            self.access.send_messages = False
            return POST
        self.brief.side_effect = withdrawn
        await self.schedule.tick()
        self.channel.send.assert_not_awaited()
        self.assertIsNone(morning._state()[2])
        self.brief.side_effect = None
        self.access.send_messages = True
        await self.schedule.tick()
        self.channel.send.assert_awaited_once()

    async def test_roles_board_and_unsendable_channels_cannot_be_selected(self):
        self.access.send_messages = False
        await self.command()
        self.assertIn("off", await self.command("morning status"))
        self.access.send_messages = True
        self.channel.id = settings.ROLES_CHANNEL_ID
        await self.command()
        self.assertIn("off", await self.command("morning status"))
        morning._state(change=(self.channel.id, "en"))
        await self.schedule.tick()
        self.brief.assert_not_awaited()

    async def test_no_post_after_owner_turns_off_or_window_ends(self):
        async def change(day, lang):
            await self.command("morning off")
            return POST
        await self.command()
        self.brief.side_effect = change
        await self.schedule.tick()
        self.assertIn("off", await self.command("morning status"))

        async def slow(day, lang):
            self.now = self.now.replace(hour=9)
            return POST
        await self.command()
        self.brief.side_effect = slow
        await self.schedule.tick()
        self.channel.send.assert_not_awaited()

    async def test_uncertain_delivery_never_retried(self):
        await self.command()
        self.channel.send.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            await self.schedule.tick()
        await morning.Schedule(self.client, self.brief).tick()
        self.channel.send.assert_awaited_once()

    async def test_concurrent_app_instances_can_only_send_once(self):
        await self.command()
        async def slow(day, lang):
            await asyncio.sleep(0)
            return POST
        self.brief.side_effect = slow
        other = morning.Schedule(self.client, self.brief)
        await asyncio.gather(self.schedule.tick(), other.tick())
        self.assertEqual(self.brief.await_count, 2)
        self.channel.send.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
