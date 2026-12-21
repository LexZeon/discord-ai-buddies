import asyncio
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, AsyncMock

import discord
import settings
import role_panel


class PanelTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.card = NS(id=99, author=NS(id=settings.APP_IDS[0]),
                       components=[NS(children=[NS(custom_id=role_panel.BUTTON_ID)])])
        self.messages = []
        async def history(**kwargs):
            for message in self.messages:
                yield message
        self.channel = NS(id=settings.ROLES_CHANNEL_ID, guild=NS(id=settings.GUILD_ID),
                          history=history, send=AsyncMock(return_value=self.card))
        self.client = NS(user=self.card.author, get_channel=Mock(return_value=self.channel),add_view=Mock())
        self.welcome = NS(client=self.client,ready=Mock(return_value=True),open_private=AsyncMock())
        self.entry = role_panel.Entry(self.welcome)

    async def test_single_persistent_entry(self):
        self.assertTrue(self.entry.is_persistent())
        self.assertEqual(await asyncio.gather(self.entry.ensure(), self.entry.ensure()), [True, True])
        self.channel.send.assert_awaited_once()
        self.assertEqual(self.channel.send.await_args.kwargs["allowed_mentions"].to_dict(), {"parse":[]})
        self.messages.append(self.card)
        another = role_panel.Entry(self.welcome)
        self.assertTrue(await another.ensure())
        self.assertEqual(another.mid,self.card.id)
        self.channel.send.assert_awaited_once()

    async def test_no_post_to_other_channels_or_wrong_bot(self):
        self.channel.id = settings.TEST_CHANNEL_ID
        self.assertFalse(await self.entry.ensure())
        self.channel.id = settings.ROLES_CHANNEL_ID
        self.client.user = NS(id=settings.APP_IDS[1])
        self.assertFalse(await self.entry.ensure())
        self.channel.send.assert_not_awaited()

    async def test_actual_button_defers_privately(self):
        await self.entry.ensure()
        interaction=NS(guild_id=settings.GUILD_ID,channel_id=settings.ROLES_CHANNEL_ID,
                       message=self.card,response=AsyncMock())
        await self.entry.launch.callback(interaction)
        interaction.response.defer.assert_awaited_once_with(ephemeral=True,thinking=True)
        self.welcome.open_private.assert_awaited_once_with(interaction)
        interaction.channel_id = settings.TEST_CHANNEL_ID
        await self.entry.launch.callback(interaction)
        self.welcome.open_private.assert_awaited_once()
        self.assertTrue(interaction.response.send_message.await_args.kwargs["ephemeral"])
