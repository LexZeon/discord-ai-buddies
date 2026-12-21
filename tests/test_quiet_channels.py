"""Offline checks for owner controls. All settings live in a per-test temporary folder."""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

import discord

import quiet_channels
import settings


class ChannelSettings(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(settings, "HOME", self.home))
        self.guild = NS(id=settings.GUILD_ID, owner_id=9001, default_role=object())
        self.owner = NS(id=self.guild.owner_id, bot=False)
        self.test = self.channel(settings.TEST_CHANNEL_ID)
        self.roles = self.channel(settings.ROLES_CHANNEL_ID)
        self.general = self.channel(41)
        self.private = self.channel(42, public=False)
        self.control = quiet_channels.Channels()

    def channel(self, cid, public=True):
        channel = Mock(spec=discord.TextChannel, id=cid, guild=self.guild,
                       type=discord.ChannelType.text)
        channel.permissions_for.return_value = discord.Permissions(view_channel=public,send_messages=True)
        return channel

    def change(self, command, channel, **changes):
        message = NS(**{"guild": self.guild, "author": self.owner, "channel": channel,
                        "webhook_id": None, **changes})
        return self.control.change(message, command)

    def assert_defaults(self, control):
        self.assertTrue(control.enabled(self.test))
        self.assertFalse(control.enabled(self.general))
        self.assertFalse(control.enabled(self.private))
        self.assertFalse(control.enabled(self.roles))

    def test_default_is_test_channel_only_and_status_is_read_only(self):
        self.assert_defaults(self.control)
        self.assertIn("on here", self.change("auto status", self.test))
        self.assertIn("off here", self.change("auto status", self.general))
        self.assertEqual(list(self.home.iterdir()), [])

    def test_reject_nonowners_dms_wrong_guild_and_nontext_channels(self):
        announcement = self.channel(100)
        announcement.type = discord.ChannelType.news
        admin = NS(id=1001, bot=False, guild_permissions=discord.Permissions.all())
        for channel, args in (
            (self.general, {"author": admin}), (self.general, {"guild": None}),
            (self.general, {"guild": NS(id=777, owner_id=self.owner.id)}),
            (announcement, {}), (Mock(spec=discord.Thread, id=102), {}),
        ):
            for command in quiet_channels.COMMANDS:
                with self.subTest(channel=channel.id, command=command):
                    self.assertIn("owner", self.change(command, channel, **args))
                    self.assert_defaults(self.control)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_on_off_persist_without_recording_owner_or_messages(self):
        self.assertIn("DeepSeek", self.change("auto on", self.general))
        self.change("auto off", self.test)
        self.control = quiet_channels.Channels()
        self.assertTrue(self.control.enabled(self.general))
        self.assertFalse(self.control.enabled(self.test))
        self.assertEqual(json.loads(self.control.path.read_text(encoding="utf-8")), {
            "guild": self.guild.id, "public": False, "on": [self.general.id], "off": [self.test.id],
        })
        self.change("auto on", self.test)
        self.assertTrue(quiet_channels.Channels().enabled(self.test))

    def test_public_mode_obeys_visibility_and_explicit_exclusions(self):
        self.change("auto off", self.test)
        self.assertIn("DeepSeek", self.change("auto all", self.general))
        control = quiet_channels.Channels()
        self.assertFalse(control.enabled(self.test))
        self.assertFalse(control.enabled(self.private))
        self.assertTrue(control.enabled(self.general))
        self.general.permissions_for.assert_called_with(self.guild.default_role)
        self.assertFalse(control.enabled(Mock(spec=discord.Thread, id=45)))
        self.general.permissions_for.return_value.view_channel = False
        self.assertFalse(control.enabled(self.general))

    def test_private_room_cannot_enable_background_replies_by_id_or_command(self):
        self.assertIn("private", self.change("auto on", self.private))
        self.assertFalse(self.control.enabled(self.private))
        self.test.permissions_for.return_value.view_channel = False
        self.assertFalse(self.control.enabled(self.test))
        self.change("auto on", self.general)
        self.general.permissions_for.return_value.view_channel = False
        self.assertFalse(quiet_channels.Channels().enabled(self.general))

    def test_role_picker_channel_stays_excluded_even_with_explicit_opt_in(self):
        self.change("auto all", self.general)
        self.assertFalse(self.control.enabled(self.roles))
        self.assertIn("off here", self.change("auto on", self.roles))
        self.assertNotIn(self.roles.id, self.control.include)
        self.assertFalse(self.control.enabled(self.roles))
        self.assertFalse(quiet_channels.Channels().enabled(self.roles))

    def test_read_only_board_is_never_a_quiet_chat(self):
        channel = self.channel(55)
        self.change("auto on", channel)
        channel.permissions_for.return_value.send_messages = False
        self.assertFalse(self.control.enabled(channel))
        self.change("auto all", self.general)
        self.assertFalse(self.control.enabled(channel))
        self.assertIn("read-only", self.change("auto on", channel))
        self.assertFalse(self.control.enabled(channel))

    def test_announcement_and_forum_are_outside_public_text_mode(self):
        self.change("auto all", self.general)
        ch = self.channel(57)
        ch.type = discord.ChannelType.news
        self.assertFalse(self.control.enabled(ch))
        self.assertFalse(self.control.enabled(Mock(spec=discord.ForumChannel,id=58)))
        self.assertFalse(self.control.enabled(Mock(spec=discord.Thread,id=59)))
        self.assertIn("off here", self.change("auto status", self.roles))

    def test_reset_restores_defaults_after_restart(self):
        self.change("auto all", self.general)
        self.change("auto off", self.test)
        self.change("auto on", self.private)
        self.change("auto reset", self.general)
        self.assert_defaults(self.control)
        self.assert_defaults(quiet_channels.Channels())

    def test_wrong_guild_or_invalid_file_preserves_defaults(self):
        for raw in ("{", "null", "{}", json.dumps(
                {"guild": 777, "public": True, "on": [41], "off": [settings.TEST_CHANNEL_ID]})):
            with self.subTest(raw=raw):
                self.control.path.write_text(raw, encoding="utf-8")
                self.assert_defaults(quiet_channels.Channels())

    def test_failed_save_does_not_change_live_or_saved_settings(self):
        self.change("auto reset", self.general)
        with patch.object(quiet_channels.settings.os, "replace", side_effect=OSError()):
            self.assertIn("couldn't save", self.change("auto all", self.general))
        self.assert_defaults(self.control)
        self.assert_defaults(quiet_channels.Channels())


if __name__ == "__main__":
    unittest.main()
