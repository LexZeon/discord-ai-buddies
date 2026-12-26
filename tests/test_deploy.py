"""Release configuration, permission, deployment and lifecycle regressions (offline)."""
import asyncio
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import parse_qs, urlsplit

import discord

import brain
import cast
import cli
from language import Language
import nearby
import quiet_channels
import runtime
import service
import settings
import welcome


def sample(*indices):
    result = {"GUILD_ID": str(10**17 + 81), "DEEPSEEK_API_KEY": "sk-" + "d" * 25}
    for i in indices or (0,):
        result[settings.NAMES[i+1]] = "sample-" + str(i) * 22
    return result


class PrivateSetup:
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        for name in (*settings.IDS, "BASE", "VAULT", "HOME", "APP_IDS"):
            self.enterContext(patch.object(settings, name, getattr(settings, name)))
        settings.BASE = self.base
        settings.VAULT = self.base / "config.secret"
        self.enterContext(patch.dict(os.environ, {}))
        for key in list(os.environ):
            if key.startswith("BUDDIES_"):
                del os.environ[key]


class Configuration(PrivateSetup, unittest.TestCase):
    def test_minimum_scope(self):
        values = settings.configure(sample(5))
        self.assertEqual(len(values), 7)
        self.assertFalse(any(values[1:-1]))
        self.assertTrue(values[-1])
        self.assertEqual(settings.APP_IDS, settings.UNBOUND)
        self.assertEqual((settings.GENERAL_CHANNEL_ID, settings.ROLES_CHANNEL_ID, settings.TEST_CHANNEL_ID),
                         (0, 0, 0))
        self.assertFalse(quiet_channels.Channels().include)
        self.assertFalse(welcome.PROVISIONED)
        self.assertFalse(welcome._can_manage(Mock()))
        self.assertFalse(settings.VAULT.exists())

    def test_bot_identity_is_authenticated_and_unique(self):
        settings.configure(sample(0, 5))
        self.assertFalse(settings.bind(1, -1))
        self.assertFalse(settings.bind(1, True))
        self.assertTrue(settings.bind(5, 99))
        self.assertTrue(settings.bind(5, 99))
        self.assertFalse(settings.bind(0, 99))
        self.assertFalse(settings.bind(5, 88))
        self.assertTrue(settings.bind(0, 77))
        self.assertEqual(nearby._buddy_names(), {"99": "Yuki", "77": "Koko"})

    def test_invites_and_scope(self):
        data = sample(0, 1)
        settings.configure(data)
        settings.bind(0, 712)
        def permissions(uid):
            parsed = parse_qs(urlsplit(service._invite(uid)).query)
            self.assertEqual(parsed["guild_id"], [data["GUILD_ID"]])
            self.assertEqual(parsed["disable_guild_select"], ["true"])
            return discord.Permissions(int(parsed["permissions"][0]))
        regular = permissions(712)
        self.assertTrue(regular.send_messages and regular.read_message_history)
        self.assertFalse(regular.manage_roles or regular.administrator or regular.manage_messages)
        settings.ROLES_CHANNEL_ID = 876
        self.assertTrue(permissions(712).manage_roles)
        self.assertTrue(permissions(712).add_reactions)
        self.assertFalse(permissions(713).manage_roles)

    def test_validate_rejects_wrong_scope_missing_or_swapped_credentials(self):
        data = sample(0)
        for change in ({"GUILD_ID": ""}, {"GUILD_ID": "0"}, {"GUILD_ID": str(2**65)},
                       {"GUILD_ID": "０" * 18}, {"GENERAL_CHANNEL_ID": "abc"},
                       {"DEEPSEEK_API_KEY": ""}, {"DEEPSEEK_API_KEY": data["KOKO_TOKEN"]},
                       {"KOKO_TOKEN": data["DEEPSEEK_API_KEY"]}, {"KOKO_TOKEN": ""},
                       {"KOKO_TOKEN": "line\nbreak"+"x"*18}, {"NIKO_TOKEN": data["KOKO_TOKEN"]},
                       {"ROLES_CHANNEL_ID": str(10**16), "TEST_CHANNEL_ID": str(10**16)}):
            with self.subTest(key=next(iter(change))), self.assertRaises(settings.ConfigError):
                settings.validate(data | change)
        with self.assertRaises(settings.ConfigError):
            settings.validate(sample(2) | {"ROLES_CHANNEL_ID": str(10**16)})

    def test_vault_roundtrip_does_not_persist_environment(self):
        local = sample()
        os.environ["BUDDIES_YUKI_TOKEN"] = "fake-" + "y" * 30
        settings.save_config(local)
        self.assertEqual(settings.saved(), local)
        self.assertTrue(settings.read()["YUKI_TOKEN"])
        self.assertNotIn(b"fake-", settings.VAULT.read_bytes())
        self.assertNotIn(local["KOKO_TOKEN"].encode(), settings.VAULT.read_bytes())
        os.environ["BUDDIES_KOKO_TOKEN"] = ""
        self.assertFalse(settings.load()[1])
        self.assertTrue(settings.saved()["KOKO_TOKEN"])
        corrupt = settings.VAULT.read_bytes()[:20]
        settings.VAULT.write_bytes(corrupt)
        with self.assertRaises(settings.ConfigError):
            settings.read()
        self.assertEqual(settings.VAULT.read_bytes(), corrupt)

    def test_isolation_across_servers(self):
        settings.configure(sample())
        first = settings.HOME
        (first / "settings-test").write_text("opaque")
        settings.configure(sample() | {"GUILD_ID": str(10**18 + 63)})
        self.assertNotEqual(settings.HOME, first)
        self.assertFalse((settings.HOME / "settings-test").exists())

    def test_local_secrets_cannot_be_saved_in_checkout(self):
        with self.assertRaises(settings.ConfigError):
            settings.private_dir(settings.ASSETS.parent / "private-state")
        with self.assertRaises(settings.ConfigError):
            settings.atomic_write(settings.ASSETS / "private-state", b"fixture")

    def test_switch_language_and_localized_errors(self):
        lang = Language("en")
        self.assertEqual(lang.status("在线 · 名字、@、私信"), "Online · Names, @, DM")
        lang.switch("zh")
        self.assertEqual(Language().code, "zh")
        self.assertIn("密钥", lang.error(settings.ConfigError("Check DEEPSEEK_API_KEY.")))
        self.assertTrue(all(lang.status(err) != err for err in brain.CHAT_ERRORS.values()))
        lang.switch("en")
        self.assertEqual(Language().code, "en")

    def test_no_secrets_in_doctor_exit_or_output(self):
        output = io.StringIO()
        with redirect_stdout(output), patch("cli.setup", side_effect=AssertionError):
            self.assertEqual(cli.main(["--doctor", "--lang", "zh"]), 2)
            for k, v in sample(0, 1, 5).items():
                os.environ["BUDDIES_" + k] = v
            self.assertEqual(cli.main(["--doctor", "--no-input", "--lang", "en"]), 0)
        for value in sample(0, 1, 5).values():
            self.assertNotIn(value, output.getvalue())
        self.assertIn("Koko, Rika, Yuki", output.getvalue())
        self.assertFalse(settings.VAULT.exists())


class Health(PrivateSetup, unittest.TestCase):
    def test_lock_prevents_duplicates_and_stop_is_scoped(self):
        self.assertFalse(runtime.running(self.base))
        with runtime.Lock(self.base):
            self.assertTrue(runtime.running(self.base))
            with self.assertRaises(runtime.Busy), runtime.Lock(self.base):
                self.fail("duplicate lock")
            health = runtime.Runtime([0], "serve")
            health.tick()
            self.assertFalse(runtime.request_stop(self.base, "older-session"))
            self.assertTrue(runtime.request_stop(self.base, health.session))
            self.assertTrue(health.tick(force=True))
            self.assertFalse(health.tick(force=True))
        self.assertFalse(runtime.running(self.base))

    def test_connection_status_needs_model_and_each_bot(self):
        health = runtime.Runtime([0, 4], "serve")
        health.notify(0, "在线 · 名字、@、私信")
        health.notify(4, "在线 · @ 和私信")
        health.tick()
        self.assertFalse(runtime.ready(runtime.snapshot(self.base)))
        health.model = "ready"
        health.tick(force=True)
        report = runtime.snapshot(self.base)
        self.assertTrue(runtime.ready(report))
        self.assertIn("Message Content", runtime.describe(report, Language("en")))
        self.assertIn("仅支持", runtime.describe(report, Language("zh")))
        health.model_state("no credit")  # The accounts stay online, but nobody gets an answer.
        health.tick()
        report = runtime.snapshot(self.base)
        self.assertFalse(runtime.ready(report))
        self.assertEqual(report["model"], "ready")  # A server update looks here. No credit must not undo it.
        self.assertIn("out of credit", runtime.describe(report, Language("en")))
        self.assertIn("余额不足", runtime.describe(report, Language("zh")))
        health.model_state("ready")
        health.tick()
        self.assertTrue(runtime.ready(runtime.snapshot(self.base)))
        health.notify(0, "extra context should not be stored")
        health.notify(4, "正在重新连接…")
        health.tick()
        self.assertNotIn("extra context", (self.base / "status.json").read_text())
        self.assertFalse(runtime.ready(runtime.snapshot(self.base)))
        with patch("runtime.time.time", return_value=time.time() + 90):
            self.assertFalse(runtime.snapshot(self.base))

    def test_reject_non_discord_invites(self):
        for url in ("https://other.example/oauth2/authorize", "https://discord.com.bad.example/api/oauth2/authorize",
                    "https://discord.com@evil.example/oauth2/authorize", "https://discord.com/settings", "javascript:alert()"):
            self.assertFalse(runtime.safe_link(url))
        self.assertTrue(runtime.safe_link(service._invite(934)))

    def test_no_second_start(self):
        with runtime.Lock(self.base), patch("cli.subprocess.Popen", side_effect=AssertionError), redirect_stdout(io.StringIO()):
            health = runtime.Runtime([0], "serve")
            health.model = "ready"
            health.notify(0, "在线 · 名字、@、私信")
            health.tick()
            self.assertEqual(cli.main(["--start", "--no-input"]), 0)


class Gateway(PrivateSetup, unittest.IsolatedAsyncioTestCase):
    async def test_gateway_can_bind_a_new_account_without_creating_roles(self):
        values = settings.configure(sample())
        notify = Mock()
        squad = service.Squad(notify)
        squad._has_key = True
        guild = NS(id=settings.GUILD_ID)
        self.enterContext(patch.object(welcome.Onboarding, "prepare", side_effect=AssertionError))

        async def start(client, token):
            self.assertFalse(client.intents.members or client.intents.guild_reactions)
            self.assertTrue(client.intents.message_content)
            client._connection.user = NS(id=7788)
            client.get_guild = lambda uid: guild if uid == guild.id else None
            await client.on_ready()
            self.assertEqual(settings.APP_IDS[0], 7788)
            self.assertIn(0, squad._dedicated)
            self.assertIn("在线", notify.call_args.args[1])
            self.assertIn("disabled", await squad._roles(Mock(), "setup roles", False))
            await client.on_disconnect()
            self.assertFalse(squad._listeners)
            await client.on_resumed()
            self.assertIn(0, squad._listeners)

        with patch.object(discord.Client, "start", start):
            await squad._serve(0, values[1], True, False)

    async def test_server_absent_is_invite_not_online(self):
        values = settings.configure(sample(3))
        health = runtime.Runtime([3], "serve")
        squad = service.Squad(health.notify)

        async def start(client, token):
            client._connection.user = NS(id=3939)
            await client.on_ready()

        with patch.object(discord.Client, "start", start):
            await squad._serve(3, values[4], True, False)
        self.assertFalse(squad._dedicated)
        self.assertEqual(health.bots["Zeno"]["state"], "invite")
        self.assertTrue(runtime.safe_link(health.bots["Zeno"]["link"]))

    async def test_model_preflight_never_generates_a_message(self):
        with patch.object(brain.DeepSeek, "complete", side_effect=AssertionError):
            with patch.object(brain.DeepSeek, "check", AsyncMock(return_value=[brain.MODEL])):
                self.assertTrue(await brain.model_available("offline"))
            with patch.object(brain.DeepSeek, "check", AsyncMock(return_value=["other"])):
                self.assertFalse(await brain.model_available("offline"))
            with patch.object(brain.DeepSeek, "check", AsyncMock(side_effect=TimeoutError)):
                self.assertFalse(await brain.model_available("offline"))

    async def test_no_gateway_after_model_failure(self):
        health = runtime.Runtime([0], "serve")
        with patch.object(brain, "model_available", AsyncMock(return_value=False)), \
                patch.object(service.Squad, "run", side_effect=AssertionError):
            self.assertEqual(await cli.serve(sample(), health, Language("en"), foreground=False), 1)
            self.assertEqual(health.model, "failed")
