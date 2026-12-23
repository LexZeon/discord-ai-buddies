"""Offline onboarding tests using Discord's real view classes and fake guild calls."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

import discord
import service
import settings
import welcome


def role(name, rid):
    return NS(name=name, id=rid, permissions=discord.Permissions.none(),
              managed=False, mentionable=False, is_default=lambda: False, is_assignable=lambda: True)


def menu_of(view, index):
    return next(c for c in view.walk_children() if isinstance(c, welcome.Menu) and c.index == index)


def words(view):
    """All text a member sees in a form, in order."""
    return "\n".join(c.content for c in view.walk_children() if isinstance(c, discord.ui.TextDisplay))


def button_rows(view):
    rows = [c for c in view.walk_children() if isinstance(c, discord.ui.ActionRow)]
    return [[b.label for b in r.children] for r in rows if isinstance(r.children[0], discord.ui.Button)]


class BadgeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.enterContext(patch.object(settings, "HOME", Path(home.name)))
        self.enterContext(patch.object(settings, "ROLES_CHANNEL_ID", 85323, create=True))
        self.roles = []
        self.channels = []
        self.guild = NS(id=settings.GUILD_ID, roles=self.roles, channels=self.channels,
                        me=NS(id=settings.APP_IDS[0], guild_permissions=NS(manage_roles=True)),
                        fetch_roles=AsyncMock(return_value=self.roles),
                        fetch_channels=AsyncMock(return_value=self.channels))
        def create(**kw):
            obj = role(kw["name"], 100 + len(self.roles))
            self.roles.append(obj)
            return obj
        self.guild.create_role = AsyncMock(side_effect=create)
        self.member = NS(id=845901, guild=self.guild, bot=False, roles=[],
                         send=AsyncMock(return_value=NS(edit=AsyncMock())),
                         add_roles=AsyncMock(), remove_roles=AsyncMock())
        self.guild.get_member = Mock(return_value=self.member)
        self.guild.fetch_member = AsyncMock(return_value=self.member)
        self.on = welcome.Onboarding(NS(get_guild=Mock(return_value=self.guild)))
        self.action = NS(user=self.member, guild_id=None, response=AsyncMock())
        self.private = NS(user=self.member, guild_id=settings.GUILD_ID, channel_id=settings.ROLES_CHANNEL_ID,
                          response=AsyncMock(), edit_original_response=AsyncMock(return_value=NS(edit=AsyncMock())))

    async def open_picker(self):
        self.assertTrue(await self.on.send(self.member))
        view = self.member.send.await_args.kwargs["view"]
        self.assertTrue(await view.interaction_check(self.action))
        return view

    async def choose(self, view, index, *values):
        menu = menu_of(view, index)
        menu._refresh_state(self.action, {"values": values})
        await menu.callback(self.action)

    async def test_setup_is_idempotent_and_registry_contains_no_answers(self):
        self.assertTrue(self.on.first_setup(self.guild))
        self.assertFalse(self.on.ready(self.guild))
        result = await self.on.prepare(self.guild)
        self.assertFalse(self.on.first_setup(self.guild))
        self.assertIn("18", result)
        self.assertTrue(self.on.ready(self.guild))
        await self.on.prepare(self.guild)
        calls = self.guild.create_role.await_args_list
        self.assertEqual(len(calls), 18)
        self.assertEqual(len({c.kwargs["colour"].value for c in calls}), 18)
        self.assertEqual(welcome.COLORS["University Student"], 0x3498DB)
        self.assertEqual(welcome.COLORS["University Staff"], 0xF1C40F)
        self.assertEqual(welcome.COLORS["Pro-AI"], 0x1F8B4C)
        self.assertEqual(welcome.COLORS["Neutral"], 0x979C9F)
        self.assertEqual(welcome.COLORS["Undecided"], 0x546E7A)
        self.assertEqual(welcome.PROVISIONED, {})
        self.assertEqual(set(welcome._read()),set(welcome.COLORS))
        self.assertEqual(len(set(welcome._read().values())),18)
        self.assertEqual(welcome.COLORS["Against AI"], 0xE74C3C)
        for call in calls:
            self.assertEqual(call.kwargs["permissions"].value, 0)
            self.assertFalse(call.kwargs["mentionable"] or call.kwargs["hoist"])
        stored = json.loads(welcome._registry().read_text())
        self.assertEqual(set(stored), {"guild", "bot", "roles"})
        self.assertEqual(stored["roles"], {r.name: r.id for r in self.roles})
        self.assertNotIn(str(self.member.id), json.dumps(stored))

    async def test_never_adopt_existing_roles_even_when_names_match(self):
        self.roles.append(role("University Student", 15))
        result = await self.on.prepare(self.guild)
        self.assertIn("University Student", result)
        self.assertNotIn("University Student", welcome._read())
        self.assertFalse(self.on.ready(self.guild))
        view = await self.open_picker()
        await self.choose(view, 0, "University Student")
        await view.save.callback(self.action)
        self.member.add_roles.assert_not_awaited()

    async def test_exact_ids_imported_without_creating_duplicates(self):
        preexisting = {"University Student": 7101, "University Staff": 7102}
        self.enterContext(patch.object(welcome, "PROVISIONED", preexisting))
        self.roles.extend(role(name, rid) for name, rid in preexisting.items())
        await self.on.prepare(self.guild)
        self.assertEqual(self.guild.create_role.await_count, 16)
        self.assertTrue(preexisting.items() <= welcome._read().items())
        self.assertTrue(self.on.ready(self.guild))

    async def test_all_preexisting_still_write_registry(self):
        preexisting = {name: 200 + i for i, name in enumerate(welcome.COLORS)}
        self.roles.extend(role(name, rid) for name, rid in preexisting.items())
        with patch.object(welcome, "PROVISIONED", preexisting):
            await self.on.prepare(self.guild)
            self.assertFalse(self.on.first_setup(self.guild))
            self.assertEqual(welcome._read(), preexisting)
            await self.on.prepare(self.guild)
            self.guild.create_role.assert_not_awaited()
            self.assertTrue(self.on.ready(self.guild))

    async def test_known_ids_require_exact_name_and_safe_permissions(self):
        self.enterContext(patch.object(welcome, "PROVISIONED", {"University Student": 7101, "University Staff": 7102}))
        renamed = role("Admin", welcome.PROVISIONED["University Student"])
        unsafe = role("University Staff", welcome.PROVISIONED["University Staff"])
        unsafe.permissions = discord.Permissions(manage_roles=True)
        self.roles.extend([renamed, unsafe])
        await self.on.prepare(self.guild)
        self.assertTrue(set(welcome.AFFILIATION).isdisjoint(welcome._read()))
        self.assertFalse(self.on.ready(self.guild))
        self.assertEqual(self.guild.create_role.await_count, 16)
        renamed.name = "University Student"
        unsafe.permissions = discord.Permissions.none()
        self.channels.append(NS(overwrites={discord.Object(id=unsafe.id): object()}))
        await self.on.prepare(self.guild)
        self.assertEqual(welcome._read()["University Student"], renamed.id)
        self.assertNotIn("University Staff", welcome._read())

    async def test_single_affiliation_and_switch(self):
        await self.on.prepare(self.guild)
        student, staff = [next(r for r in self.roles if r.name == name)
                          for name in welcome.AFFILIATION]
        self.member.roles = [student, role("Unrelated", 50)]
        view = await self.open_picker()
        menu = menu_of(view, 0)
        self.assertEqual(menu.max_values, 1)
        self.assertEqual([o.label for o in menu.options],
                         ["University Student", "University Staff", "Not affiliated", "Prefer not to tell"])
        self.assertEqual([o.label for o in menu.options if o.default], [student.name])
        await self.choose(view, 0, student.name, staff.name)
        self.assertNotIn(0, view.choices)
        self.action.response.send_message.assert_awaited_once()
        await self.on._apply(self.guild, self.member.id, set(), {0: set(welcome.AFFILIATION)})
        self.member.add_roles.assert_not_awaited()
        await self.choose(view, 0, staff.name)
        await view.save.callback(self.action)
        self.assertEqual(self.member.remove_roles.await_args.args, (student,))
        self.assertEqual(self.member.add_roles.await_args.args, (staff,))
        self.member.roles = [staff, role("Unrelated", 50)]
        view = await self.open_picker()
        await self.choose(view, 0, "private")
        await view.save.callback(self.action)
        self.assertEqual(self.member.remove_roles.await_args.args, (staff,))
        self.member.add_roles.assert_awaited_once()

    async def test_multiple_choices_save_and_update(self):
        await self.on.prepare(self.guild)
        old_registry = welcome._registry().read_bytes()
        view = await self.open_picker()
        self.assertEqual(button_rows(view), [["Yes, remember", "No thanks"], ["Save", "Skip all"]])
        self.assertEqual([menu_of(view, i).max_values for i in range(4)],
                         [1, 7, 5, 1])
        self.assertEqual(view.timeout, 900)
        await self.choose(view, 0, "University Student")
        await self.choose(view, 1, "AI Creator", "AI Research")
        await self.choose(view, 2, "Events", "Read Papers")
        await self.choose(view, 3, "Against AI")
        self.member.add_roles.assert_not_awaited()
        await view.save.callback(self.action)
        self.member.add_roles.assert_awaited_once()
        added = self.member.add_roles.await_args.args
        self.assertEqual({r.name for r in added},
                         {"University Student", "AI Creator", "AI Research", "Events", "Read Papers", "Against AI"})
        self.member.roles = [*added, role("Admin", 99)]
        self.member.add_roles.reset_mock()
        for option in ("outside", "private"):
            view = await self.open_picker()
            await self.choose(view, 0, option)
            await self.choose(view, 1, "none")
            await view.save.callback(self.action)
            removed = self.member.remove_roles.await_args.args
            self.assertEqual({r.name for r in removed}, {"University Student", "AI Creator", "AI Research"})
            self.member.add_roles.assert_not_awaited()
        self.assertEqual(old_registry, welcome._registry().read_bytes())

    async def test_stance_is_exclusive_and_can_be_cleared_independently(self):
        await self.on.prepare(self.guild)
        roles = {r.name: r for r in self.roles}
        self.member.roles = [roles["University Staff"], roles["AI Research"], roles["Neutral"]]
        view = await self.open_picker()
        menu = menu_of(view, 3)
        self.assertEqual([o.label for o in menu.options],
                         ["Pro-AI", "Neutral", "Undecided", "Against AI", "Prefer not to tell"])
        self.assertEqual([o.label for o in menu.options if o.default], ["Neutral"])
        self.assertIn("neutral", menu.options[1].description)
        self.assertIn("still", menu.options[2].description)
        intro = words(view)
        self.assertIn("oppose it", intro)
        self.assertIn("visible to server members", intro)
        await self.choose(view, 3, "Undecided")
        await view.save.callback(self.action)
        self.assertEqual(self.member.remove_roles.await_args.args, (roles["Neutral"],))
        self.assertEqual(self.member.add_roles.await_args.args, (roles["Undecided"],))
        self.member.roles[-1] = roles["Undecided"]
        view = await self.open_picker()
        await self.choose(view, 3, "private")
        await view.save.callback(self.action)
        self.assertEqual(self.member.remove_roles.await_args.args, (roles["Undecided"],))
        self.member.add_roles.assert_awaited_once()

    async def test_forged_choices_cannot_bypass_menu_limits(self):
        await self.on.prepare(self.guild)
        view = await self.open_picker()
        for picked in (("Neutral", "Undecided"), ("Against AI", "private"), ("Admin",), ("University Staff",)):
            await self.choose(view, 3, *picked)
            self.assertNotIn(3, view.choices)
        for group, selection in ((3, {"Against AI", "Pro-AI"}), (3, {"University Staff"}),
                                 (1, {"Neutral"}), (0, set(welcome.AFFILIATION)), (-1, {"Against AI"}),
                                 (4, {"Admin"}), (3, {"Admin"}), (2, {"Events", "University Staff"})):
            result = await self.on._apply(self.guild, self.member.id, set(),
                                          {1: {"AI Research"}, group: selection})
            self.assertIn("Invalid", result)
        self.member.add_roles.assert_not_awaited()
        self.member.remove_roles.assert_not_awaited()

    async def test_stance_added_while_picker_open_is_replaced(self):
        await self.on.prepare(self.guild)
        roles = {r.name: r for r in self.roles}
        view = await self.open_picker()
        await self.choose(view, 3, "Pro-AI")
        self.member.roles = [roles["Against AI"], roles["Neutral"], roles["University Staff"]]
        await view.save.callback(self.action)
        self.assertEqual({r.name for r in self.member.remove_roles.await_args.args}, {"Against AI", "Neutral"})
        self.assertEqual(self.member.add_roles.await_args.args, (roles["Pro-AI"],))

    async def test_member_join_event_sends_one_guide_via_koko(self):
        await self.on.prepare(self.guild)
        squad = service.Squad(Mock())
        member = self.member
        self.guild.onboarding = AsyncMock(return_value=NS(enabled=False, prompts=[]))

        async def start(client, token):
            client._connection.user = NS(id=settings.APP_IDS[0])
            await client.on_member_join(NS(bot=True, guild=member.guild))
            await client.on_member_join(NS(bot=False, guild=NS(id=999)))
            await client.on_member_join(member)

        with patch.object(discord.Client, "start", start):
            await squad._serve(0, "offline", True, True)
        member.send.assert_awaited_once()
        dm = member.send.await_args.kwargs
        self.assertNotIn("embed", dm)
        self.assertIn("Welcome to AI Buddies", words(dm["view"]))
        self.assertIn(welcome.CHAT_GUIDE, words(dm["view"]))
        self.assertIsNone(dm["view"].deadline)
        dm["view"].finish()

    async def test_join_form_respects_the_answer_given_at_the_door(self):
        await self.on.prepare(self.guild)
        self.on.sight = NS(role_ids=lambda: frozenset((901, 902)), ready=lambda guild: True, sees=lambda member: False)
        def asked(*roles, enabled=True, required=True, early=True):
            options = [NS(role_ids={rid}) for rid in roles]
            return NS(enabled=enabled, prompts=[NS(in_onboarding=False, required=False, options=[NS(role_ids={7})]),
                                                NS(in_onboarding=early, required=required, options=options)])
        cases = {"covered": AsyncMock(return_value=asked(901, 902)),
                 "off": AsyncMock(return_value=asked(901, 902, enabled=False)),
                 "optional": AsyncMock(return_value=asked(901, 902, required=False)),
                 "later": AsyncMock(return_value=asked(901, 902, early=False)),
                 "one answer missing": AsyncMock(return_value=asked(901)),
                 "Discord error": AsyncMock(side_effect=discord.DiscordException()),
                 "timeout": AsyncMock(side_effect=TimeoutError())}
        for name, lookup in cases.items():
            with self.subTest(name):
                self.guild.onboarding = lookup
                self.member.send.reset_mock()
                self.assertTrue(await self.on.send(self.member, joining=True))
                self.member.send.assert_awaited_once()
                view = self.member.send.await_args.kwargs["view"]
                # The optional questions about badges and memory always stay.
                self.assertEqual(sum(isinstance(c, welcome.Menu) for c in view.walk_children()), len(welcome.GROUPS))
                self.assertIn(welcome.CONSENT_QUESTION, words(view))
                self.assertEqual(words(view).count("## 👀 Visibility"), 1)
                # Discord may still be waiting for the answer. Don't show the role of right now as a choice.
                styles = [view.show_me.style, view.hide_me.style]
                self.assertEqual("Right now: " + welcome.AT_THE_DOOR in words(view), name == "covered")
                self.assertEqual("Right now: " + welcome.UNSEEN in words(view), name != "covered")
                self.assertEqual(discord.ButtonStyle.primary in styles, name != "covered")
                self.assertIn(welcome.JOIN_GUIDE if name == "covered" else welcome.SIGHT_GUIDE, view.guide)
                self.assertIn(welcome.CHAT_GUIDE, view.guide)
                self.assertLess(view.content_length(), 4000)
        # The form a member opens later always shows the real state.
        self.guild.onboarding = cases["covered"]
        await self.on.send(self.member)
        self.assertIn("Right now: " + welcome.UNSEEN, words(self.member.send.await_args.kwargs["view"]))
        self.guild.onboarding.assert_awaited_once()

    async def test_join_guide_stays_on_original_dm_when_picker_closes(self):
        await self.on.prepare(self.guild)
        for action in ("skip", "save", "timeout", "reopen"):
            with self.subTest(action=action):
                self.assertTrue(await self.on.send(self.member, joining=True))
                first = self.member.send.await_args.kwargs
                view = first["view"]
                initial = words(view)
                self.assertEqual(initial.count(welcome.CHAT_GUIDE), 1)
                self.assertEqual(initial.count(welcome.CONSENT_QUESTION), 1)
                dm_count = self.member.send.await_count
                if action == "skip":
                    await view.skip.callback(self.action)
                    edited = self.action.response.edit_message.await_args.kwargs
                else:
                    if action == "save":
                        await view.save.callback(self.action)
                    elif action == "timeout":
                        await view.on_timeout()
                    else:
                        await self.on.open_private(self.private)
                    edited = view.message.edit.await_args.kwargs
                self.assertEqual(set(edited), {"view"})
                self.assertFalse(edited["view"].is_dispatchable())
                left = words(edited["view"])
                self.assertEqual(self.member.send.await_count, dm_count)
                for phrase in ("DeepSeek", "20 posts", "30 minutes", "3 minutes", "**stop**",
                               "other members", "display name", "times", "join notice",
                               "one minute", "**no reply**", "#roles", "silence, one emoji or a short line",
                               "**Reply**", "name anywhere", "ping off"):
                    self.assertIn(phrase, initial)
                    self.assertIn(phrase, left)

    async def test_reopening_badges_does_not_repeat_chat_guide(self):
        await self.on.prepare(self.guild)
        self.assertNotIn(welcome.CHAT_GUIDE, words(await self.open_picker()))
        await self.on.open_private(self.private)
        view = self.private.edit_original_response.await_args.kwargs["view"]
        self.assertNotIn(welcome.CHAT_GUIDE, words(view))
        self.assertIn(welcome.CONSENT_QUESTION, words(view))
        await view.skip.callback(self.private)
        self.assertNotIn("DeepSeek", words(self.private.response.edit_message.await_args.kwargs["view"]))

    async def test_first_welcome_form_off_by_default_then_explicit_yes_and_save(self):
        await self.on.prepare(self.guild)
        with patch.object(self.on.profiles, "read", wraps=self.on.profiles.read) as read:
            await self.on.send(self.member,joining=True)
            view = self.member.send.await_args.kwargs["view"]
            intro = words(view)
            self.assertIn("Off by default",intro)
            self.assertIn("1,000 UTF-8 bytes",intro)
            self.assertIn("in public chat and in DMs",intro)
            self.assertLess(view.content_length(),4000)
            self.assertEqual(view.pending.content,welcome.UNSAVED)
            self.assertIsNone(view.consent)
            await self.choose(view,1,"AI Creator","AI Research")
            await view.allow_memory.callback(self.action)
            self.assertTrue(view.consent)
            self.assertTrue(view.allow_memory.emoji)
            self.assertFalse(view.decline_memory.emoji)
            self.assertIn("Not saved yet: 📝 **Yes, remember**",view.pending.content)
            self.assertEqual([o.label for o in menu_of(view,1).options if o.default],["AI Research","AI Creator"])
            read.assert_not_called()
        self.assertFalse(self.on.profiles._path(self.member.id).exists())
        await view.save.callback(self.action)
        self.assertTrue(self.on.profiles.read(self.member.id).enabled)
        self.assertIn("Profile on",words(view.message.edit.await_args.kwargs["view"]))
        self.assertEqual({role.name for role in self.member.add_roles.await_args.args},{"AI Creator","AI Research"})
        self.assertEqual(set(welcome._read()),set(welcome.COLORS))
        self.assertEqual(self.member.send.await_count,1)

    async def test_skip_expire_or_badges_alone_do_not_turn_on_memory(self):
        await self.on.prepare(self.guild)
        for action in ("skip","timeout","badges","no","untoggle","reopened"):
            with self.subTest(action=action):
                view = await self.open_picker()
                if action!="badges":
                    await view.allow_memory.callback(self.action)
                if action=="skip":
                    await view.skip.callback(self.action)
                elif action=="timeout":
                    await view.on_timeout()
                elif action=="reopened":
                    new = await self.open_picker()
                    await view.save.callback(self.action)
                    new.finish()
                else:
                    if action=="no":
                        await view.decline_memory.callback(self.action)
                        self.assertIs(view.consent,False)
                    if action=="untoggle":
                        await view.allow_memory.callback(self.action)
                        self.assertIsNone(view.consent)
                    if action=="badges":
                        await self.choose(view,0,"University Student")
                    await view.save.callback(self.action)
                self.assertFalse(self.on.profiles._path(self.member.id).exists())

    async def test_existing_member_private_reopen_pause_and_skip(self):
        await self.on.prepare(self.guild)
        await self.on.open_private(self.private)
        view = self.on._active[self.member.id]
        await view.allow_memory.callback(self.private)
        await view.save.callback(self.private)
        self.on.profiles.manage(self.member.id,"set","I like tea")
        self.assertTrue(self.on.profiles.read(self.member.id).enabled)
        view = await self.open_picker()
        await view.decline_memory.callback(self.action)
        await view.skip.callback(self.action)
        self.assertTrue(self.on.profiles.read(self.member.id).enabled)
        view = await self.open_picker()
        await view.decline_memory.callback(self.action)
        await view.save.callback(self.action)
        card = self.on.profiles.read(self.member.id)
        self.assertFalse(card.enabled)
        self.assertEqual(card.text,"I like tea")
        self.member.add_roles.assert_not_awaited()
        self.member.remove_roles.assert_not_awaited()

    async def test_stale_survey_and_other_people_cannot_reenable_after_deletion(self):
        await self.on.prepare(self.guild)
        view = await self.open_picker()
        await view.allow_memory.callback(self.action)
        intruder = NS(user=NS(id=77,bot=False),guild_id=None,response=AsyncMock())
        self.assertFalse(await view.interaction_check(intruder))
        await view.save.callback(intruder)
        self.assertFalse(self.on.profiles.read(self.member.id).enabled)
        self.on.profiles.manage(self.member.id,"delete")
        await view.save.callback(self.action)
        self.assertFalse(self.on.profiles.read(self.member.id).enabled)
        self.assertIn("changed while this form was open",words(view.message.edit.await_args.kwargs["view"]))

    async def test_one_click_skip_empty_submit_and_timeout_do_not_change_roles(self):
        await self.on.prepare(self.guild)
        self.member.roles = self.roles.copy()
        view = await self.open_picker()
        self.assertEqual(view.skip.label, "Skip all")
        await self.choose(view, 1, "none")
        await self.choose(view, 3, "private")
        await view.skip.callback(self.action)
        self.action.response.edit_message.assert_awaited_once()
        view = await self.open_picker()
        await view.save.callback(self.action)
        view = await self.open_picker()
        await view.on_timeout()
        self.assertFalse(self.on._active)
        self.member.add_roles.assert_not_awaited()
        self.member.remove_roles.assert_not_awaited()

    async def test_changed_roles_and_overwrites_rejected(self):
        await self.on.prepare(self.guild)
        target = self.roles[0]
        self.channels.append(NS(overwrites={discord.Object(id=target.id): object()}))
        self.assertFalse(self.on.ready(self.guild))
        await self.on._apply(self.guild, self.member.id, set(), {0: {"University Student"}})
        self.channels.clear()
        for attr, bad in (("permissions", discord.Permissions(administrator=True)), ("managed", True),
                          ("mentionable", True), ("name", "Admin"), ("is_assignable", lambda: False)):
            with patch.object(target, attr, bad):
                self.assertFalse(self.on.ready(self.guild))
                await self.on._apply(self.guild, self.member.id, {"University Student"}, {0: set()})
                await self.on._apply(self.guild, self.member.id, set(), {0: {"University Student"}})
        await self.on._apply(self.guild, self.member.id, set(), {0: {"Admin"}})
        self.member.add_roles.assert_not_awaited()
        self.member.remove_roles.assert_not_awaited()

    async def test_only_originating_member_in_dm(self):
        view = await self.open_picker()
        self.action.guild_id = settings.GUILD_ID
        self.assertFalse(await view.interaction_check(self.action))
        self.action.guild_id = None
        self.action.user = NS(id=999)
        self.assertFalse(await view.interaction_check(self.action))
        self.action.user = self.member
        self.guild.get_member.return_value = None
        self.guild.fetch_member.side_effect = discord.DiscordException()
        self.assertFalse(await view.interaction_check(self.action))
        self.guild.id = 999
        self.assertFalse(await self.on.send(self.member))
        await self.on.prepare(self.guild)
        self.guild.create_role.assert_not_awaited()
        self.assertFalse(await view.interaction_check(self.action))

    async def test_ephemeral_channel_works_with_closed_dms_and_can_save(self):
        await self.on.prepare(self.guild)
        self.member.send.side_effect = discord.DiscordException()
        self.member.roles = [r for r in self.roles if r.name == "University Student"]
        msg = await self.on.open_private(self.private)
        self.guild.fetch_member.assert_awaited_once_with(self.member.id)
        self.member.send.assert_not_awaited()
        self.private.edit_original_response.assert_awaited_once()
        view = self.private.edit_original_response.await_args.kwargs["view"]
        self.assertIs(msg, view.message)
        self.assertIs(self.on._active[self.member.id], view)
        self.assertEqual(view.original, {"University Student"})
        self.assertLess(view.timeout, 900)
        self.assertTrue(await view.interaction_check(self.private))
        self.action = self.private
        await self.choose(view, 3, "Neutral")
        await view.save.callback(self.private)
        self.member.add_roles.assert_awaited_once()
        self.assertEqual(self.member.add_roles.await_args.args[0].name, "Neutral")
        self.member.remove_roles.assert_not_awaited()
        self.assertFalse(self.on._active)
        msg.edit.assert_awaited_once()
        self.assertFalse(msg.edit.await_args.kwargs["view"].is_dispatchable())
        self.assertIn("Done!", words(msg.edit.await_args.kwargs["view"]))

    async def test_ephemeral_open_rejects_wrong_location_user_and_unready(self):
        self.assertIsNone(await self.on.open_private(self.private))
        self.assertIn("available", self.private.edit_original_response.await_args.kwargs["content"])
        await self.on.prepare(self.guild)
        for field, value in (("guild_id", 101), ("guild_id", None), ("channel_id", 202),
                             ("user", NS(id=7, bot=True)), ("user", NS(id=0, bot=False))):
            with patch.object(self.private, field, value):
                self.assertIsNone(await self.on.open_private(self.private))
                self.assertIsNone(self.private.edit_original_response.await_args.kwargs["view"])
        self.guild.fetch_member.assert_not_awaited()
        mismatch = NS(id=42, bot=False, guild=self.guild)
        self.guild.fetch_member.side_effect = [mismatch, discord.DiscordException()]
        for _ in range(2):
            self.assertIsNone(await self.on.open_private(self.private))
            self.assertIsNone(self.private.edit_original_response.await_args.kwargs["view"])
        self.member.send.assert_not_awaited()
        self.assertFalse(self.on._active)

    async def test_ephemeral_checks_and_timeout(self):
        await self.on.prepare(self.guild)
        msg = await self.on.open_private(self.private)
        view = self.on._active[self.member.id]
        self.assertFalse(await view.interaction_check(self.action))
        for field, value in (("guild_id", 99), ("channel_id", 31), ("user", NS(id=77, bot=False)),
                             ("user", NS(id=self.member.id, bot=True))):
            with patch.object(self.private, field, value):
                self.assertFalse(await view.interaction_check(self.private))
                self.assertTrue(self.private.response.send_message.await_args.kwargs["ephemeral"])
        view.deadline -= 30
        self.assertTrue(await view.interaction_check(self.private))
        self.assertLessEqual(view.timeout, 810)
        view.deadline -= 811
        self.assertFalse(await view.interaction_check(self.private))
        await view.on_timeout()
        self.assertFalse(self.on._active)
        self.assertIn("expired", words(msg.edit.await_args.kwargs["view"]))
        self.member.add_roles.assert_not_awaited()
        self.member.remove_roles.assert_not_awaited()

    async def test_dm_and_ephemeral_reopen_invalidate_only_older_picker(self):
        await self.on.prepare(self.guild)
        old = await self.open_picker()
        self.assertFalse(await old.interaction_check(self.private))
        await self.on.open_private(self.private)
        new = self.on._active[self.member.id]
        self.assertTrue(old.is_finished())
        self.assertFalse(await old.interaction_check(self.action))
        self.assertTrue(await new.interaction_check(self.private))
        await self.open_picker()
        self.assertTrue(new.is_finished())
        self.assertFalse(await new.interaction_check(self.private))
        self.member.add_roles.assert_not_awaited()
        self.member.remove_roles.assert_not_awaited()

    async def test_ephemeral_failure_never_falls_back_to_dm(self):
        await self.on.prepare(self.guild)
        self.private.edit_original_response.side_effect = discord.DiscordException()
        self.assertIsNone(await self.on.open_private(self.private))
        self.member.send.assert_not_awaited()
        self.assertFalse(self.on._active)

    async def test_missing_permissions_or_closed_dms(self):
        self.guild.me.guild_permissions.manage_roles = False
        await self.on.prepare(self.guild)
        self.guild.create_role.assert_not_awaited()
        self.member.send.side_effect = discord.DiscordException()
        self.assertFalse(await self.on.send(self.member))
        self.assertFalse(self.on._active)


if __name__ == "__main__":
    unittest.main()
