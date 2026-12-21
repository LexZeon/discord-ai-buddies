"""Invisible by default: nothing a member writes may reach a character, the model or a quote."""
import asyncio
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

import discord

import brain
import nearby
import service
import settings
import visibility
import welcome

ON, OFF = 901, 902
IDS = {visibility.VISIBLE: ON, visibility.HIDDEN: OFF}
SHOWN, UNSHOWN = visibility.TITLES[visibility.VISIBLE], visibility.TITLES[visibility.HIDDEN]
STATES = {"neither": (), "invisible": (OFF,), "both": (ON, OFF), "unrelated": (77,)}


class Everyone(visibility.Sight):
    """For tests about what happens after a member turned visibility on."""

    def __init__(self):
        super().__init__(lambda uid, stamp: None)

    def sees(self, member):
        return True

    async def now(self, guild, uid):
        return True

    async def only(self, messages, current):
        return messages, frozenset()


def person(uid=22, *roles):
    return NS(id=uid, bot=False, roles=[NS(id=r) for r in roles], display_name=f"Name{uid}",
              name=f"handle{uid}", mention=f"<@{uid}>", send=AsyncMock())


def http(kind, status):
    return kind(NS(status=status, reason="x"), "x")


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings, "HOME", Path(home)))
        visibility._write(IDS)
        self.members = {}
        self.guild = NS(id=settings.GUILD_ID, default_role=object(), me=NS(id=settings.APP_IDS[0]),
                        fetch_member=AsyncMock(side_effect=self.lookup))
        self.channel = Mock(spec=discord.TextChannel, id=settings.TEST_CHANNEL_ID, guild=self.guild,
                            type=discord.ChannelType.text, send=AsyncMock())
        self.channel.name = "test-bot"
        self.channel.permissions_for.return_value = discord.Permissions(
            view_channel=True, read_message_history=True, send_messages=True)
        self.rows = []
        async def history(**kw):
            for row in self.rows:
                yield row
        self.channel.history = Mock(side_effect=history)
        self.squad = service.Squad(Mock())
        self.squad._sight._since = 0  # The test messages have small IDs.
        self.addAsyncCleanup(self.squad._auto.close)
        self.model = AsyncMock(return_value="Hey!")
        self.squad._has_key = True
        self.squad._model = NS(complete=self.model)
        self.squad._voices = [brain.Conversation(self.model, voice=i) for i in range(6)]
        self.squad._dedicated = set(range(6))
        self.squad._welcome = NS(client=NS(get_guild=lambda gid: self.guild))
        self.enterContext(patch.object(visibility.Sight, "ready", Mock(return_value=True)))

    async def lookup(self, uid):
        found = self.members.get(uid)
        if found is None:
            raise http(discord.NotFound, 404)
        return found

    def message(self, text, author, mid=100, **changes):
        self.members.setdefault(author.id, author)
        return NS(**{"id": mid, "author": author, "guild": self.guild, "channel": self.channel, "content": text,
                     "type": discord.MessageType.default, "reference": None, "webhook_id": None, "mentions": [],
                     "role_mentions": [], "mention_everyone": False, "attachments": [], "stickers": [],
                     "created_at": discord.utils.utcnow(), "reply": AsyncMock(), **changes})

    def private(self, text, author, mid=100):
        return self.message(text, author, mid, guild=None, channel=Mock(spec=discord.DMChannel, id=5))

    async def arrive(self, *messages, index=0):
        """Through the real gateway handler of one account."""
        async def start(client, token):
            client._connection.user = NS(id=settings.APP_IDS[index])
            client.get_guild = Mock(return_value=self.guild)
            for message in messages:
                await client.on_message(message)
        keep = self.squad._welcome
        with patch.object(discord.Client, "start", start), patch.object(service.morning.Schedule, "run", AsyncMock()):
            serving = self.squad._serve(index, "offline", True, True)
            with patch.object(service.welcome, "Onboarding", Mock(return_value=keep)):
                await serving

    def asked(self, author):
        return author.send.await_count


class Gate(Base):
    async def test_only_the_visible_role_alone_counts(self):
        sight = self.squad._sight
        self.assertTrue(sight.sees(person(1, ON, 77)))
        for name, roles in STATES.items():
            with self.subTest(name):
                self.assertFalse(sight.sees(person(1, *roles)))
        self.assertFalse(sight.sees(NS(id=1)))
        sight._ids = {}
        self.assertFalse(sight.sees(person(1, ON)))

    async def test_invisible_posts_leave_no_trace_in_any_account(self):
        for name, roles in STATES.items():
            for text in ("Koko, what do you think?", "How could we start a paper discussion?", "forget"):
                with self.subTest(state=name, text=text):
                    author = person(30, *roles)
                    for index in range(6):
                        m = self.message(text, author)
                        await self.arrive(m, index=index)
                        m.reply.assert_not_awaited()
        self.model.assert_not_awaited()
        self.channel.send.assert_not_awaited()
        self.assertFalse(self.squad._speaker or self.squad._auto._pending or self.squad._sight._seen
                         or self.squad._topics or self.squad._recent or self.squad._forget_after)
        self.assertFalse(any(v.history for v in self.squad._voices))

    async def test_visible_member_is_answered(self):
        m = self.message("Koko, hi", person(22, ON))
        with patch.object(service.name_call, "decide", AsyncMock(return_value=0)):
            await self.arrive(m)
        m.reply.assert_awaited_once()

    async def test_join_notices_and_bots_still_reach_their_own_checks(self):
        self.squad._handle = AsyncMock()
        bot = person(settings.APP_IDS[2])
        bot.bot = True
        await self.arrive(self.message("", person(31), type=discord.MessageType.new_member),
                          self.message("hi", bot), self.message("x", person(32), webhook_id=9))
        self.assertEqual(self.squad._handle.await_count, 3)

    async def test_private_chat_needs_visibility_but_controls_still_work(self):
        self.squad._handle = AsyncMock()
        for index, text, passes in ((0, "hi", False), (0, "Koko roles", True), (0, "roles", True), (0, "setup roles", True),
                                    (0, "profile delete", True), (3, "profile off", True), (3, "profile", True),
                                    (0, "profile on", False), (0, "profile add I like tea", False),
                                    (1, "roles", False), (0, "Rika roles", False), (0, "brief", False),
                                    (0, "tell me about roles", False)):
            with self.subTest(index=index, text=text):
                self.squad._handle.reset_mock()
                self.squad._dedicated = set() if text.startswith("Rika") else set(range(6))
                await self.arrive(self.private(text, person(40, OFF)), index=index)
                self.assertEqual(self.squad._handle.await_count, int(passes))
        await self.arrive(self.private("hi", person(41, ON)), index=2)
        self.squad._handle.assert_awaited()

    async def test_pending_minute_reply_stops_when_the_author_hides_or_a_hidden_member_answers(self):
        self.squad._channels.enabled = Mock(return_value=True)
        client = NS(user=NS(id=settings.APP_IDS[1]), is_ready=lambda: True, get_channel=lambda cid: self.channel)
        self.squad._listeners = {1: client}
        # A different person each time, so nobody is stopped by a cooldown instead.
        for uid, case in enumerate(("visible", "hides", "answered"), 22):
            with self.subTest(case):
                self.channel.send.reset_mock()
                m = self.message("How could we start a paper discussion?", person(uid, ON))
                self.members[uid] = person(uid, ON) if case != "hides" else person(uid)
                self.rows = [m] if case != "answered" else [self.message("Like this", person(9), mid=101)]
                self.squad._auto._pending = {self.channel.id: (100, Mock())}
                await self.squad._auto_reply(m)
                self.assertEqual(self.channel.send.await_count, int(case == "visible"))
        self.squad._auto._pending = {}

    async def test_hiding_while_an_answer_is_being_written_keeps_it_unsent(self):
        for uid, private in ((22, False), (23, True)):
            with self.subTest(private=private):
                self.model.reset_mock()
                author = person(uid, ON)
                m = (self.private if private else self.message)("Koko, tell me a story", author, 178+uid)
                async def answer(*a, **kw):
                    self.squad._sight._leave(uid, 201)
                    return "Once upon a time"
                self.model.side_effect = answer
                self.squad._recent.clear()
                with patch.object(service.name_call, "decide", AsyncMock(return_value=0)):
                    await self.arrive(m)
                self.model.assert_awaited()
                m.reply.assert_not_awaited()
                self.assertFalse(any(v.history for v in self.squad._voices))
                self.squad._speaker.clear()

    async def test_role_removed_by_a_moderator_clears_the_live_chat_once(self):
        self.squad._withdraw = self.squad._sight._on_hide = Mock()
        self.assertTrue(self.squad._sight.admit(self.message("hi", person(22, ON), 1)))
        self.assertFalse(self.squad._sight.admit(self.message("hi", person(22), 2)))
        self.assertFalse(self.squad._sight.admit(self.message("hi", person(22), 3)))
        self.squad._withdraw.assert_called_once_with(22, 2)
        self.assertTrue(self.squad._sight.gone(22))
        self.assertTrue(self.squad._sight.admit(self.message("hi", person(22, ON), 4)))
        self.assertFalse(self.squad._sight.gone(22))


class Quotes(Base):
    async def test_only_posts_by_people_visible_then_and_now_become_context(self):
        sight = self.squad._sight
        asker = person(22, ON)
        def past(text, uid, mid, *now, seen):
            m = self.message(text, person(uid, ON), mid)
            self.members[uid] = person(uid, *now)
            if seen:
                self.assertTrue(sight.admit(m))
            return m
        rows = [past("still visible", 1, 50, ON, seen=True),
                past("wrote this before opting in", 2, 51, ON, seen=False),
                past("turned it off since", 3, 52, seen=True),
                past("chose invisible since", 4, 53, ON, OFF, seen=True),
                past("left the server", 5, 54, ON, seen=True),
                past("my own hidden words", 22, 55, ON, seen=False)]
        del self.members[5]
        bot = person(settings.APP_IDS[2])
        bot.bot = True
        rows.append(self.message("a buddy's post", bot, 56))
        self.rows = rows[::-1]
        now = self.message("What do you all think?", asker, 60)
        found = await nearby.fetch(now, sight=sight)
        self.assertEqual([row.get("text") for row in found], ["still visible", None, "a buddy's post"])
        self.assertEqual(found[1], {"speaker": "invisible member", "kind": "invisible"})
        self.guild.fetch_member.side_effect = http(discord.HTTPException, 503)
        with patch.object(visibility, "time", NS(monotonic=lambda: time.monotonic()+visibility.RECHECK+1)):
            found = await nearby.fetch(now, sight=sight)
        self.assertEqual([row.get("text") for row in found], [None, "a buddy's post"])

    async def test_a_character_knows_something_is_missing_but_not_who_or_what(self):
        sight, asker, friend = self.squad._sight, person(22, ON), person(1, ON)
        def seen(text, author, mid, **kw):
            m = self.message(text, author, mid, **kw)
            self.assertTrue(sight.admit(m))
            return m
        ghost = person(71)
        rows = [seen("Let's meet at noon", friend, 50),
                self.message("SECRET one", ghost, 51), self.message("SECRET two", person(72, OFF), 52),
                seen("good idea", friend, 53, reference=NS(message_id=51)),
                self.message("SECRET three", ghost, 54)]
        self.rows = rows[::-1]
        ask = seen("Koko, what did they say?", asker, 60, reference=NS(message_id=54))
        found = await nearby.fetch(ask, sight=sight)
        self.assertEqual([row["kind"] for row in found], ["member", "invisible", "member", "invisible"])
        self.assertEqual((found[2]["reply_to"], found[2]["reply_to_line"]), ("invisible member", 2))
        self.assertEqual(found[3], {"speaker": "invisible member", "kind": "invisible", "current_reply_target": True})
        await self.squad._voices[0].chat((1, 22), ask.content, nearby_chat=found, scene=nearby.scene(ask, "name"))
        request = str(self.model.await_args.args[0])
        self.assertIn("invisible member", request)
        for private in ("SECRET", "Name71", "Name72", "handle71", "handle72"):
            self.assertNotIn(private, request)

    async def test_own_earlier_posts_joins_and_bots_are_not_gaps(self):
        asker, bot = person(22, ON), person(settings.APP_IDS[2])
        bot.bot = True
        self.rows = [self.message("", person(8), 53, type=discord.MessageType.new_member),
                     self.message("mine, before opting in", asker, 52), self.message("hello", bot, 51)]
        found = await nearby.fetch(self.message("hi all", asker, 60), sight=self.squad._sight)
        self.assertEqual([row["kind"] for row in found], ["bot"])

    async def test_every_character_and_language_knows_the_rule(self):
        for voice in range(6):
            for text in ("hi there", "你好呀", None):
                self.assertIn("invisible to all six AI Buddies", brain.persona(voice, text))

    async def test_a_new_arrival_is_named_only_after_opting_in(self):
        asker = person(22, ON)
        for roles, shown in (((), 0), ((ON,), 1)):
            newcomer = person(8, *roles)
            self.members[8] = newcomer
            with patch.object(settings, "GENERAL_CHANNEL_ID", self.channel.id):
                self.rows = [self.message("", newcomer, 50, type=discord.MessageType.new_member)]
                found = await nearby.fetch(self.message("who just joined?", asker, 60), sight=self.squad._sight)
            self.assertEqual(len(found), shown)

    async def test_repeat_checks_are_spared_but_the_members_own_switch_wins(self):
        sight, asker, friend = self.squad._sight, person(22, ON), person(1, ON)
        self.rows = [self.message("a quiet idea", friend, 50)]
        self.assertTrue(sight.admit(self.rows[0]))
        ask = self.message("thoughts?", asker, 60)
        for _ in range(3):
            self.assertEqual([r.get("text") for r in await nearby.fetch(ask, sight=sight)], ["a quiet idea"])
        self.guild.fetch_member.assert_awaited_once_with(1)
        sight._leave(1, 55)
        self.assertEqual([r["kind"] for r in await nearby.fetch(ask, sight=sight)], ["invisible"])
        self.assertLessEqual(visibility.RECHECK, 60)  # The README promises a minute.
        sight._gone.clear()
        self.members[1] = person(1)
        self.assertEqual([r["kind"] for r in await nearby.fetch(ask, sight=sight)], ["invisible"])
        self.members[1] = friend
        await nearby.fetch(ask, sight=sight)
        self.members[1] = person(1)
        with patch.object(visibility, "time", NS(monotonic=lambda: time.monotonic()+visibility.RECHECK+1)):
            self.assertEqual([r["kind"] for r in await nearby.fetch(ask, sight=sight)], ["invisible"])

    async def test_switching_off_while_discord_answers_is_respected(self):
        sight, friend = self.squad._sight, person(1, ON)
        self.rows = [self.message("a quiet idea", friend, 50)]
        sight.admit(self.rows[0])
        async def slow(uid):
            sight._leave(1, 55)
            return friend
        self.guild.fetch_member.side_effect = slow
        found = await nearby.fetch(self.message("thoughts?", person(22, ON), 60), sight=sight)
        self.assertEqual([r["kind"] for r in found], ["invisible"])

    async def test_a_restart_keeps_the_context_without_storing_any_words(self):
        friend, asker = person(1, ON), person(22, ON)
        self.squad._sight.admit(self.message("a quiet idea", friend, 50))
        self.rows = [self.message("hidden words", person(2), 51), self.message("a quiet idea", friend, 50)]
        await self.squad.stop()
        saved = visibility._seen_file().read_text(encoding="utf-8")
        self.assertRegex(saved, r'^\{"50": [\d.]+\}$')
        ask = self.message("thoughts?", asker, 60)
        after = visibility.Sight(lambda *_: None)
        after._ids = self.squad._sight._ids
        # An unlisted post from before the start stays out, without claiming its author is invisible.
        self.assertEqual([r.get("text") for r in await nearby.fetch(ask, sight=after)], ["a quiet idea"])
        with patch.object(visibility, "time", NS(monotonic=time.monotonic, time=lambda: time.time()+visibility.KEEP+1)):
            self.assertEqual(visibility.Sight(lambda *_: None)._seen, {})
        for broken in ("[1]", "{", '{"x": 1}', '{"50": "soon"}', "null"):
            visibility._seen_file().write_text(broken, encoding="utf-8")
            self.assertEqual(visibility.Sight(lambda *_: None)._seen, {})

    async def test_seen_ids_expire(self):
        self.squad._sight.admit(self.message("hi", person(22, ON), 1))
        self.squad._sight.purge()
        self.assertTrue(self.squad._sight._seen)
        with patch.object(visibility, "time", NS(monotonic=lambda: time.monotonic()+visibility.KEEP+1)):
            self.squad._sight.purge()
        self.assertFalse(self.squad._sight._seen)


class OneQuestion(Base):
    async def test_calling_a_name_asks_once_even_across_accounts_and_restarts(self):
        author = person(50)
        await self.arrive(self.message("Koko are you there?", author), index=3)
        self.assertEqual(self.asked(author), 0)  # Koko asks in the server, not all six.
        for index in range(6):
            await self.arrive(self.message("Koko are you there?", author), index=index)
        self.assertEqual(self.asked(author), 1)
        self.assertEqual(author.send.await_args.args[0], visibility.ASK)
        await self.arrive(self.message("Rika!!", author, 101))
        self.squad._sight = visibility.Sight(self.squad._withdraw)
        await self.arrive(self.message("柚希 hello", author, 102))
        self.assertEqual(self.asked(author), 1)
        self.model.assert_not_awaited()

    async def test_both_roles_are_no_answer_so_the_question_still_comes(self):
        for roles, asked in (((ON, OFF), 1), ((OFF,), 0), ((), 1)):
            author = person(60 + len(roles), *roles)
            await self.arrive(self.message("Koko are you there?", author), index=0)
            self.assertEqual(self.asked(author), asked, roles)
        self.model.assert_not_awaited()

    async def test_what_counts_as_calling(self):
        reply = dict(type=discord.MessageType.reply, reference=NS(
            type=discord.MessageReferenceType.default, channel_id=self.channel.id, guild_id=settings.GUILD_ID,
            message_id=7, cached_message=None, resolved=NS(id=7, webhook_id=None, channel=self.channel,
                guild=self.guild, author=NS(id=settings.APP_IDS[3], bot=True))))
        for uid, (text, extra, count) in enumerate((
                ("i think niko is funny", {}, 1), ("大肥鱼在吗", {}, 1), ("nice", reply, 1),
                (f"<@{settings.APP_IDS[4]}> hi", {"mentions": [NS(id=settings.APP_IDS[4])]}, 1),
                ("anyone want to read a paper?", {}, 0), ("kokonut is a snack", {}, 0),
                ("Koko is great, no reply", {}, 0)), 60):
            with self.subTest(text):
                author = person(uid)
                await self.arrive(self.message(text, author, **extra))
                self.assertEqual(self.asked(author), count)

    async def test_private_message_is_asked_by_the_same_account_and_deciders_are_left_alone(self):
        author = person(51)
        await self.arrive(self.private("hello?", author), index=4)
        self.assertEqual(self.asked(author), 1)
        decided = person(52, OFF)
        await self.arrive(self.private("hello?", decided), self.message("Koko", decided))
        self.assertEqual(self.asked(decided), 0)

    async def test_closed_messages_use_one_short_lived_reply_without_a_ping(self):
        author = person(53)
        author.send.side_effect = http(discord.Forbidden, 403)
        m = self.message("Koko?", author)
        await self.arrive(m, self.message("Koko??", author, 101))
        m.reply.assert_awaited_once()
        call = m.reply.await_args
        self.assertTrue(call.args[0].startswith("<@53> "))
        self.assertEqual(call.kwargs["delete_after"], 60)
        self.assertFalse(call.kwargs["mention_author"])
        self.assertEqual(call.kwargs["allowed_mentions"].to_dict(), {"parse": []})

    async def test_not_marked_as_asked_when_nothing_could_be_shown_but_never_repeated_when_unsure(self):
        shut = person(54)
        shut.send.side_effect = http(discord.Forbidden, 403)
        m = self.message("Koko?", shut)
        m.reply.side_effect = http(discord.Forbidden, 403)
        await self.arrive(m)
        shut.send.side_effect = None
        await self.arrive(self.message("Koko?", shut, 101))
        self.assertEqual(self.asked(shut), 2)
        lost = person(55)
        lost.send.side_effect = TimeoutError()
        await self.arrive(self.message("Koko?", lost), self.message("Koko?", lost, 101))
        self.assertEqual(self.asked(lost), 1)

    async def test_at_most_five_people_a_minute_and_none_with_an_unreadable_list(self):
        people = [person(uid) for uid in range(70, 77)]
        await self.arrive(*(self.message("Koko?", p) for p in people))
        self.assertEqual([self.asked(p) for p in people], [1]*5+[0]*2)
        self.squad._sight._offers.clear()
        await self.arrive(self.message("Koko?", people[6], 101))
        self.assertEqual(self.asked(people[6]), 1)
        visibility._asked_file().write_text("{broken", encoding="utf-8")
        self.squad._sight = visibility.Sight(self.squad._withdraw)
        late = person(80)
        await self.arrive(self.message("Koko?", late))
        self.assertEqual(self.asked(late), 0)

    async def test_not_offered_before_the_roles_exist(self):
        author = person(81)
        with patch.object(visibility.Sight, "ready", Mock(return_value=False)):
            await self.arrive(self.message("Koko?", author))
        self.assertEqual(self.asked(author), 0)


class Buttons(unittest.IsolatedAsyncioTestCase):
    def click(self, uid=22, guild=None, content=""):
        return NS(id=900, user=NS(id=uid), guild_id=guild, response=AsyncMock(), followup=AsyncMock(),
                  edit_original_response=AsyncMock(), message=NS(content=content, delete=AsyncMock()))

    async def test_buttons_survive_a_restart(self):
        self.assertTrue(visibility.Ask(None).is_persistent())
        added = []
        async def start(client, token):
            added.extend(client.persistent_views)
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(settings, "HOME", Path(home)))
        squad = service.Squad(Mock())
        self.addAsyncCleanup(squad._auto.close)
        with patch.object(discord.Client, "start", start):
            for index in range(6):
                await squad._serve(index, "offline", True, False)
        self.assertEqual([type(v) for v in added], [visibility.Ask]*6)

    async def test_private_choice_replaces_the_question_and_a_failure_keeps_the_buttons(self):
        for done in (True, False):
            pick = AsyncMock(return_value=(done, "result"))
            action = self.click()
            view = visibility.Ask(pick)
            await view.on.callback(action)
            pick.assert_awaited_once_with(22, True, 900)
            self.assertEqual(action.edit_original_response.await_count, int(done))
            self.assertEqual(action.followup.send.await_count, int(not done))
        await view.off.callback(self.click())
        pick.assert_awaited_with(22, False, 900)

    async def test_channel_question_belongs_to_one_person(self):
        pick = AsyncMock(return_value=(True, "result"))
        view = visibility.Ask(pick)
        stranger = self.click(23, settings.GUILD_ID, "<@22> question")
        await view.on.callback(stranger)
        pick.assert_not_awaited()
        self.assertTrue(stranger.response.send_message.await_args.kwargs["ephemeral"])
        stranger.message.delete.assert_not_awaited()
        owner = self.click(22, settings.GUILD_ID, "<@22> question")
        await view.on.callback(owner)
        self.assertTrue(owner.response.defer.await_args.kwargs["ephemeral"])
        owner.message.delete.assert_awaited_once()


class Roles(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        import test_welcome
        test_welcome.BadgeTests.setUp(self)
        self.role = test_welcome.role
        ids = iter(range(500, 600))
        def create(**kw):
            self.roles.append(self.role(kw["name"], next(ids)))
            return self.roles[-1]
        self.guild.create_role.side_effect = create
        self.hidden = Mock()
        self.sight = visibility.Sight(self.hidden)
        self.on.sight = self.sight
        self.guild.onboarding = AsyncMock(return_value=NS(enabled=False, prompts=[]))
        self.action.id = 990
        self.log = []
        for name in ("add_roles", "remove_roles"):
            async def change(role, *, atomic, reason, step=name):
                self.log.append((step[:-6], role.name))
                self.member.roles = [r for r in self.member.roles if r is not role] + [role]*(step == "add_roles")
            setattr(self.member, name, AsyncMock(side_effect=change))

    async def test_two_powerless_roles_are_created_once(self):
        self.assertFalse(self.sight.ready(self.guild))
        self.assertTrue(await self.sight.prepare(self.guild))
        self.assertTrue(await self.sight.prepare(self.guild))
        calls = self.guild.create_role.await_args_list
        self.assertEqual([c.kwargs["name"] for c in calls], ["Visible to AI Buddies", "Invisible to AI Buddies"])
        # An installation from before the new name keeps its roles and its file.
        self.assertEqual(json.loads(visibility._registry().read_text(encoding="utf-8"))["roles"],
                         {"Visible to AI Bots": self.roles[0].id, "Invisible to AI Bots": self.roles[1].id})
        for c in calls:
            self.assertEqual(c.kwargs["permissions"].value, 0)
            self.assertFalse(c.kwargs["mentionable"] or c.kwargs["hoist"])
        self.assertTrue(self.sight.ready(self.guild))
        self.roles[0].name = "Renamed by an organizer"
        self.assertTrue(self.sight.ready(self.guild))
        self.roles[0].permissions = discord.Permissions(administrator=True)
        self.assertFalse(self.sight.ready(self.guild))

    async def test_badge_registry_stays_readable_for_an_older_version(self):
        await self.on.prepare(self.guild)
        before = welcome._registry().read_bytes()
        await self.sight.prepare(self.guild)
        self.assertEqual(welcome._registry().read_bytes(), before)
        self.assertEqual(welcome._read().keys(), welcome.COLORS.keys())

    async def test_same_name_is_never_adopted_and_deleted_roles_wait_for_the_owner(self):
        self.roles.append(self.role(SHOWN.lower(), 15))
        self.assertFalse(await self.sight.prepare(self.guild))
        self.assertNotIn(15, self.sight._ids.values())
        self.roles.clear()
        self.assertTrue(await self.sight.prepare(self.guild, repair=True))
        del self.roles[0]
        self.assertFalse(await self.sight.prepare(self.guild))
        self.assertTrue(await self.sight.prepare(self.guild, repair=True))

    async def test_interrupted_setup_continues(self):
        create = self.guild.create_role.side_effect
        self.guild.create_role.side_effect = lambda **kw: (_ for _ in ()).throw(http(discord.HTTPException, 500)) \
            if kw["name"] == UNSHOWN else create(**kw)
        self.assertFalse(await self.sight.prepare(self.guild))
        self.guild.create_role.side_effect = create
        self.assertTrue(await self.sight.prepare(self.guild))
        self.assertEqual(len(self.roles), 2)

    async def test_switching_removes_the_old_role_first(self):
        await self.sight.prepare(self.guild)
        done, text = await self.sight.choose(self.guild, self.member.id, True, 1)
        self.assertTrue(done and self.sight.sees(self.member))
        self.assertTrue(self.sight.member(self.member, 2))
        self.hidden.assert_not_called()
        self.log.clear()
        self.assertTrue((await self.sight.choose(self.guild, self.member.id, False, 3))[0])
        self.assertEqual(self.log, [("remove", SHOWN), ("add", UNSHOWN)])
        self.hidden.assert_called_once_with(self.member.id, 3)
        self.log.clear()
        self.member.add_roles.side_effect = http(discord.HTTPException, 500)
        self.assertFalse((await self.sight.choose(self.guild, self.member.id, True, 4))[0])
        self.assertFalse(self.sight.sees(self.member))

    async def form(self, **kw):
        await self.on.send(self.member, **kw)
        return self.member.send.await_args.kwargs["view"]

    def lit(self, view):
        """Which of the two visibility buttons is in colour."""
        return [b.label for b in (view.show_me, view.hide_me) if b.style == discord.ButtonStyle.primary]

    async def test_form_shows_and_saves_the_switch(self):
        from test_welcome import button_rows, words
        await self.on.prepare(self.guild)
        self.assertNotIn("Visibility", words(await self.form()))
        await self.sight.prepare(self.guild)
        for joining in (True, False):
            view = await self.form(joining=joining)
            self.assertEqual(button_rows(view), [["AI Buddies can see me", "AI Buddies can’t see me"],
                                                 ["Yes, remember", "No thanks"], ["Save", "Skip all"]])
            self.assertEqual(words(view).count("## 👀 Visibility"), 1)
            self.assertLess(view.content_length(), 4000)
        self.assertIn(welcome.SIGHT_GUIDE, (await self.form(joining=True)).guide)
        view = await self.form()
        self.assertEqual(self.lit(view), ["AI Buddies can’t see me"])
        self.assertIn("Right now: 🙈 **AI Buddies can’t see me**", words(view))
        await view.save.callback(self.action)
        self.assertEqual(self.log, [])
        view = await self.form()
        await view.show_me.callback(self.action)
        self.assertEqual(self.lit(view), ["AI Buddies can see me"])
        self.assertIn("Not saved yet: 👀 **AI Buddies can see me**", words(view))
        self.assertEqual(self.log, [])
        await view.save.callback(self.action)
        self.assertEqual(self.log, [("add", SHOWN)])
        view = await self.form()
        self.assertEqual(self.lit(view), ["AI Buddies can see me"])
        self.assertIn("Right now: 👀 **AI Buddies can see me**", words(view))
        await view.hide_me.callback(self.action)
        await view.save.callback(self.action)
        self.assertFalse(self.sight.sees(self.member))

    async def test_join_form_never_undoes_the_answer_given_at_the_door(self):
        await self.on.prepare(self.guild)
        await self.sight.prepare(self.guild)
        roles = list(self.sight.role_ids())
        self.guild.onboarding.return_value = NS(enabled=True, prompts=[
            NS(in_onboarding=True, required=True, options=[NS(role_ids={rid}) for rid in roles])])
        for action, log in ((None, []), ("hide_me", [("remove", SHOWN), ("add", UNSHOWN)])):
            self.member.roles, self.log[:] = [], []
            view = await self.form(joining=True)
            # The member picks "can see me" in Discord while the form is already open.
            self.member.roles = [r for r in self.roles if r.name == SHOWN]
            if action:
                await getattr(view, action).callback(self.action)
                self.assertEqual(self.lit(view), ["AI Buddies can’t see me"])
            await view.save.callback(self.action)
            self.assertEqual(self.log, log)
            self.assertEqual(self.sight.sees(self.member), not action)

    async def test_koko_prepares_the_roles_when_connecting(self):
        await self.on.prepare(self.guild)
        squad = service.Squad(Mock())
        squad._has_key = True
        self.addAsyncCleanup(squad._auto.close)
        async def start(client, token):
            client._connection.user = NS(id=settings.APP_IDS[0])
            client.get_guild = Mock(return_value=self.guild)
            squad._panel.ensure = squad._boards.ensure = AsyncMock(return_value=True)
            await client.on_ready()
            await client.on_ready()
        with patch.object(discord.Client, "start", start), patch.object(service.morning.Schedule, "run", AsyncMock()):
            await squad._serve(0, "offline", True, True)
        self.assertTrue(squad._sight.ready(self.guild))
        self.assertEqual(self.guild.create_role.await_count, 20)
        self.assertNotIn("检查可见身份组", squad.notify.call_args.args[1])


class WithoutRolesChannel(Base):
    """Members can only choose in the roles channel. A deployment without one keeps everyone visible."""

    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(settings, "ROLES_CHANNEL_ID", 0))
        self.sight = self.squad._sight

    async def test_everyone_is_visible_and_discord_is_not_asked(self):
        nobody = person(22)
        self.assertTrue(self.sight.sees(nobody))
        self.assertTrue(self.sight.admit(NS(id=5, author=nobody)))
        self.assertTrue(self.sight.admitted(12345))
        self.assertTrue(await self.sight.now(self.guild, 22))
        rows = [NS(id=4, author=person(33)), NS(id=3, author=person(44))]
        self.assertEqual(await self.sight.only(rows, NS(author=nobody)), (rows, frozenset()))
        self.guild.fetch_member.assert_not_awaited()

    async def test_nobody_is_told_about_a_choice_they_do_not_have(self):
        import cast
        self.assertNotIn("invisible", cast.persona(0, "hi").casefold())
        with patch.object(settings, "ROLES_CHANNEL_ID", 91003):
            self.assertIn("invisible", cast.persona(0, "hi").casefold())


if __name__ == "__main__":
    unittest.main()
