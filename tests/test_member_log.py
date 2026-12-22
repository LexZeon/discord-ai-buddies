"""Newcomers at the door, and the owner's private log. No API connections or real Discord sends."""
import asyncio
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

import discord

import member_log
import greetings
import name_call
import service
import settings

UID = 3456
OWNER = 77


def flags(done):
    return NS(completed_onboarding=done)


class Doors(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.enterContext(patch.object(settings, "HOME", Path(home.name)))
        self.enterContext(patch.object(greetings, "sleep", AsyncMock()))
        self.squad = service.Squad(Mock())
        self.squad._has_key = False
        self.addAsyncCleanup(self.squad._auto.close)
        self.questions = NS(enabled=True, prompts=[NS(in_onboarding=True)])
        self.done = False
        self.here = True
        self.guild = NS(id=settings.GUILD_ID, owner_id=OWNER, default_role=object(), me=NS(id=settings.APP_IDS[2]),
                        onboarding=AsyncMock(side_effect=lambda: self.questions),
                        fetch_member=AsyncMock(side_effect=self.fetch))
        self.channel = Mock(spec=discord.TextChannel, id=settings.GENERAL_CHANNEL_ID,
                            type=discord.ChannelType.text, guild=self.guild, send=AsyncMock())
        self.channel.permissions_for.return_value = discord.Permissions(
            view_channel=True, send_messages=True, read_message_history=True)
        self.greet = self.squad._greeter
        self.greet.clients[2] = NS(user=NS(id=settings.APP_IDS[2]), is_ready=Mock(return_value=True),
                                   get_channel=Mock(return_value=self.channel))
        self.koko = None

    def member(self, uid=UID, **more):
        return NS(**dict(dict(id=uid, bot=False, guild=self.guild, pending=False, flags=flags(self.done),
                              joined_at=discord.utils.utcnow(), roles=[]), **more))

    async def fetch(self, uid):
        if not self.here:
            raise discord.NotFound(NS(status=404, reason=""), "gone")
        return self.member(uid)

    def notice(self, uid=UID, **more):
        return NS(id=12345, guild=self.guild, channel=self.channel, author=self.member(uid, **more),
                  webhook_id=None, type=discord.MessageType.new_member, created_at=discord.utils.utcnow(),
                  content="")

    async def online(self, work):
        """Run `work(client)` while Koko's real event handlers are registered."""
        async def start(client, token):
            client._connection.user = NS(id=settings.APP_IDS[0])
            client.get_guild = Mock(return_value=self.guild)
            self.squad._welcome.ready = Mock(return_value=True)
            self.squad._welcome.send = AsyncMock(return_value=True)
            self.koko = client
            await work(client)

        with patch.object(discord.Client, "start", start):
            await asyncio.wait_for(self.squad._serve(0, "offline", True, True), 10)

    async def until(self, test):
        for _ in range(300):
            if test():
                return
            await asyncio.sleep(0.01)
        self.fail("Timed out")

    def rows(self):
        return json.loads((settings.HOME/"member-log.json").read_text("utf-8"))["rows"]

    async def test_no_welcome_before_the_questions_are_answered(self):
        async def work(client):
            joining = asyncio.create_task(client.on_member_join(self.member()))
            await self.until(lambda: self.greet.at_door(UID))
            await asyncio.sleep(0.05)
            self.channel.send.assert_not_awaited()
            self.squad._welcome.send.assert_not_awaited()
            self.assertIsNone(self.rows()[0]["ok"])
            self.done = True
            self.greet._doors[UID].knock.set()  # Stands in for the next check.
            await joining
            self.channel.send.assert_awaited_once()
            (inside,), extra = self.squad._welcome.send.await_args
            self.assertTrue(inside.flags.completed_onboarding)  # Koko's form gets the fresh member.
            self.assertEqual(extra, {"joining": True})
            self.assertIsNotNone(self.rows()[0]["ok"])
            self.assertFalse(self.greet._doors)
        await self.online(work)

    async def test_the_check_repeats_by_itself(self):
        async def fetch(uid):
            self.done = self.guild.fetch_member.await_count >= 3
            if self.guild.fetch_member.await_count == 2:
                raise OSError()  # One failed lookup must not end the wait.
            return self.member(uid)
        self.guild.fetch_member.side_effect = fetch

        async def work(client):
            with patch.object(greetings.Greeter, "PACE", 0.01):
                await client.on_member_join(self.member())
            self.channel.send.assert_awaited_once()
        await self.online(work)
        self.assertGreaterEqual(self.guild.fetch_member.await_count, 3)

    async def test_leaving_at_the_questions_means_no_welcome(self):
        async def work(client):
            joining = asyncio.create_task(client.on_member_join(self.member()))
            await self.until(lambda: self.greet.at_door(UID))
            self.here = False
            await client.on_raw_member_remove(NS(guild_id=settings.GUILD_ID, user=NS(id=UID, bot=False)))
            await joining
            self.channel.send.assert_not_awaited()
            self.squad._welcome.send.assert_not_awaited()
            row, = self.rows()
            self.assertIsNone(row["ok"])
            self.assertIsNotNone(row["out"])
            self.assertFalse(row["late"])
            # They change their mind a minute later and finish this time.
            self.here = self.done = True
            await client.on_member_join(self.member(joined_at=discord.utils.utcnow()))
            self.channel.send.assert_awaited_once()
            self.assertEqual(len(self.rows()), 2)
        await self.online(work)

    async def test_leaving_right_before_the_greeting_stops_it(self):
        async def work(client):
            async def leave(_):
                await client.on_raw_member_remove(NS(guild_id=settings.GUILD_ID, user=NS(id=UID, bot=False)))
            self.done = True
            with patch.object(greetings, "sleep", side_effect=leave):
                await client.on_member_join(self.member())
            self.channel.send.assert_not_awaited()
        await self.online(work)

    async def test_servers_without_questions_greet_at_once(self):
        for setup in (NS(enabled=False, prompts=[NS(in_onboarding=True)]),
                      NS(enabled=True, prompts=[NS(in_onboarding=False)]), NS(enabled=True, prompts=[])):
            self.questions = setup
            self.greet._asks_until = 0
            self.greet._joins.clear()
            self.greet._sent.clear()
            self.channel.send.reset_mock()

            async def work(client):
                await client.on_member_join(self.member())
            await self.online(work)
            self.channel.send.assert_awaited_once()
        self.guild.fetch_member.assert_not_awaited()

    async def test_unaccepted_rules_also_wait(self):
        self.questions = NS(enabled=False, prompts=[])
        self.assertFalse(greetings._inside(self.member(pending=True), False))
        self.assertTrue(greetings._inside(self.member(), False))
        self.assertFalse(greetings._inside(self.member(), True))
        self.assertFalse(greetings._inside(NS(id=1), True))
        self.assertTrue(greetings._inside(self.member(flags=flags(True)), True))

    async def test_failed_check_keeps_the_last_known_answer(self):
        self.assertTrue(await self.greet._questions(self.guild))
        self.guild.onboarding.side_effect = OSError()
        self.greet._asks_until = 0
        self.assertTrue(await self.greet._questions(self.guild))
        await self.greet._questions(self.guild)
        self.assertEqual(self.guild.onboarding.await_count, 2)  # Not asked again right away.

    async def test_speaking_proves_they_are_inside(self):
        async def work(client):
            joining = asyncio.create_task(client.on_member_join(self.member()))
            await self.until(lambda: self.greet.at_door(UID))
            self.greet.spoke(999)
            await asyncio.sleep(0.02)
            self.assertFalse(joining.done())
            post = NS(id=5, guild=self.guild, channel=self.channel, author=self.member(), webhook_id=None,
                      type=discord.MessageType.default, content="hello all", mentions=[], reference=None)
            with patch.object(service, "_can_reply", return_value=False):
                await self.squad._handle(3, settings.APP_IDS[3], True, post)
            await joining
            self.channel.send.assert_awaited_once()
        await self.online(work)

    async def test_join_notice_never_greets_someone_still_at_the_door(self):
        async def work(client):
            self.greet.clients[0] = NS(user=NS(id=settings.APP_IDS[0]), is_ready=Mock(return_value=False))
            self.greet.watching = True
            await self.greet.notice(self.notice())  # Arrived before Koko's own join event.
            self.channel.send.assert_not_awaited()
            joining = asyncio.create_task(client.on_member_join(self.member()))
            await self.until(lambda: self.greet.at_door(UID))
            await self.greet.notice(self.notice())
            await asyncio.sleep(0.02)
            self.channel.send.assert_not_awaited()
            self.done = True
            self.greet._doors[UID].knock.set()
            await joining
            self.channel.send.assert_awaited_once()
            self.assertEqual(self.channel.send.await_args.kwargs["reference"].message_id, 12345)
        await self.online(work)

    async def test_notice_still_works_when_koko_is_away_or_they_are_done(self):
        self.greet.watching = True  # Koko isn't connected, so nobody else would greet them.
        await self.greet.notice(self.notice())
        self.channel.send.assert_awaited_once()
        self.greet.clients[0] = NS(user=NS(id=settings.APP_IDS[0]), is_ready=Mock(return_value=False))
        await self.greet.notice(self.notice(uid=9, flags=flags(True)))
        self.assertEqual(self.channel.send.await_count, 2)

    async def test_gives_up_after_a_day_and_when_the_connection_is_replaced(self):
        door = self.greet.open(UID, lambda: True)
        self.assertIsNone(await self.greet.wait(door, self.member(), time.time() - 90000))
        alive = [True]
        door = self.greet.open(UID, lambda: alive[0])
        waiting = asyncio.create_task(self.greet.wait(door, self.member(), time.time()))
        await asyncio.sleep(0.02)
        alive[0] = False
        self.assertFalse(self.greet.at_door(UID))
        door.knock.set()
        self.assertIsNone(await asyncio.wait_for(waiting, 1))
        self.guild.fetch_member.assert_not_awaited()

    async def test_restart_continues_waiting_and_notices_who_left(self):
        now = time.time()
        log = self.squad._member_log
        log.joined(UID, now - 60)       # Still answering.
        log.joined(11, now - 200000)    # Gave up on the questions long ago, still here.
        log.joined(12, now - 60)
        log.entered(12, now - 50)       # Already welcomed.
        log.joined(13, now - 60)        # Left while Koko was offline.
        log.joined(14, now - 90)
        log.left(14, now - 80)

        async def fetch(uid):
            if uid == 13:
                raise discord.NotFound(NS(status=404, reason=""), "gone")
            return self.member(uid)
        self.guild.fetch_member.side_effect = fetch
        self.done = True

        async def work(client):
            self.squad._panel.ensure = self.squad._boards.ensure = AsyncMock(return_value=True)
            self.squad._sight.ready = Mock(return_value=True)
            await client.on_ready()
            self.greet.clients.pop(0)
            await self.until(lambda: self.channel.send.await_count and not self.squad._handlers)
            self.channel.send.assert_awaited_once()
            self.assertIn(f"<@{UID}>", self.channel.send.await_args.args[0])
            self.assertEqual([call.args[0] for call in self.guild.fetch_member.await_args_list],
                             [UID, 11, 12, 13])
        await self.online(work)
        left = {r["id"]: r for r in self.rows()}
        self.assertTrue(left[13]["late"])
        self.assertIsNone(left[12]["out"])
        self.assertIsNone(left[11]["ok"])

    async def test_other_servers_and_bots_are_not_logged(self):
        async def work(client):
            await client.on_member_join(self.member(bot=True))
            await client.on_member_join(self.member(guild=NS(id=1)))
            await client.on_raw_member_remove(NS(guild_id=1, user=NS(id=UID, bot=False)))
            await client.on_raw_member_remove(NS(guild_id=settings.GUILD_ID, user=NS(id=UID, bot=True)))
        await self.online(work)
        self.assertFalse(self.squad._member_log.rows)

    async def test_nothing_is_kept_without_a_welcome_or_roles_channel(self):
        self.done = True

        async def work(client):
            with patch.object(settings, "GENERAL_CHANNEL_ID", 0), patch.object(settings, "ROLES_CHANNEL_ID", 0):
                await client.on_member_join(self.member())
                await client.on_raw_member_remove(NS(guild_id=settings.GUILD_ID, user=NS(id=UID, bot=False)))
        await self.online(work)
        self.assertFalse(self.squad._member_log.rows)

    async def test_a_full_disk_does_not_block_the_welcome(self):
        self.done = True

        async def work(client):
            with patch.object(settings, "replace", side_effect=OSError()):
                await client.on_member_join(self.member())
            self.channel.send.assert_awaited_once()
        await self.online(work)
        self.assertTrue(any("进出记录" in str(call) for call in self.squad.notify.call_args_list))

    def ask(self, user, dm=True):
        channel = Mock(spec=discord.DMChannel, id=501) if dm else self.channel
        author = NS(id=user, bot=False, display_name="someone", name="someone", roles=[], guild=None)
        return NS(id=900 + 2*user + dm, guild=None if dm else self.guild, channel=channel, author=author,
                  webhook_id=None, type=discord.MessageType.default, content="Koko member log", mentions=[],
                  reference=None, created_at=discord.utils.utcnow(), attachments=[], stickers=[],
                  reply=AsyncMock())

    async def test_only_the_owner_gets_the_log_and_only_by_dm(self):
        self.squad._dedicated = {0}
        self.squad._voices = [Mock(history={}, inflight={}) for _ in range(6)]
        self.squad._answer = AsyncMock(return_value="just chatting")
        self.squad._member_log.joined(UID, time.time())
        self.enterContext(patch.object(service, "_can_reply", return_value=True))
        self.enterContext(patch.object(self.squad._sight, "admit", return_value=True))
        self.enterContext(patch.object(self.squad._sight, "sees", return_value=True))

        async def work(client):
            client.fetch_user = AsyncMock(return_value=NS(name="griefer"))
            answers = []
            for post in (self.ask(OWNER), self.ask(OWNER, dm=False), self.ask(5)):
                await self.squad._handle(0, settings.APP_IDS[0], True, post)
                sent = [*post.reply.await_args_list, *post.channel.send.await_args_list]
                answers.append(str(sent[-1]) if sent else "")
            self.assertIn("**griefer** joined", answers[0])
            self.assertIn("only for you", answers[1])
            self.assertNotIn("griefer", answers[1] + answers[2])
            client.fetch_user.assert_awaited_once()
        await self.online(work)
        for call in self.squad._answer.await_args_list:
            self.assertNotIn(OWNER, call.args[1])  # Neither owner request went to the model.

    async def test_only_the_owner_gets_past_the_visibility_gate_for_the_log(self):
        async def work(client):
            mine, theirs = self.ask(OWNER), self.ask(5)
            for text in member_log.COMMANDS:
                self.assertTrue(self.squad._asks_log(OWNER, text))
                self.assertFalse(self.squad._asks_log(5, text))
            self.assertTrue(self.squad._private_control(0, settings.APP_IDS[0], mine))
            self.assertFalse(self.squad._private_control(0, settings.APP_IDS[0], theirs))
            self.assertFalse(self.squad._private_control(1, settings.APP_IDS[1], mine))  # Koko only.
        await self.online(work)
        self.assertTrue(name_call.local("Koko member log", (0, "member log")))


class LogFile(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.enterContext(patch.object(settings, "HOME", Path(home.name)))
        self.now = time.time()

    async def test_survives_a_restart_and_holds_only_ids_and_times(self):
        log = member_log.Log()
        log.joined(1, self.now - 50)
        log.entered(1, self.now - 40)
        log.left(1, self.now - 30)
        self.assertEqual(member_log.Log().rows, log.rows)
        data = json.loads(log.path.read_text("utf-8"))
        self.assertEqual(set(data), {"guild", "rows"})
        self.assertEqual(set(data["rows"][0]), {"id", "in", "ok", "out", "late"})
        with patch.object(settings, "GUILD_ID", 1):
            self.assertEqual(member_log.Log().rows, [])
        log.path.write_text("{broken", encoding="utf-8")
        self.assertEqual(member_log.Log().rows, [])

    async def test_repeated_and_missed_events(self):
        log = member_log.Log()
        log.joined(1, self.now - 100)
        log.joined(1, self.now - 100)
        self.assertEqual(len(log.rows), 1)
        log.joined(1, self.now - 10)  # The leave in between was never seen.
        self.assertEqual([(r["out"], r["late"]) for r in log.rows], [(self.now - 10, True), (None, False)])
        log.left(1, self.now)
        log.left(1, self.now + 1)
        self.assertEqual(len(log.rows), 2)
        log.left(2, self.now)  # Joined before the log started, or while Koko was offline.
        self.assertIsNone(log.rows[-1]["in"])
        self.assertEqual(log.staying(), [])

    async def test_old_rows_expire(self):
        log = member_log.Log()
        log.joined(1, self.now - member_log.KEEP - 10)
        self.assertEqual(log.rows, [])
        with patch.object(member_log, "MOST", 3):
            for uid in range(5):
                log.joined(uid, self.now)
        self.assertEqual([r["id"] for r in log.rows], [2, 3, 4])

    async def test_report_wording(self):
        log = member_log.Log()
        client = NS(fetch_user=AsyncMock(side_effect=lambda uid: NS(name=f"user_{uid}")))
        self.assertIn("Nobody", await log.report(client))
        log.joined(1, self.now - 900)
        log.entered(1, self.now - 899)
        log.left(1, self.now - 700)
        log.joined(2, self.now - 600)
        log.left(2, self.now - 590)
        log.joined(3, self.now - 500)
        log.left(3, self.now - 100, late=True)
        log.left(4, self.now - 90)
        log.joined(5, self.now - 80)
        text = await log.report(client)
        lines = text.splitlines()[1:]
        self.assertEqual(len(lines), 5)
        self.assertIn(r"user\_5", lines[0])
        self.assertIn("hasn’t finished the join questions", lines[0])
        self.assertIn("joined at a time I didn’t record, left <t:", lines[1])
        self.assertIn("was already gone when I checked", lines[2])
        self.assertNotIn("without finishing", lines[2])  # Koko was offline and can't know.
        self.assertIn("left without finishing the join questions", lines[3])
        self.assertNotIn("got past", lines[4])  # There was nothing to answer.

    async def test_report_fits_one_message(self):
        log = member_log.Log()
        client = NS(fetch_user=AsyncMock(return_value=NS(name="_" * 32)))
        for uid in range(40):
            log.joined(uid, self.now - 900)
            log.entered(uid, self.now - 800)
            log.left(uid, self.now, late=True)
        self.assertLess(len(await log.report(client)), 2000)

    async def test_unknown_names_fall_back_to_the_id(self):
        log = member_log.Log()
        log.joined(42, self.now)
        gone = discord.NotFound(NS(status=404, reason=""), "x")
        self.assertIn("`42`", await log.report(NS(fetch_user=AsyncMock(side_effect=gone))))


if __name__ == "__main__":
    unittest.main()
