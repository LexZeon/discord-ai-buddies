"""Service tests using a local Discord client with a mocked start, never a login."""

import asyncio
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import parse_qs, urlsplit

import discord

import cast
import service
import settings


def message(text, user=101, **changes):
    return NS(**{
        "author": NS(id=user, bot=False), "guild": NS(id=settings.GUILD_ID),
        "channel": NS(id=222), "webhook_id": None, "content": text,
        "mentions": [NS(id=77)] if "<@77>" in text else [],
        "reply": AsyncMock(), **changes,
    })


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.notify = Mock()
        self.squad = service.Squad(self.notify)
        self.squad._voices = [NS(chat=AsyncMock(return_value="ok"), forget=Mock(), inflight={})
                              for _ in cast.NAMES]
        self.squad._has_key = True
        self.squad._model = NS(complete=AsyncMock())
        self.squad._session = object()

    async def test_scope_and_mentions_only(self):
        for change in ({"author": NS(bot=True)}, {"webhook_id": 4}, {"guild": None},
                       {"guild": NS(id=1)}, {"content": "normal discussion"}):
            m = message("<@77> hi", **change)
            await self.squad._handle(0, 77, True, m)
            m.reply.assert_not_awaited()
        m = message(f"{cast.NAMES[0]} 你好")
        await self.squad._handle(0, 77, False, m)
        m.reply.assert_not_awaited()
        m = message("<@77> hello", id=900)
        await self.squad._handle(0, 77, False, m)
        await self.squad._handle(0, 77, False, m)
        m.reply.assert_awaited_once()
        kwargs = m.reply.await_args.kwargs
        self.assertFalse(kwargs["mention_author"])
        self.assertEqual(kwargs["allowed_mentions"].to_dict(), {"parse": []})

    async def test_dm_isolated_and_aliases_in_mentions_only_mode(self):
        channel = Mock(spec=discord.DMChannel)
        channel.id = 222
        for i, name in enumerate(cast.EN):
            m = message(f"{name}, hi" if i else "hi", user=100 + i, guild=None, channel=channel)
            await self.squad._handle(0, 77, False, m)
            m.reply.assert_awaited_once()
            chat = self.squad._voices[i].chat
            chat.assert_awaited_once()
            self.assertEqual(chat.await_args.args[0], (("dm", 0, 222), 100 + i))
        for change in ({"author": NS(bot=True)}, {"webhook_id": 4}, {"content": "  "}):
            m = message("hi", user=202, guild=None, channel=channel, **change)
            await self.squad._handle(0, 77, False, m)
            m.reply.assert_not_awaited()

    async def test_alias_dedicated_and_forget(self):
        for i, name in enumerate(cast.NAMES[1:], 1):
            m = message(f"{name} 在吗", user=i)
            self.squad._dedicated.add(i)
            await self.squad._handle(0, 77, True, m)
            m.reply.assert_not_awaited()
            self.squad._dedicated.clear()
            await self.squad._handle(0, 77, True, m)
            self.squad._voices[i].chat.assert_awaited_once()
            self.assertIn(cast.EN[i], m.reply.await_args.args[0])
        await self.squad._handle(0, 77, True, message("<@77> 清空", user=1))
        for voice in self.squad._voices:
            voice.forget.assert_called_once_with(1)

    async def test_briefs(self):
        with patch.object(service.news, "collect", AsyncMock(return_value=[])) as collect, \
             patch.object(service.digest, "compose", AsyncMock(return_value=("post", []))):
            day = "2026-01-01"
            briefs = await asyncio.gather(*(self.squad._brief(day, "zh") for _ in range(5)))
            self.assertEqual(briefs, ["post"] * 5)
            collect.assert_awaited_once()
            await self.squad._brief(day, "en")
            await self.squad._brief("2026-01-02", "en")
            self.assertEqual(collect.await_count, 3)
        with patch.object(service.news, "collect", AsyncMock(return_value=[])) as collect:
            for _ in range(4):
                await self.squad._brief("2026-01-02", "zh")
            collect.assert_awaited_once()

    async def test_schedule_commands_do_not_go_to_model(self):
        self.squad._morning = NS(command=AsyncMock(return_value="schedule off"))
        m = message("Koko 早报状态")
        await self.squad._handle(0, 77, True, m)
        self.squad._morning.command.assert_awaited_once_with(m, "早报状态")
        self.squad._voices[0].chat.assert_not_awaited()
        self.assertEqual(m.reply.await_args.args[0], "schedule off")

    async def test_private_errors(self):
        m = message("<@77> confidential")
        self.squad._voices[0].chat.side_effect = ValueError("secret")
        await self.squad._handle(0, 77, True, m)
        status = str(self.notify.call_args_list) + str(m.reply.await_args)
        self.assertNotIn("confidential", status)
        self.assertNotIn("secret", status)

    async def test_client_fallback_and_invite(self):
        modes = []

        async def start(client, token):
            modes.append(client.intents.message_content)
            self.assertTrue(client.intents.guilds and client.intents.guild_messages)
            self.assertFalse(client.intents.presences)
            self.assertTrue(client.intents.dm_messages)
            if client.intents.message_content:
                raise discord.PrivilegedIntentsRequired(None)
            client._connection.user = NS(id=settings.APP_IDS[0])
            await client.on_ready()

        with patch.object(discord.Client, "start", start):
            await self.squad.run(("key", "sample", "", "", "", ""))
        self.assertEqual(modes, [True, True, False])
        url = self.notify.call_args.args[2]
        fields = parse_qs(urlsplit(url).query)
        self.assertEqual(fields["guild_id"], [str(settings.GUILD_ID)])
        self.assertEqual(fields["scope"], ["bot"])
        self.assertEqual(fields["disable_guild_select"], ["true"])
        perms = discord.Permissions(int(fields["permissions"][0]))
        self.assertTrue(perms.send_messages_in_threads and perms.send_messages)
        self.assertFalse(perms.administrator or perms.manage_messages)
        self.assertTrue(perms.manage_roles)
        for ident in settings.APP_IDS[1:]:
            other_perms = parse_qs(urlsplit(service._invite(ident)).query)["permissions"][0]
            self.assertFalse(discord.Permissions(int(other_perms)).manage_roles)

    async def test_stop_closes_all_clients(self):
        online = asyncio.Event()
        clients = []

        async def start(client, token):
            clients.append(client)
            if len(clients) == len(cast.NAMES):
                online.set()
            await asyncio.Event().wait()

        with patch.object(discord.Client, "start", start):
            task = asyncio.create_task(self.squad.run(("key", *cast.NAMES)))
            await asyncio.wait_for(online.wait(), 2)
            await self.squad.stop()
            await asyncio.wait_for(task, 2)
        self.assertTrue(all(c.is_closed() for c in clients))


if __name__ == "__main__":
    unittest.main()
