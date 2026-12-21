"""Real gateway events around a chat: previews, deletions, quick messages, resets and lost connections."""
import asyncio
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

import discord

import brain
import profiles
import service
import settings
import visibility
import welcome
import yuki
from test_visibility import Base, ON, person


class Events(Base):
    def setUp(self):
        super().setUp()
        self.squad._channels.enabled = Mock(return_value=True)

    async def gateway(self, steps, index=0):
        """Run steps(client) with the event handlers that the app registers for one account."""
        async def start(client, token):
            client._connection.user = NS(id=settings.APP_IDS[index])
            client.get_guild = Mock(return_value=self.guild)
            self.squad._listeners[index] = client
            await steps(client)
        keep = self.squad._welcome
        with patch.object(discord.Client, "start", start), patch.object(service.morning.Schedule, "run", AsyncMock()), \
                patch.object(service.welcome, "Onboarding", Mock(return_value=keep)):
            await self.squad._serve(index, "offline", True, True)

    def tag(self, text, author, mid, index=0, **changes):
        buddy = NS(id=settings.APP_IDS[index])
        return self.message(f"<@{buddy.id}> {text}", author, mid, mentions=[buddy], **changes)

    def update(self, message, edited=None):
        """Discord sends the whole message again, for a real edit as well as for a link preview."""
        return NS(guild_id=self.guild.id, channel_id=self.channel.id, message_id=message.id, message=message,
                  data={"id": str(message.id), "content": message.content, "edited_timestamp": edited})

    def gone(self, mid):
        return NS(guild_id=self.guild.id, channel_id=self.channel.id, message_id=mid)

    async def during(self, message, event):
        """Let event(client) happen while DeepSeek writes the answer to message."""
        async def steps(client):
            async def write(*a, **kw):
                await event(client)
                return "Here you go."
            self.model.side_effect = write
            await client.on_message(message)
        await self.gateway(steps)
        self.model.assert_awaited()

    async def test_a_link_preview_is_not_an_edit(self):
        m = self.tag("what do you think of https://example.org/paper", person(22, ON), 200)
        await self.during(m, lambda c: c.on_raw_message_edit(self.update(m)))
        m.reply.assert_awaited_once()

    async def test_a_real_edit_or_deletion_still_drops_the_answer(self):
        for uid, kind in ((22, "edit"), (23, "delete"), (24, "bulk")):
            with self.subTest(kind):
                m = self.tag("tell me a story", person(uid, ON), uid * 10)
                async def event(client):
                    if kind == "edit":
                        await client.on_raw_message_edit(self.update(m, "2026-12-21T21:00:00+00:00"))
                    elif kind == "delete":
                        await client.on_raw_message_delete(self.gone(m.id))
                    else:
                        await client.on_raw_bulk_message_delete(NS(**{**vars(self.gone(0)), "message_ids": {m.id}}))
                await self.during(m, event)
                m.reply.assert_not_awaited()

    async def test_an_invisible_members_changes_leave_other_chats_alone(self):
        ghost = self.message("secret", person(30), 201)
        for uid, change in ((22, "delete"), (23, "edit")):
            with self.subTest(change):
                m = self.tag("tell me a story", person(uid, ON), 200 + uid)
                ghost.id = m.id + 500
                async def event(client):
                    await client.on_message(ghost)
                    if change == "delete":
                        await client.on_raw_message_delete(self.gone(ghost.id))
                    else:
                        await client.on_raw_message_edit(self.update(ghost, "2026-12-21T21:00:00+00:00"))
                await self.during(m, event)
                m.reply.assert_awaited_once()
                self.assertEqual(self.squad.follow.active(self.channel.id, uid, 0), 0)
                self.squad._speaker.clear()
                self.squad._interrupted.clear()

    async def test_an_invisible_members_deletion_keeps_the_one_minute_timer(self):
        m = self.message("How could we start a paper discussion?", person(22, ON), 200)
        async def steps(client):
            await client.on_message(m)
            self.assertTrue(self.squad._auto.current(m))
            await client.on_message(self.message("secret", person(30), 201))
            await client.on_raw_message_delete(self.gone(201))
            self.assertTrue(self.squad._auto.current(m))
            await client.on_raw_message_delete(self.gone(200))
            self.assertFalse(self.squad._auto.current(m))
        await self.gateway(steps)

    async def test_a_message_deleted_before_it_arrives_gets_no_answer(self):
        m = self.tag("tell me a story", person(22, ON), 200)
        async def steps(client):
            await client.on_raw_message_delete(self.gone(200))
            await client.on_message(m)
        await self.gateway(steps)
        self.model.assert_not_awaited()

    async def test_quick_private_messages_are_all_answered(self):
        author, release = person(22, ON), asyncio.Event()
        lines = ("hi there", "do you know a good paper", "about owls")
        dms = [self.private(text, author, 300+n) for n, text in enumerate(lines)]
        async def write(*a, **kw):
            await release.wait()
            return "Sure."
        self.model.side_effect = write
        async def steps(client):
            jobs = []
            for m in dms:
                jobs.append(asyncio.create_task(client.on_message(m)))
                await asyncio.sleep(0.05)
            release.set()
            await asyncio.wait_for(asyncio.gather(*jobs), 8)
        await self.gateway(steps)
        sent = [call.args[0] for m in dms for call in m.reply.await_args_list]
        self.assertEqual(sent, ["Sure.", "Sure."])
        self.assertEqual(self.model.await_count, 2)
        self.assertEqual(self.model.await_args.args[0][-1]["content"], "do you know a good paper\nabout owls")

    async def test_the_same_event_twice_gets_one_answer(self):
        for uid, m in ((22, self.tag("hi", person(22, ON), 200)), (23, self.private("hi", person(23, ON), 201))):
            async def steps(client):
                await client.on_message(m)
                await client.on_message(m)
            with self.subTest(uid):
                await self.gateway(steps)
                m.reply.assert_awaited_once()

    async def test_a_quick_second_mention_waits_instead_of_vanishing(self):
        author = person(22, ON)
        first, second = self.tag("hi", author, 200), self.tag("and what about owls?", author, 201)
        async def steps(client):
            await client.on_message(first)
            await client.on_message(second)
        await self.gateway(steps)
        first.reply.assert_awaited_once()
        second.reply.assert_awaited_once()

    async def test_a_full_minute_is_explained_once(self):
        self.squad._recent.extend((time.monotonic(), 900+n) for n in range(30))
        calls = [self.tag("hello", person(uid, ON), 200+uid) for uid in (22, 23)]
        async def steps(client):
            for m in calls:
                await client.on_message(m)
        await self.gateway(steps)
        self.model.assert_not_awaited()
        self.assertEqual([m.reply.await_count for m in calls], [1, 0])
        self.assertIn("minute", calls[0].reply.await_args.args[0])

    async def test_forget_by_reply_is_confirmed(self):
        old = self.message("Hey!", person(settings.APP_IDS[0]), 150)
        old.author.bot = True
        m = self.message("forget", person(22, ON), 200, reference=NS(message_id=150, resolved=old, cached_message=None,
                                                                      channel_id=self.channel.id, guild_id=self.guild.id))
        with patch.object(service, "_replied_buddy", Mock(return_value=0)):
            await self.gateway(lambda c: c.on_message(m))
        m.reply.assert_awaited_once()
        self.assertIn("Memory cleared", m.reply.await_args.args[0])

    async def test_a_reset_never_answers_the_older_question(self):
        author = person(22, ON)
        question, reset = self.tag("tell me a story", author, 200), self.private("forget", author, 201)
        read = self.squad._nearby
        async def slow(message):
            self.squad._recent.clear()
            await self.client.on_message(reset)
            return await read(message)
        async def steps(client):
            self.client = client
            with patch.object(self.squad, "_nearby", slow):
                await client.on_message(question)
        await self.gateway(steps)
        reset.reply.assert_awaited_once()
        question.reply.assert_not_awaited()

    async def test_one_members_reset_keeps_everybody_elses_context(self):
        asker, other, left = person(22, ON), person(23, ON), person(24, ON)
        koko = person(settings.APP_IDS[0])
        koko.bot = True
        def reply(text, mid, to):
            return self.message(text, koko, mid, reference=NS(message_id=to.id, resolved=to))
        a, b = self.message("I lost my keys", left, 100), self.message("Owls are neat", other, 102)
        self.rows = [reply("Yes they are", 103, b), b, reply("Check your coat", 101, a), a]
        for m in (a, b):
            self.squad._sight.admit(m)
        self.squad._withdraw(left.id, 104)
        now = self.message("What did we say?", asker, 105)
        rows = await self.squad._nearby(now)
        self.assertEqual([r["text"] for r in rows], ["Owls are neat", "Yes they are"])
        # The member's own reset also drops an answer whose question can no longer be checked.
        self.rows = [self.message("Check your coat", koko, 101, reference=NS(message_id=99, resolved=None))]
        self.assertEqual(await self.squad._nearby(now), [])


class Storage(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings, "HOME", Path(home)))
        self.enterContext(patch.object(settings, "VAULT", Path(home)/"keys.secret"))

    def test_an_unreadable_profile_can_still_be_deleted(self):
        store = profiles.Store()
        store.manage(22, "on")
        store._path(22).write_bytes(b"")
        with self.assertRaises((OSError, ValueError)):
            store.manage(22, "view")
        self.assertIn("deleted", store.manage(22, "delete"))
        self.assertFalse(store.read(22).enabled)
        self.assertIn("**off**", store.manage(22, "view"))

    def test_every_settings_file_reaches_the_disk_before_it_replaces_the_old_one(self):
        order = []
        sync, swap = os.fsync, os.replace
        def replace(a, b):
            order.append(Path(b).name)
            swap(a, b)
        writes = (lambda: settings.atomic_write(settings.VAULT, b"sealed"), lambda: welcome._write({}), lambda: visibility._write({}),
                  lambda: profiles.Store().manage(22, "on"), lambda: yuki.Preferences().set_allowed(22, False),
                  lambda: visibility.Sight(Mock()).save(), lambda: visibility.Sight(Mock())._save_asked())
        for write in writes:
            order.clear()
            with patch("os.fsync", side_effect=lambda fd: order.append("sync") or sync(fd)), patch("os.replace", replace):
                write()
            self.assertEqual(len(order), 2, order)
            self.assertEqual(order[0], "sync")
        self.assertFalse([p for p in settings.HOME.rglob("tmp*")])

    def test_a_failed_write_keeps_the_old_file_and_leaves_nothing_behind(self):
        yuki.Preferences().set_allowed(22, False)
        with patch("os.replace", side_effect=PermissionError()):
            self.assertFalse(yuki.Preferences().set_allowed(33, False))
        self.assertEqual(yuki.Preferences().disabled, {22})
        self.assertEqual([p.name for p in settings.HOME.iterdir()], ["yuki-opt-outs.json"])


class Words(unittest.TestCase):
    def test_ordinary_hyphenated_words_are_not_keys(self):
        for text in ("Compare task-oriented-dialogue-systems with chatbots", "Is risk-sensitive-reinforcement-learning hard?"):
            self.assertEqual(brain.sanitize(text), text)
        self.assertTrue(profiles.safe("I like task-based games"))
        for text in ("my key is sk-" + "a1b2" * 6, "key=sk-" + "a1b2" * 6, "密钥sk-" + "a1b2" * 6):
            self.assertIn("[redacted]", brain.sanitize(text))
        self.assertFalse(profiles.safe("sk-abc"))

    def test_javascript_names_are_not_web_addresses(self):
        self.assertTrue(profiles.safe("I really like Node.js for tiny robots"))
        for text in ("I like example.com", "I like node.js.org", "I like evil.jsx"):
            self.assertFalse(profiles.safe(text), text)


class Connection(unittest.IsolatedAsyncioTestCase):
    async def test_an_unknown_failure_is_retried_but_a_revoked_token_is_not(self):
        closed = discord.ConnectionClosed(NS(close_code=4004), shard_id=None, code=4004)
        for failures, tries in (([RuntimeError("odd"), None], 2), ([closed, None], 1)):
            with self.subTest(tries=tries):
                squad = service.Squad(Mock())
                squad._serve = AsyncMock(side_effect=failures)
                with patch.object(service.asyncio, "sleep", AsyncMock()):
                    await squad._connect(1, "offline")
                self.assertEqual(squad._serve.await_count, tries)
                await squad._auto.close()


if __name__ == "__main__":
    unittest.main()
