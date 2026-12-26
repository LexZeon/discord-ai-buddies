"""Six club mascots. Direct replies and a skippable welcome for new members."""

import asyncio
from collections import deque
from dataclasses import dataclass
from datetime import datetime
import re
import random
import time

import aiohttp
import discord

import brain
import buddies
import cast
import chat_tools
import digest
import greetings
import identity
import member_log
import morning
import name_call
import profiles
import nearby
import news
import outage
import settings
import short_chat
import welcome
import followup
import unanswered
import visibility
import yuki
import quiet_channels
import role_panel
import reaction_roles


def _guest_context(visible,guest_line=""):
    """Split the final visible text once. Only share independently safe parts."""
    contribution=""
    if guest_line and visible.endswith(guest_line):
        contribution=visible[:-len(guest_line)].strip()
        visible=guest_line
    else:
        guest_line=""
    if not visible or followup.private_text(followup.assistant_excerpt(visible)):
        return "",""
    if contribution and followup.private_text(followup.assistant_excerpt(contribution)):
        contribution=""
    return guest_line or nearby.bot_excerpt(visible),nearby.bot_excerpt(contribution,limit=400) if contribution else ""


def _can_reply(channel):
    """Check the posting account, including the distinct forum reply permission."""
    if not isinstance(channel, (discord.TextChannel, discord.Thread)):
        return True  # DMs and other message surfaces have their own admission checks.
    if channel.guild.id != settings.GUILD_ID or not channel.guild.me:
        return False
    thread = isinstance(channel, discord.Thread)
    if thread and (channel.archived or channel.locked):
        return False
    try:
        access = channel.permissions_for(channel.guild.me)
    except discord.ClientException:
        return False  # A forum post can arrive before its parent is cached.
    return (access.view_channel and access.read_message_history and
            (access.send_messages_in_threads if thread else access.send_messages))


def _can_react_here(message):
    """Only ordinary public text chat gets unsolicited social replies."""
    return (nearby.public_room(message) and _can_reply(message.channel)
            and message.channel.permissions_for(message.guild.default_role).send_messages)


def _replied_buddy(message):
    """A Discord reply targets its author even when the reply ping is disabled."""
    ref = getattr(message, "reference", None)
    if (not ref or getattr(message,"type",None)!=discord.MessageType.reply
            or getattr(ref,"type",discord.MessageReferenceType.default)!=discord.MessageReferenceType.default
            or getattr(ref,"channel_id",None)!=message.channel.id
            or getattr(ref,"guild_id",None) not in (None,settings.GUILD_ID)):
        return None
    parent = getattr(ref,"resolved",None) or getattr(ref,"cached_message",None)
    if (not parent or getattr(parent,"webhook_id",None) is not None
            or getattr(getattr(parent,"channel",None),"id",None)!=message.channel.id
            or getattr(getattr(parent,"guild",None),"id",None)!=settings.GUILD_ID
            or getattr(parent,"id",None)!=getattr(ref,"message_id",None)):
        return None
    author = getattr(parent,"author",None)
    if author and author.bot and author.id in settings.APP_IDS:
        return settings.APP_IDS.index(author.id)
    return None


def _invite(bot_id):
    badges = bool(settings.ROLES_CHANNEL_ID and bot_id == settings.APP_IDS[0])
    permissions = discord.Permissions(
        view_channel=True, send_messages=True, read_message_history=True,
        send_messages_in_threads=True, manage_roles=badges, add_reactions=badges,
        embed_links=badges,
    )
    return discord.utils.oauth_url(
        bot_id, permissions=permissions, scopes=("bot",),
        guild=discord.Object(id=settings.GUILD_ID), disable_guild_select=True,
    )


@dataclass(frozen=True)
class PublicTurn:
    when: float
    mid: int
    user: int
    voice: int
    question: str
    answer: str


BUSY = "Lots of chats at once right now. Try me again in a minute."


class Squad:
    """Call run and stop from the same loop. notify receives a zero-based bot index."""

    def __init__(self, notify):
        self.notify = notify
        self._has_key = False
        self._jobs = []
        self._handlers = set()
        self._dedicated = set()
        self._recent = deque()
        self._cache = {}
        self._attempts = {}
        self._brief_lock = asyncio.Lock()
        self._closing = False
        self._welcome = None
        self._panel = None
        self._boards = None
        self._morning = None
        self._welcome_last = {}
        self.follow = followup.FollowUps()
        self._speaker = {}
        self._topics = {}  # Last posted reply per voice for the current member only. Never DMs.
        self._forget_after = {}
        self._interrupted = {}
        self._checks = deque()
        self._checking = set()
        self._name_turns = {}
        self._name_checks = deque()
        self._listeners = {}
        self._redirects = {}  # Same human event may arrive via six clients.
        self._greeter = greetings.Greeter(_can_reply)
        self._member_log = member_log.Log()
        self._yuki = yuki.Preferences()
        self._profiles = profiles.Store()
        self._studies, self._study_lock = set(), asyncio.Lock()
        self._sight = visibility.Sight(self._withdraw)
        self._auto = unanswered.Unanswered(self._auto_reply)
        self._answered = deque(maxlen=300)  # Discord may deliver one event to an account twice.
        self._bursts = {}  # Private messages that wait for the reply before them.
        self._busy_until = 0
        self._channels = quiet_channels.Channels()
        self._outage = outage.Notes()
        self.model_state = lambda word: None  # The host may keep whether DeepSeek accepts requests.

    async def run(self, values):
        if not settings.GUILD_ID:
            raise settings.ConfigError("Select one Discord server before connecting.")
        if self._jobs:
            raise RuntimeError("机器人已经在运行")
        key, *tokens = values
        self._closing = False
        self._has_key = bool(key.strip())
        async with aiohttp.ClientSession() as session:
            self._session = session
            self._model = brain.DeepSeek(session, key)
            self._voices = [brain.Conversation(self._model.complete, voice=i, tool_calls=True)
                            for i in range(len(cast.NAMES))]
            purge = asyncio.create_task(self._purge_idle())
            watch = asyncio.create_task(self._watch_forever())
            seen = set()
            try:
                for i, value in enumerate(tokens[:len(self._voices)]):
                    token = value.strip()
                    if not token:
                        self.notify(i, "未配置独立账号")
                    elif token in seen:
                        self.notify(i, "重复的机器人令牌，已跳过")
                    else:
                        seen.add(token)
                        self._jobs.append(asyncio.create_task(self._connect(i, token)))
                await asyncio.gather(*self._jobs, return_exceptions=True)
            finally:
                purge.cancel()
                watch.cancel()
                await asyncio.gather(purge, watch, return_exceptions=True)
                await self.stop()
                self._jobs.clear()
                self._dedicated.clear()
                self._recent.clear()
                self._voices.clear()
                self._model = self._session = None

    async def _purge_idle(self):
        # Expire old conversations even when no new messages arrive.
        while True:
            await asyncio.sleep(60)
            self.follow.purge()
            self._greeter.purge()
            self._sight.purge()
            self._welcome_last = {k:v for k,v in self._welcome_last.items() if v>time.monotonic()}
            self._speaker = {k:v for k,v in self._speaker.items() if v[2]>time.monotonic()-180}
            self._redirects = {cid:mid for cid,mid in self._redirects.items() if cid in self._speaker}
            cutoff = time.monotonic()-1800
            self._topics = {k:[v for v in turns if v.when>cutoff]
                            for k,turns in self._topics.items() if turns and turns[-1].when>cutoff}
            self._interrupted = {k:v for k,v in self._interrupted.items() if v[1]>time.monotonic()}
            self._forget_after = {k:v for k,v in self._forget_after.items() if v[1]>time.monotonic()}
            for voice in self._voices:
                voice.purge()

    @property
    def _refused(self):
        """Why DeepSeek turns every request down right now, or an empty value."""
        return getattr(self._model, "refused", None)

    async def _watch_forever(self):
        minute = 0
        while True:
            await asyncio.sleep(60)
            try:
                await self._watch_model(minute)
            except Exception:
                self.notify(0, "没能查看 DeepSeek 的状态")  # Never the end of the watch.
            minute += 1

    async def _watch_model(self, minute):
        """Notice an empty account before a member does, and tell the owner once."""
        if not self._has_key or not self._model:
            return
        if minute % outage.CHECK == 0:
            await self._model.credit()
        reason = self._refused
        if reason is None:
            return
        self.model_state(outage.WORDS[reason])
        if not reason:
            self._outage.works()
        elif self._outage.due(reason) and await self._tell_owner(outage.OWNER[reason]):
            self._outage.told(reason)

    async def _tell_owner(self, text):
        for i in sorted(self._listeners):
            client = self._listeners[i]
            guild = client.get_guild(settings.GUILD_ID) if client.is_ready() else None
            if not guild:
                continue
            try:
                owner = client.get_user(guild.owner_id) or await client.fetch_user(guild.owner_id)
                await owner.send(text, allowed_mentions=discord.AllowedMentions.none(), suppress_embeds=True)
                return True
            except (discord.DiscordException, aiohttp.ClientError, OSError, asyncio.TimeoutError):
                continue
        return False

    async def stop(self):
        self._closing = True
        try:
            self._sight.save()
        except OSError:
            pass  # Only costs the characters some nearby context after a restart.
        self._greeter.clients.clear()
        for turn in self._name_turns.values():
            turn.cancelled = True
        self._name_turns.clear()
        await self._auto.close()
        tasks = [t for t in (*self._jobs, *self._handlers) if not t.done()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _connect(self, i, token):
        self.notify(i, "正在连接 Discord…")
        modes = [(True,False),(False,False)]
        if i == 0 and (settings.GENERAL_CHANNEL_ID or settings.ROLES_CHANNEL_ID):
            modes = [(True,True),(True,False),(False,True),(False,False)]
        attempts = 0
        while modes and not self._closing:
            names, members = modes[0]
            began, longest = time.monotonic(), 60
            try:
                await self._serve(i, token, names, members)
                return
            except discord.PrivilegedIntentsRequired:
                modes.pop(0)
                if not modes:
                    self.notify(i, "Discord 拒绝连接，请检查机器人权限")
                    return
                self.notify(i, "正在检查可用的 Discord 功能")
                continue
            except discord.LoginFailure:
                self.notify(i, "登录失败，请核对机器人令牌")
                return
            except discord.HTTPException as exc:
                if exc.status not in (408, 429) and not 500 <= exc.status < 600:
                    self.notify(i, "Discord 拒绝连接，请检查账号和权限")
                    return
            except (aiohttp.ClientSSLError, aiohttp.InvalidURL):
                self.notify(i, "连接验证失败，请检查网络设置")
                return
            except discord.ConnectionClosed:
                # Discord.py reconnects by itself after every other close code.
                self.notify(i, "Discord 拒绝连接，请核对机器人令牌和权限")
                return
            except (aiohttp.ClientConnectionError, asyncio.TimeoutError, OSError):
                pass
            except Exception:
                longest = 300  # Keep trying, but stay far below Discord's daily limit for logins.
            finally:
                self._dedicated.discard(i)
                self._listeners.pop(i, None)
                self._greeter.clients.pop(i, None)
                if i == 0:
                    self._greeter.watching = False
            if self._closing:
                return
            # discord.py resumes a running gateway. This path covers transient
            # failures before login and a client which has already shut down.
            if time.monotonic() - began > 600:
                attempts = 0
            delay = min(3 * 2 ** min(attempts, 7), longest) + i * 0.4
            attempts += 1
            self.notify(i, f"网络中断 · {delay:.0f} 秒后重试")
            await asyncio.sleep(delay)
            if not self._closing:
                self.notify(i, "正在重新连接…")

    async def _serve(self, i, token, names, members):
        intents = discord.Intents.none()
        intents.guilds = intents.guild_messages = intents.dm_messages = True
        intents.message_content = names
        intents.guild_reactions = bool(i == 0 and settings.ROLES_CHANNEL_ID)
        intents.members = members
        client = discord.Client(intents=intents, max_messages=None,
                                member_cache_flags=discord.MemberCacheFlags.none(), chunk_guilds_at_startup=False,
                                allowed_mentions=discord.AllowedMentions.none())
        client.add_view(visibility.Ask(self._choose_sight))
        if i==0:
            self._welcome = welcome.Onboarding(client, profile_store=self._profiles, sight=self._sight)
            self._panel = role_panel.Entry(self._welcome)
            self._boards = reaction_roles.Boards(self._welcome)
            self._morning = morning.Schedule(client, self._brief)

        ready_status = ""

        def register():
            # Join notices work even when the client is in mentions-only mode.
            self._greeter.clients[i] = client
            if names:
                self._listeners[i] = client

        def unregister():
            for pool in (self._listeners, self._greeter.clients):
                if pool.get(i) is client:
                    pool.pop(i, None)

        @client.event
        async def on_disconnect():
            unregister()
            if not self._closing and ready_status and i in self._dedicated:
                self.notify(i, "连接中断 · 等待恢复")

        @client.event
        async def on_resumed():
            if (self._closing or not ready_status or not client.user or i not in self._dedicated
                    or client.user.id != settings.APP_IDS[i] or not client.get_guild(settings.GUILD_ID)):
                return
            register()
            self.notify(i, ready_status)

        @client.event
        async def on_ready():
            nonlocal ready_status
            if self._closing:
                return
            if not client.user or not settings.bind(i, client.user.id):
                self.notify(i, "令牌与角色不符，请核对")
                await client.close()
                return
            if not client.get_guild(settings.GUILD_ID):
                unregister()
                self._dedicated.discard(i)
                self.notify(i, "请邀请到已配置的服务器", _invite(client.user.id))
                return
            self._dedicated.add(i)
            register()
            mode = "名字、@、私信" if names else "@ 和私信"
            if i == 0 and settings.ROLES_CHANNEL_ID:
                guild = client.get_guild(settings.GUILD_ID)
                prepared = self._welcome.ready(guild)
                channel = client.get_channel(settings.ROLES_CHANNEL_ID)
                if (not prepared and isinstance(channel, discord.TextChannel)
                        and channel.guild.id == guild.id and self._welcome.first_setup(guild)):
                    self.notify(i, "正在准备自选身份牌")
                    await self._welcome.prepare(guild)
                    prepared = self._welcome.ready(guild)
                mode += " · "+(("入群问卷" if members else "手动问卷") if prepared else "待配置身份牌")
                if prepared and not await self._panel.ensure():
                    mode += " · 检查 #roles"
                elif prepared:
                    self.notify(i, "在线 · 正在准备表情选牌")
                    if not await self._boards.ensure():
                        mode += " · 检查添加反应权限"
                if not self._sight.ready(guild) and not await self._sight.prepare(guild):
                    mode += " · 检查可见身份组"
            if i == 0:
                self._greeter.watching = members
                if members:
                    track(catch_up(client.get_guild(settings.GUILD_ID)))
            ready_status = f"在线 · {mode}" + ("" if self._has_key else " · 缺少密钥")
            self.notify(i, ready_status)

        async def reaction(event, added):
            if not settings.ROLES_CHANNEL_ID or i != 0 or self._closing or client is not self._welcome.client:
                return
            task = asyncio.current_task()
            self._handlers.add(task)
            try:
                await self._boards.handle(event, added)
            except (discord.DiscordException, OSError, ValueError):
                self.notify(i, "表情选牌未完成，请检查身份组设置")
            finally:
                self._handlers.discard(task)

        @client.event
        async def on_raw_reaction_add(event):
            await reaction(event, True)

        @client.event
        async def on_raw_reaction_remove(event):
            await reaction(event, False)

        def track(work):
            task = asyncio.create_task(work)
            self._handlers.add(task)
            task.add_done_callback(self._handlers.discard)

        def alive():
            return bool(not self._closing and i == 0 and client is self._welcome.client
                        and client.user and client.user.id == settings.APP_IDS[0])

        def record(event, uid, when, **more):
            if not (settings.GENERAL_CHANNEL_ID or settings.ROLES_CHANNEL_ID):
                return  # No join features, so there is nothing to keep.
            try:
                getattr(self._member_log, event)(uid, when, **more)
            except OSError:
                self.notify(i, "成员进出记录没有保存，请检查磁盘空间")

        async def welcome_in(member, since):
            """Greet a newcomer once they are past Discord's own questions and can talk."""
            door = self._greeter.open(member.id, alive)
            try:
                inside = await self._greeter.wait(door, member, since)
                if inside is None:
                    return
                record("entered", inside.id, time.time())

                # A closed DM or a missing badge permission must not block the greeting.
                async def picker():
                    if settings.ROLES_CHANNEL_ID and self._welcome.ready(inside.guild):
                        await self._welcome.send(inside, joining=True)

                results = await asyncio.gather(picker(), self._greeter.fallback(inside.id),
                                               return_exceptions=True)
                if any(isinstance(result, Exception) for result in results):
                    self.notify(i, "入群欢迎未全部完成，请检查 #general 和身份组权限")
            finally:
                self._greeter.shut(member.id, door)

        async def catch_up(guild):
            """After a restart: who left meanwhile, and who is still answering?"""
            for row in self._member_log.staying():
                uid = row["id"]
                if not alive() or self._greeter.at_door(uid):
                    continue
                try:
                    member = await guild.fetch_member(uid)
                except discord.NotFound:
                    record("left", uid, time.time(), late=True)
                    continue
                except (discord.DiscordException, aiohttp.ClientError, OSError, asyncio.TimeoutError):
                    continue
                if (row["ok"] is None and time.time() - row["in"] < self._greeter.PATIENCE
                        and not self._greeter.at_door(uid)):
                    track(welcome_in(member, row["in"]))

        @client.event
        async def on_member_join(member):
            if not alive() or member.bot or member.guild.id != settings.GUILD_ID:
                return
            since = (getattr(member, "joined_at", None) or discord.utils.utcnow()).timestamp()
            record("joined", member.id, since)
            if not self._greeter.first_join(member):
                return
            task = asyncio.current_task()
            self._handlers.add(task)
            try:
                await welcome_in(member, since)
            finally:
                self._handlers.discard(task)

        @client.event
        async def on_raw_member_remove(event):
            if alive() and event.guild_id == settings.GUILD_ID and not event.user.bot:
                record("left", event.user.id, time.time())
                self._greeter.left(event.user.id)

        @client.event
        async def on_guild_join(guild):
            if guild.id == settings.GUILD_ID:
                await on_ready()

        @client.event
        async def on_guild_remove(guild):
            if guild.id == settings.GUILD_ID:
                self._dedicated.discard(i)
                unregister()
                self.notify(i, "已离开服务器", _invite(client.user.id))

        @client.event
        async def on_raw_message_delete(event):
            if event.guild_id == settings.GUILD_ID:
                self._removed(event.channel_id, event.message_id)

        @client.event
        async def on_raw_bulk_message_delete(event):
            if event.guild_id == settings.GUILD_ID:
                for mid in event.message_ids:
                    self._removed(event.channel_id, mid)

        @client.event
        async def on_raw_message_edit(event):
            # Discord also sends this when it adds a link preview. Only a real edit has a time.
            if event.guild_id == settings.GUILD_ID and event.data.get("edited_timestamp"):
                self._removed(event.channel_id, event.message_id)

        @client.event
        async def on_message(message):
            if self._closing or client.user is None or client.user.id != settings.APP_IDS[i]:
                return
            task = asyncio.current_task()
            self._handlers.add(task)
            try:
                if message.guild is None:
                    if (not isinstance(message.channel, discord.DMChannel)
                            or message.author.bot or message.webhook_id is not None):
                        return
                    # Cross-server installs do not entitle their users to this club's key.
                    # Check live membership, even for a previously verified DM session.
                    club = client.get_guild(settings.GUILD_ID)
                    if not club or club.id != settings.GUILD_ID:
                        return
                    try:
                        member = await club.fetch_member(message.author.id)
                    except (discord.DiscordException, asyncio.TimeoutError, OSError):
                        return
                    if member.id != message.author.id or member.bot:
                        return
                    if (not self._sight.member(member, message.id)
                            and not self._private_control(i, client.user.id, message)):
                        await self._offer_sight(message, member)
                        return
                elif not self._admits(message):
                    # One account asks, or six copies of this event would.
                    if i == 0 and self._calls_us(message):
                        await self._offer_sight(message, message.author)
                    return
                await self._handle(i, client.user.id, names, message)
            except discord.Forbidden:
                self.notify(i, "请检查发言和历史权限")
            except discord.NotFound:
                pass  # The source message was removed.
            except Exception:
                self.notify(i, "回复失败，请检查连接和频道权限")
            finally:
                self._handlers.discard(task)

        async with client:
            schedule = asyncio.create_task(self._morning.run()) if i == 0 else None
            try:
                await client.start(token)
            finally:
                if schedule:
                    schedule.cancel()
                    await asyncio.gather(schedule, return_exceptions=True)

    def _admits(self, message):
        """The single gate for server messages. An invisible member's post goes no further."""
        author = message.author
        if (author.bot or message.webhook_id is not None
                or getattr(message, "type", None) == discord.MessageType.new_member):
            return True  # No member text. The later steps handle or drop these.
        return message.guild.id == settings.GUILD_ID and self._sight.admit(message)

    @staticmethod
    def _calls_us(message):
        """A local text match, only used to decide whether to show the one-time question."""
        return (message.guild.id == settings.GUILD_ID and not followup.opted_out(message.content)
                and bool(cast.mentioned(message.content) or _replied_buddy(message) is not None
                         or any(u.id in settings.APP_IDS for u in message.mentions)))

    def _private_control(self, i, bot_id, message):
        """By DM an invisible member can still open the role picker and view, pause or erase their note."""
        target = cast.addressed(message.content, bot_id, {u.id for u in message.mentions}, i, self._dedicated)
        voice, question = target or (i, message.content)
        control = profiles.command(question)
        if control:
            return control[0] in ("view", "off", "delete")
        command = question.casefold().strip(" \t\r\n。！？!?.,，")
        return i == voice == 0 and (command in ("roles", "身份", "问卷", "setup roles")
                                    or self._asks_log(message.author.id, command))

    def _asks_log(self, user, command):
        if command not in member_log.COMMANDS or not self._welcome:
            return False
        guild = self._welcome.client.get_guild(settings.GUILD_ID)
        return bool(guild and user == guild.owner_id)

    async def _offer_sight(self, message, member):
        guild = self._welcome.client.get_guild(settings.GUILD_ID) if self._welcome else None
        if guild and self._sight.ready(guild):
            await self._sight.offer(message, member, self._choose_sight,
                                    public_reply=message.guild is not None and _can_reply(message.channel))

    async def _choose_sight(self, user, visible, stamp):
        guild = self._welcome.client.get_guild(settings.GUILD_ID) if self._welcome else None
        if self._closing or not guild:
            return False, "Koko isn’t connected right now. Please try again in a minute."
        return await self._sight.choose(guild, user, visible, stamp)

    def _withdraw(self, user, mid):
        """Drop everything live about one member. Their saved note and preferences stay as they are."""
        self.follow.forget(user)
        self._topics = {k:v for k,v in self._topics.items() if v and v[-1].user!=user}
        self._forget_after[user] = (mid, time.monotonic()+nearby.SECONDS)
        # Forget even during a cooldown, including in-flight conversations.
        for conversation in getattr(self, "_voices", ()):
            conversation.forget(user)

    def _removed(self, channel, mid):
        """Someone edited or deleted a post. Unless a visible member wrote it, nobody else's chat may change."""
        if self._sight.admitted(mid):
            self._cancel_message(channel, mid)
            return
        for (cid,_),turn in self._name_turns.items():
            if cid==channel and turn.invitation_id==mid:
                turn.cancelled = True
        # The post itself may still be on its way. Leave a mark so that nobody answers it.
        key = (channel,mid)
        if key not in self._name_turns:
            self._name_turns[key] = name_call.Turn(0,None,claimed=True)
            asyncio.get_running_loop().call_later(65,self._name_turns.pop,key,None)

    def _cancel_message(self, channel, mid):
        self._auto.cancel(channel, mid)
        turn = self._name_turns.get((channel,mid))
        if turn:
            turn.cancelled = True
        for (cid,_),source in self._name_turns.items():
            if cid==channel and source.invitation_id==mid:
                source.cancelled=True
        stamp = time.monotonic()
        if mid >= self._interrupted.get(channel, (0,))[0]:
            self._interrupted[channel] = (mid, stamp+180)
        if any(t.mid==mid for t in self._topics.get(channel, ())):
            self._topics.pop(channel, None)
        last = self._speaker.get(channel)
        if last and last[0] == mid:
            self.follow.end(channel, last[1])

    def _current(self, cid, mid, user):
        return (self._speaker.get(cid, ())[:2] == (mid, user)
                and (not mid or self._interrupted.get(cid,(0,))[0] < mid))

    def _published(self, key, mid, voice, question, answer):
        cid, user = key
        if any(followup.private_text(item) or brain.sanitize(item) != item
               for item in (question, followup.assistant_excerpt(answer))):
            self._topics.pop(cid, None)
            return
        kept = [t for t in self._topics.get(cid, ()) if t.user==user and t.voice!=voice
                and time.monotonic()-t.when < 1800]
        snippet = answer if len(answer)<=420 else answer[:225]+" … "+answer[-190:]
        kept.append(PublicTurn(time.monotonic(),mid,user,voice,question[:280],snippet))
        self._topics[cid] = kept

    def _opinion_context(self, key, question, direct):
        if not followup.asks_opinion(question):
            return None
        cid, user = key
        who = cast.opinion_target(question)
        ttl = 1800 if direct or who is not None else 180
        for t in reversed(self._topics.get(cid, ())):
            if t.user!=user or time.monotonic()-t.when >= ttl:
                break
            if who is None or who==t.voice:
                return {"question":t.question,"speaker":cast.EN[t.voice],"answer":t.answer}
        return None

    def _last_buddy_answer(self, cid, user):
        """Only the same person's live conversation can resolve 'bring them in'."""
        topics = self._topics.get(cid)
        if topics:
            t = topics[-1]
            if (t.user==user and time.monotonic()-t.when<180
                    and self.follow.active(cid,user,t.voice)==t.voice):
                return t.answer
        return ""

    def _cooldown(self, user):
        now = time.monotonic()
        return max((brain.COOLDOWN-(now-t) for t,u in self._recent if u==user), default=0)

    async def _gather(self, key, voice, question):
        """Answer the private messages that came in during a reply together, not with silence.

        Only the first of them returns the text. The others return None.
        """
        waiting = self._bursts.get(key)
        if waiting is not None:
            waiting.append(question)
            return None
        lines = self._bursts[key] = [question]
        end = time.monotonic()+60
        try:
            while (not self._closing and time.monotonic()<end
                   and (key in self._voices[voice].inflight or self._cooldown(key[1])>0)):
                await asyncio.sleep(0.1)
        finally:
            del self._bursts[key]
        return "\n".join(lines)

    def _allowed(self, user):
        # Shared across all voices, including help and cached digests.
        now = time.monotonic()
        while self._recent and self._recent[0][0] <= now - 60:
            self._recent.popleft()
        if len(self._recent) >= 30 or any(u == user and now - t < brain.COOLDOWN for t, u in self._recent):
            return False
        self._recent.append((now, user))
        return True

    def _name_valid(self, message, turn):
        return (not self._closing and not turn.cancelled and message.author.id==turn.author
                and self._forget_after.get(turn.author,(-1,))[0] < message.id
                and _can_react_here(message))

    def _invite_valid(self, message, turn):
        """A public invitation belongs to its source, even in a busy channel."""
        return (turn is not None and not turn.superseded and turn.claimed
                and self._name_turns.get((message.channel.id,message.id)) is turn
                and self._name_valid(message,turn))

    def _track_name(self, message, active=None, *, claimed=False):
        # The tombstone prevents delayed gateway copies from doing the work
        # twice. Once claimed it holds no message, context, or task.
        key = (message.channel.id,message.id)
        turn = name_call.Turn(message.author.id,active,claimed=claimed)
        self._name_turns[key] = turn
        asyncio.get_running_loop().call_later(65,self._name_turns.pop,key,None)
        return turn

    async def _check_name(self, message, turn, candidates):
        """Fetch a single public snapshot, shared by the classifier and the winner."""
        excerpts = await self._nearby(message)
        if not self._name_valid(message,turn):
            return None, []
        selected = await name_call.decide(self._model.complete,buddies.normalize_ping(message.content),
                                          candidates,turn.active,excerpts)
        return selected, excerpts

    async def _resolve_name(self, message, index, candidates, called):
        cid, mid, user = message.channel.id, message.id, message.author.id
        key = (cid,mid)
        turn = self._name_turns.get(key)
        if turn is None:
            now = time.monotonic()
            while self._name_checks and self._name_checks[0]<=now-60:
                self._name_checks.popleft()
            if len(self._name_checks)>=30:
                return None
            self._name_checks.append(now)
            active = next((v for n in range(len(cast.EN))
                           if (v:=self.follow.active(cid,user,n)) is not None),None)
            turn = self._track_name(message,active)
            turn.task = asyncio.create_task(self._check_name(message,turn,candidates))
            self._handlers.add(turn.task)
            turn.task.add_done_callback(self._handlers.discard)
        if turn.claimed or turn.task is None or not self._name_valid(message,turn):
            return None
        selected, excerpts = await asyncio.shield(turn.task)
        if turn.claimed or not self._name_valid(message,turn):
            return None
        if selected is None and self._refused:
            # Nobody could decide. Let the named buddy try, so that the member hears why there is no answer.
            selected = cast.hailed(message.content)
        if selected is None:
            turn.claimed,turn.task = True,None
            return None
        # A requested handoff can pass the previous task to the new speaker.
        if not called and turn.active is not None and self._current(cid,mid,user):
            switch = buddies.request(message.content,self._last_buddy_answer(cid,user))
            if switch and switch.target==selected and self.follow.active(cid,user,turn.active)==turn.active:
                selected = turn.active
        if selected not in candidates and (not self._current(cid,mid,user)
                or self.follow.active(cid,user,index)!=selected):
            return None
        if index!=selected and not (index==0 and selected not in self._dedicated):
            return None
        turn.claimed, turn.task = True,None
        question = called[1] if called and called[0]==selected else message.content.strip()
        return (selected,question), excerpts, turn

    async def _handle(self, i, bot_id, names, message):
        if self._closing or (message.guild and message.guild.id != settings.GUILD_ID):
            return
        if getattr(message, "type", None) == discord.MessageType.new_member:
            await self._greeter.notice(message)
            return
        if message.guild and not message.author.bot:
            self._greeter.spoke(message.author.id)
        if message.guild and not _can_reply(message.channel):
            return
        if (names and self._listeners and self._has_key and getattr(message, "id", None)
                and message.guild and message.guild.id == settings.GUILD_ID
                and self._channels.enabled(message.channel)):
            eligible = (not message.author.bot and message.webhook_id is None
                        and not getattr(message, "attachments", ())
                        and not getattr(message, "stickers", ())
                        and unanswered.eligible_text(message.content))
            self._auto.observe(message, eligible)
        if message.author.bot or message.webhook_id is not None or not message.content.strip():
            return
        dm = isinstance(message.channel, discord.DMChannel) and message.guild is None
        if not dm and (not message.guild or message.guild.id != settings.GUILD_ID):
            return
        mentions = {u.id for u in message.mentions}
        target = cast.addressed(message.content, bot_id, mentions,
                                i, self._dedicated, names_enabled=names or dm)
        user, cid = message.author.id, message.channel.id
        key = (cid,user)
        name_turn = name_context = reply_voice = None
        if not dm:
            last = self._speaker.get(cid)
            mid = getattr(message, "id", 0)
            pending = self._name_turns.get((cid,mid))
            if mid and ((last and mid < last[0] and not pending) or mid <= self._interrupted.get(cid,(0,))[0]
                        or self._redirects.get(cid)==mid):
                return
            if pending is None:
                if mid and (not last or mid>last[0]):
                    for (ch,old),turn in self._name_turns.items():
                        if ch==cid and old<mid and turn.author==user:
                            turn.superseded=True
                if last and last[1] != user:
                    self.follow.end(cid,last[1])
                    self._topics.pop(cid, None)
                topics = self._topics.get(cid)
                if followup.stops(message.content) or (topics and topics[-1].user != user):
                    self._topics.pop(cid, None)
                self._speaker[cid] = (mid,user,time.monotonic())
            elif pending.claimed or pending.cancelled:
                return
            # Discord includes implicit reply pings in mentions. Only a real
            # inline tag takes precedence over the original bot's reply link.
            raw_tag = re.search(r"<@!?\d+>",message.content)
            if names and not raw_tag and mid:
                called = cast.called(message.content)
                if followup.stops(called[1] if called else message.content):
                    for (ch,old),turn in self._name_turns.items():
                        if ch==cid and old<mid and turn.author==user:
                            turn.cancelled=True
                reply_voice = _replied_buddy(message) if _can_react_here(message) else None
                if reply_voice is not None:
                    if i!=reply_voice or followup.opted_out(message.content):
                        return
                    name_turn=self._track_name(message,claimed=True)
                    target=(i,called[1] if called and called[0]==i else message.content.strip())
                elif (candidates:=cast.mentioned(message.content)) and self._has_key and (
                        pending or _can_react_here(message)) and not name_call.local(message.content,called):
                    self._auto.cancel(cid,mid)
                    if (not name_call.safe(message.content) or getattr(message,"attachments",())
                            or getattr(message,"stickers",()) or getattr(message,"role_mentions",())
                            or getattr(message,"mention_everyone",False)):
                        return
                    decision=await self._resolve_name(message,i,candidates,called)
                    if decision is None:
                        return
                    target,name_context,name_turn=decision
                    if not self._name_valid(message,name_turn):
                        return
        previous = self.follow.active(cid,user,i)
        continuing = False
        reaction = None
        plan=buddies.Plan()
        referent=None
        prior = None
        if not dm and names and nearby.public_room(message):
            words = buddies.normalize_ping(target[1] if target else message.content)
            if target:
                target=(target[0],words)
            if (not followup.opted_out(words) and not followup.private_text(words)
                    and not getattr(message,"attachments",()) and not getattr(message,"stickers",())
                    and not getattr(message,"role_mentions",()) and not getattr(message,"mention_everyone",False)
                    and brain.sanitize(words)==words.strip()):
                recent_answer=self._last_buddy_answer(cid,user)
                plan=buddies.Plan.read(words,recent_answer,i)
                if plan.intent==buddies.Intent.REFER and plan.choices:
                    t=self._topics[cid][-1]
                    referent={"speaker":cast.EN[t.voice],"question":t.question,"answer":t.answer}
        if (not dm and not name_turn and names and not mentions and not getattr(message,"reference",None)
                and not cast.called(message.content) and plan.explicit):
            requested = plan.target
            if requested is not None or previous is not None:
                # Let the current speaker hand the mic over. Without an active
                # exchange the requested bot can just answer the person directly.
                owner = next((j for j in self._listeners
                              if self.follow.active(cid,user,j) is not None),requested)
                if i!=owner:
                    return
                self._redirects[cid]=mid
                target=(i,words.strip())
                continuing=previous is not None
                name_turn=self._track_name(message,previous,claimed=True)
                remaining=self._cooldown(user)
                if remaining>0:
                    await asyncio.sleep(remaining+0.02)
                    if not self._invite_valid(message,name_turn):
                        return
        if target is None and not dm and i == yuki.INDEX and yuki.preference(message.content) is not None:
            ref = getattr(getattr(message, "reference", None), "resolved", None)
            addressed_yuki = getattr(getattr(ref, "author", None), "id", None) == bot_id
            if addressed_yuki or (previous == i and not mentions and not getattr(message, "reference", None)):
                target = (i, message.content.strip())
        if (target is None and previous is not None and names and not dm and not mentions
                and not getattr(message, "reference", None) and profiles.command(message.content)):
            target = (previous, message.content.strip())
        if dm and target is None:
            target = (i, message.content.strip())
        elif target is None and names and previous is not None and not dm:
            # Leave other people, other bots and reply threads alone.
            text = message.content.strip()
            ref = getattr(message, "reference", None)
            ref_user = getattr(getattr(getattr(ref,"resolved",None),"author",None),"id",None)
            if (mentions or cast.called(text) or (ref and ref_user != bot_id)
                    or followup.stops(text) or followup.opted_out(text)):
                if (not cast.called(text) and not mentions.intersection(settings.APP_IDS)):
                    self._topics.pop(cid, None)
                self.follow.end(cid,user)
                return
            if short_chat.candidate(text):
                # One decision belongs to the active buddy. Even silence, a
                # timeout or a new post must not lead to a later second ping.
                self._auto.cancel(cid,mid)
                self._redirects[cid] = mid
                if (not _can_react_here(message) or not unanswered.eligible_text(text)
                        or getattr(message,"attachments",()) or getattr(message,"stickers",())
                        or getattr(message,"role_mentions",()) or getattr(message,"mention_everyone",False)):
                    return
                turns = self._voices[previous].history.get(key,(None,[]))[1]
                reaction = followup.recent_exchange(turns)
                if not reaction:
                    return
            elif followup.quiet_ack(text):
                return
            if text.casefold() in ("forget","清空"):
                target = (previous,text)
            else:
                if not self._has_key:
                    return
                tick = time.monotonic()
                while self._checks and self._checks[0]<tick-60:
                    self._checks.popleft()
                if len(self._checks)>=20:
                    return
                remaining = self._cooldown(user)
                if remaining>0:
                    # A quick greeting may finish before the speaker's cooldown does.
                    # Keep the last follow-up, but recheck the conversation after waiting.
                    await asyncio.sleep(remaining + 0.02)
                    tick = time.monotonic()
                    if (not self._current(cid,mid,user) or self.follow.active(cid,user,i)!=previous
                            or self._closing or len(self._checks)>=20):
                        return
                turns = self._voices[previous].history.get(key,(None,[]))[1]
                self._checks.append(tick)
                pending = (key,mid)
                if pending in self._checking:
                    return
                self._checking.add(pending)
                try:
                    proceed = reaction is not None or bool(identity.intent(text)) or await followup.should_reply(
                        self._model.complete, turns, text)
                    if not proceed and self._refused and unanswered.eligible_text(text):
                        proceed = True  # The chat stopped working halfway. The buddy says so below.
                finally:
                    self._checking.discard(pending)
                if (self.follow.active(cid,user,i)!=previous or
                        not self._current(cid,mid,user)):
                    return
                if not proceed:
                    self._topics.pop(cid, None)
                    self.follow.end(cid,user)
                    return
                target,continuing=(previous,text),True
        if target is None:
            return
        voice, question = target
        control = profiles.command(question)
        if control:
            await self._manage_profile(message, control, dm)
            return
        setting = yuki.preference(question) if voice == yuki.INDEX else None
        if setting is not None:
            saved = self._yuki.set_allowed(user, setting)
            if not dm:
                self.follow.end(cid, user)
            await message.reply(yuki.confirm(question, setting, saved), mention_author=False,
                                allowed_mentions=discord.AllowedMentions.none(), suppress_embeds=True)
            return
        greeting = reaction is None and not question.strip(" \t\r\n。！？!?.,，~～")
        if greeting:
            # Keep the language cue when the router removes a bare name or @mention.
            question = "你好呀！" if re.search(r"[\u3400-\u9fff]", message.content) else "Hey!"
        command = question.casefold().strip(" \t\r\n。！？!?.,，")
        if not dm and not continuing and (name_turn is None or self._current(cid,mid,user)):
            self.follow.end(cid,user)
        asks_log = i == voice == 0 and not continuing and self._asks_log(user, command)
        no_chat = asks_log or command in ("清空","forget","帮助","help","早报","brief","roles","问卷","身份","setup roles")
        if not dm and followup.stops(command):
            self._topics.pop(cid, None)
            self.follow.end(cid,user)
            return
        answer = None
        forgets = command in ("清空", "forget")
        def reset():
            return not forgets and self._forget_after.get(user,(-1,))[0] >= getattr(message,"id",0)
        if forgets:
            self._withdraw(user, getattr(message, "id", 0))
            answer = "Memory cleared for all six AI Buddies. Your profile and nickname preferences are unchanged."
        if event := getattr(message, "id", None):
            if (i,event) in self._answered:
                return
            self._answered.append((i,event))
        if dm and not (no_chat or command in morning.COMMANDS or command in quiet_channels.COMMANDS):
            question = await self._gather((("dm",i,cid),user),voice,question)
            if question is None or self._closing or reset() or self._sight.gone(user):
                return
        # A second message can arrive inside the same member's cooldown.
        # Wait out that small gap instead of dropping it.
        remaining = self._cooldown(user)
        if remaining>0:
            await asyncio.sleep(remaining+0.02)
            if (self._closing or reset()
                    or (not dm and (not _can_reply(message.channel) or self._interrupted.get(cid,(0,))[0]>=mid>0))
                    or (name_turn is not None and not forgets and not self._name_valid(message,name_turn))):
                return
        if not self._allowed(user):
            if len(self._recent)>=30 and time.monotonic()>=self._busy_until:
                self._busy_until = time.monotonic()+60
                await message.reply(BUSY, mention_author=False, allowed_mentions=discord.AllowedMentions.none())
            return
        if i == voice == 0 and not continuing and command in morning.COMMANDS:
            no_chat = True
            answer = await self._morning.command(message, command)
        if i == voice == 0 and not continuing and command in quiet_channels.COMMANDS:
            no_chat = True
            answer = self._channels.change(message, command)
        if asks_log:
            answer = (await self._member_log.report(self._welcome.client) if dm
                      else "That list is only for you. Ask me again by DM. 🐳")
        if i==0 and voice==0 and self._welcome and command in ("roles","身份","问卷","setup roles"):
            answer = await self._roles(message, command, dm)
            if answer is None:
                return
        channel = ("dm", i, message.channel.id) if dm else message.channel.id
        memory_key = (channel, user)
        history = getattr(self._voices[voice], "history", {})
        before = history.get(memory_key)
        card = self._card_turn(message, question)
        available, wanted = (), None
        invite_turn = name_turn
        actions = None
        if answer is None:
            answer = self._name_reply(voice, memory_key, question, message.author)
        if answer is None:
            try:
                if not dm and names and i==voice and not no_chat and reaction is None:
                    live=self._available_peers(message,voice,question)
                    available=plan.permitted(live,question)
                    wanted=plan.target
                    if plan.ambiguous:
                        answer=buddies.clarification(question)
                    elif plan.choices and not available:
                        answer="I can’t reach those buddies in this channel right now."
                    elif wanted==voice:
                        available=()
                    elif wanted is not None and wanted!=voice and wanted not in available:
                        answer=f"I can’t reach {cast.EN[wanted]} in this channel right now."
                        available=()
                    if available and not invite_turn and mid:
                        invite_turn=self._track_name(message,previous,claimed=True)
                    if plan.intent==buddies.Intent.SWITCH and wanted in available:
                        prior=next((t.question for t in reversed(self._topics.get(cid,())) if t.user==user
                                    and t.voice==voice and time.monotonic()-t.when<180 and t.mid!=mid),None)
                    if answer:
                        self._voices[voice].remember_local(memory_key,question,answer)
                if answer is None:
                    # A literal name is binding. Descriptions are resolved by
                    # DeepSeek with the live roster; local clues are a fallback.
                    if available:
                        actions=chat_tools.Turn(available,plan=plan,referent=referent)
                    answer = await self._answer(voice, memory_key, question, command,
                                                direct=not continuing and not dm,
                                                source=message if not dm and names else None, card=card,
                                                available=available, wanted=wanted if len(available)<=1 else None,
                                                actions=actions, reaction=reaction, name_context=name_context,
                                                direct_reply=reply_voice is not None)
            except Exception as exc:
                no_chat=True
                answer = brain.chat_error(exc, question)
                self.notify(i, answer)
                if (getattr(exc, "code", "") == "refused" and not dm and reply_voice is None
                        and bot_id not in mentions and not self._outage.member(cid, user)):
                    return
        if reset():
            return  # The member cleared the chat meanwhile. That command has its own answer.
        is_brief = command in ("brief", "早报") and digest.has_sources(answer)
        if is_brief and self._has_key:
            if not dm and not self._current(cid, mid, user):
                return
            self._voices[voice].remember_brief(memory_key, question, answer)
            no_chat = False
        if reaction is not None and (not answer or history.get(memory_key) is before):
            return
        if i != voice:
            answer = f"**{cast.EN[voice]}**\n{answer}"
        generated = history.get(memory_key)
        changed = generated is not None and generated is not before
        def discard_unsent():
            if changed and history.get(memory_key) is generated:
                if before is None:
                    history.pop(memory_key, None)
                else:
                    history[memory_key] = before
        may_invite=bool(available and self._invite_valid(message,invite_turn))
        if not dm and ((continuing and not (may_invite and plan.explicit)
                        and (self.follow.active(cid,user,i)!=voice or not self._current(cid,mid,user)))
                       or (mid and self._interrupted.get(cid,(0,))[0] == mid)):
            discard_unsent()
            return
        arm = (not dm and names and not no_chat and self._has_key and changed and
               self._current(cid,mid,user))
        if (self._closing or not card.current() or (not dm and not _can_reply(message.channel))
                or (self._sight.gone(user) and not no_chat)
                or (name_turn is not None and not forgets and not self._name_valid(message,name_turn))
                or (reaction is not None and not _can_react_here(message))):
            discard_unsent()
            return
        if voice == yuki.INDEX and not self._yuki.allowed(user):
            # The member may have opted out in another channel during the model call.
            answer = yuki.render(answer, "", allowed=False)
            if changed and history.get(memory_key) is generated:
                generated[1][-1]["content"] = yuki.render(generated[1][-1]["content"], "", allowed=False)
        # Permission for a single, unambiguous summons comes from the member.
        # A malformed tool result supplies neither a recipient nor any text.
        # Voluntary exchanges and ambiguous references always fail closed.
        direct_arrival=plan.arrival_only and plan.target in available
        if actions and actions.invalid and not direct_arrival:
            available,wanted=(),None
        elif actions and actions.peer in available:
            wanted=actions.peer
        invite_ready=(may_invite and changed and not is_brief and not no_chat and self._has_key)
        if plan.choices and available and wanted is None:
            # One human request gets at most one guest. Prefer the model's
            # pick and fall back to the first live name in the confirmed list.
            wanted=buddies.choose(answer,available)
            if wanted is None:
                wanted=available[0]
        if (invite_ready and plan.intent in (buddies.Intent.REFER,buddies.Intent.INVITE)
                and wanted in available and not (actions and actions.peer in available)
                and (direct_arrival or buddies.choose(answer,available)!=wanted or buddies.deflects(answer))):
            # Even a plain mention or a deflection must fulfill a clear summons.
            answer=buddies.call_line(voice,wanted,question)
            generated[1][-1]["content"]=buddies.plain(answer)
        peer = None
        if invite_ready:
            peer = (actions.peer if actions and actions.peer in available
                    else buddies.choose(answer,available,wanted))
        invitation = buddies.plain(answer)
        if peer is not None:
            # Never transmit raw tool arguments or a rejected host paragraph.
            separate=actions and actions.peer==peer and not actions.invalid and (plan.explicit or actions.contribution)
            quote,contribution=_guest_context(invitation,actions.invitation if separate else "")
            if not quote:
                if direct_arrival:
                    answer=buddies.call_line(voice,peer,question)
                    invitation=buddies.plain(answer)
                    generated[1][-1]["content"]=invitation
                    quote=invitation
                else:
                    peer=None
        if peer is not None and (self._peer_channel(peer,cid) is None or len(self._recent)>=30
                                 or self._voices[peer].chat_limit(key)):
            invitation=f"I can’t reach {cast.EN[peer]} in this channel right now."
            generated[1][-1]["content"]=invitation
            peer=None
        allowed=discord.AllowedMentions.none()
        if peer is not None:
            if self._current(cid,mid,user):
                self._redirects[cid]=mid
            buddy_id=settings.APP_IDS[peer]
            allowed=discord.AllowedMentions(users=[discord.Object(id=buddy_id)],roles=False,
                                            everyone=False,replied_user=False)
            answer=buddies.tagged(answer,peer,buddy_id)
            # Reserve the guest's quota before publishing the mention. Another
            # member may be speaking while Discord confirms the host's post.
            self._recent.append((time.monotonic(),user))
        elif available:
            answer=invitation
        try:
            posted=await message.reply(brain.clipped(answer, 1990), mention_author=False,
                                       allowed_mentions=allowed, suppress_embeds=True)
            if peer is not None:
                invite_turn.invitation_id=getattr(posted,"id",None)
            if not dm:
                self._auto.cancel(cid,mid)
            self._save_card(card, voice)
            if arm and self._current(cid,mid,user):
                if is_brief:
                    self._topics.pop(cid, None)
                elif not greeting:
                    self._published(key,mid,voice,question,generated[1][-1]["content"])
                self.follow.start(cid,user,i,voice)
        except BaseException:
            discard_unsent()
            raise
        if peer is not None:
            job=plan.job(actions.focus,contributed=bool(actions.contribution))
            task=prior if job==buddies.Job.TAKE_OVER and prior else question
            await self._guest_reply(message,posted,voice,peer,task,quote,turn=invite_turn,
                                    job=job,assigned=plan.explicit or bool(actions.contribution),
                                    contribution=contribution)

    def _peer_channel(self,index,cid):
        client=self._listeners.get(index)
        if (not client or not client.is_ready() or not client.user
                or client.user.id!=settings.APP_IDS[index]):
            return None
        channel=client.get_channel(cid)
        if (not isinstance(channel,discord.TextChannel) or channel.id!=cid
                or channel.type!=discord.ChannelType.text or cid==settings.ROLES_CHANNEL_ID
                or not _can_reply(channel) or not channel.guild.default_role):
            return None
        access=channel.permissions_for(channel.guild.default_role)
        return channel if access.view_channel and access.send_messages else None

    def _available_peers(self,message,voice,question):
        if (not self._listeners or not nearby.public_room(message) or not self._has_key
                or not message.channel.permissions_for(message.guild.default_role).send_messages
                or getattr(message,"attachments",()) or getattr(message,"stickers",())
                or getattr(message,"role_mentions",()) or getattr(message,"mention_everyone",False)
                or buddies.declines(question) or followup.opted_out(question)
                or followup.private_text(question) or brain.sanitize(question)!=question.strip()):
            return ()
        key=message.channel.id,message.author.id
        return tuple(j for j in self._listeners if j!=voice and self._peer_channel(j,message.channel.id)
                     and not self._voices[j].chat_limit(key))

    async def _guest_reply(self,message,posted,host,peer,question,invitation,*,turn,job,assigned,
                           contribution=""):
        """Only a confirmed human turn can invite. Never listen to bot mentions as triggers."""
        cid,user,mid=message.channel.id,message.author.id,message.id
        key=(cid,user)
        channel=self._peer_channel(peer,cid)
        def current():
            return (self._invite_valid(message,turn)
                    and self._peer_channel(peer,cid) is channel)
        if (not channel or not current() or not posted or not invitation
                or followup.private_text(question) or followup.opted_out(question)):
            return
        voice=self._voices[peer]
        previous=voice.history.get(key)
        generated=None
        sent=False
        try:
            scene=nearby.scene(message,"buddy_invite")
            if not scene:
                return
            if contribution:
                scene["host_contribution"]=contribution
            scene.update(invited_by=cast.EN[host],invitation=invitation)
            if job==buddies.Job.TAKE_OVER:
                scene["requested_switch"]=True
            elif job==buddies.Job.ARRIVE:
                scene["summoned"]=True
            elif assigned:
                scene["assigned"]=True
            # The inviter is part of the nearby context budget.
            excerpts=([] if assigned or job==buddies.Job.ARRIVE else
                      nearby.with_invitation(await self._nearby(message),scene["invitation"]))
            if not current():
                return
            card=self._card_turn(message,question,learn=False)
            try:
                reply=await voice.chat(key,question,nearby_chat=excerpts,scene=scene,
                                       allow_zako=self._yuki.allowed(user),card=card)
            except (brain.ServiceError,asyncio.TimeoutError,OSError) as exc:
                # No retry of a send: a failed transport might already have posted.
                reply=brain.chat_error(exc,question)
                self.notify(peer,reply)
            generated=voice.history.get(key)
            if not current() or not card.current():
                return
            if not generated or generated is previous:
                # A quota race or service outage after a confirmed ping should
                # be visible, but never create a turn of conversation or memory.
                if reply and reply!="Memory cleared.":
                    await channel.send(reply,reference=posted,mention_author=False,
                                       allowed_mentions=discord.AllowedMentions.none(),suppress_embeds=True)
                return
            if peer==yuki.INDEX and not self._yuki.allowed(user):
                reply=yuki.render(reply,"",allowed=False)
                generated[1][-1]["content"]=reply
            await channel.send(brain.clipped(reply,1850),reference=posted,mention_author=False,
                               allowed_mentions=discord.AllowedMentions.none(),suppress_embeds=True)
            sent=True
            if (current() and self._current(cid,mid,user) and self.follow.active(cid,user,host)==host
                    and voice.history.get(key) is generated):
                self._published(key,mid,peer,question,reply)
                self.follow.start(cid,user,peer,peer)
        except Exception as exc:
            self.notify(peer,brain.chat_error(exc))
        finally:
            if not sent and generated is not None and generated is not previous and voice.history.get(key) is generated:
                if previous is None:
                    voice.history.pop(key,None)
                else:
                    voice.history[key]=previous

    async def _auto_reply(self, message):
        """Select one real account. Recheck the latest message before and after generation."""
        cid, user = message.channel.id, message.author.id
        key = cid, user
        if (self._closing or not self._has_key or not self._auto.current(message)
                or message.guild.id != settings.GUILD_ID
                or not self._channels.enabled(message.channel)):
            return
        candidates = []
        for index, client in self._listeners.items():
            if not client.is_ready() or not client.user or client.user.id != settings.APP_IDS[index]:
                continue
            channel = client.get_channel(cid)
            if isinstance(channel, discord.TextChannel) and _can_reply(channel):
                candidates.append((index, channel))
        if not candidates:
            return
        # One-minute replies should keep the active character when possible.
        active=[choice for choice in candidates if self.follow.active(cid,user,choice[0]) is not None]
        i, channel = active[0] if active else random.choice(candidates)

        async def unchanged():
            if not _can_reply(channel) or not self._channels.enabled(channel):
                return None
            latest = await anext(channel.history(limit=1), None)
            if (latest and latest.id == message.id and latest.author.id == user
                    and latest.content == message.content and not latest.author.bot
                    and await self._sight.now(channel.guild, user) and not self._closing and self._auto.current(message)
                    and _can_reply(channel) and self._channels.enabled(channel)):
                return latest

        if not await unchanged() or not self._allowed(user):
            return
        voice = self._voices[i]
        before = voice.history.get(key)
        generated, delivered = None, False
        reaction = {} if short_chat.candidate(message.content) else None
        card = self._card_turn(message, message.content)
        try:
            reply = self._name_reply(i, key, message.content, message.author)
            excerpts = await self._nearby(message) if reply is None else []
            if (self._closing or not self._auto.current(message)
                    or not _can_reply(channel) or not self._channels.enabled(channel)):
                return
            if reply is None:
                scene = nearby.scene(message, "unanswered_60s")
                if scene and (lines := nearby.thought(excerpts, scene["sent_at"])):
                    scene["same_thought_lines"] = lines
                    if not followup.quiet_ack(message.content):
                        reaction = None  # A trailing "hmm" must not hide the idea before it.
                reply = await voice.chat(key, message.content, nearby_chat=excerpts,
                                         scene=scene, allow_zako=False,
                                         card=card, reaction=reaction)
            generated = voice.history.get(key)
            if not reply or generated is before or generated is None:
                return  # Never ping someone with a rate-limit or service notice.
            latest = await unchanged()
            if (latest is None or voice.history.get(key) is not generated or not card.current()
                    or not self._auto.claim(message)):
                return
            await channel.send(f"<@{user}> {brain.clipped(reply, 1750)}",
                               reference=latest, mention_author=False, suppress_embeds=True,
                               allowed_mentions=discord.AllowedMentions(
                                   users=[discord.Object(id=user)], roles=False,
                                   everyone=False, replied_user=False))
            delivered = True
            self._save_card(card, i)
            if (self._speaker.get(cid, ())[:2] == (message.id, user)
                    and voice.history.get(key) is generated):
                self._published(key,message.id,i,message.content,generated[1][-1]["content"])
                self.follow.start(cid, user, i, i)
        except brain.ServiceError as exc:
            self.notify(i, brain.chat_error(exc))
        except discord.DiscordException:
            self.notify(i, "本次自动接话未发送，请检查服务和频道权限")
        finally:
            if (not delivered and generated is not None and generated is not before
                    and voice.history.get(key) is generated):
                if before is None:
                    voice.history.pop(key, None)
                else:
                    voice.history[key] = before

    async def _roles(self, message, command, dm):
        if not settings.ROLES_CHANNEL_ID:
            return "Optional badges are disabled on this server."
        guild = self._welcome.client.get_guild(settings.GUILD_ID)
        if not guild:
            return "Koko is not connected to this server yet."
        if command=="setup roles":
            if message.author.id!=guild.owner_id:
                return "Only the server owner can set up badges."
            channel = self._welcome.client.get_channel(settings.ROLES_CHANNEL_ID)
            if not isinstance(channel, discord.TextChannel) or channel.guild.id != guild.id:
                return "Check the configured badge channel and Koko’s access."
            result=await self._welcome.prepare(guild)
            if not await self._sight.prepare(guild, repair=True):
                result+=" The two visibility roles still need attention."
            if self._panel and self._welcome.ready(guild):
                if await self._panel.ensure() and self._boards:
                    await self._boards.ensure()
            return result
        if not self._welcome.ready(guild):
            return "The optional role picker is not ready yet. All discussions are open without it."
        uid = message.author.id
        if self._welcome_last.get(uid,0)>time.monotonic():
            return "Try again in a minute."
        self._welcome_last[uid]=time.monotonic()+60
        try:
            member=await guild.fetch_member(uid) if dm else message.author
        except discord.NotFound:
            return "Only current server members can choose server badges."
        if await self._welcome.send(member):
            return None
        return "I couldn't send your private survey. You can skip it and chat normally."

    async def _nearby(self, message):
        # A reset also ends quotes from that member's older posts, even when sent by DM.
        forgotten = {user:entry[0] for user,entry in self._forget_after.items()}
        return await nearby.fetch(message,forgotten=forgotten,sight=self._sight)

    def _name_reply(self, voice, key, question, author):
        kind = identity.intent(question)
        if not kind:
            return None
        answer = identity.reply(voice, author, question, kind)
        # Retain the conversational link, never copy an account handle into a future prompt.
        summary = ("I answered with the member’s Discord username." if kind == "handle"
                   else "I answered with the member’s Discord display name.")
        self._voices[voice].remember_local(key, question, summary)
        return answer

    def _card_turn(self, message, question, *, learn=True):
        # A guest answers the message its host already learned from.
        learn = learn and not followup.opted_out(question)
        created = getattr(message, "created_at", None)
        sent_at = created.timestamp() if isinstance(created, datetime) else None
        return profiles.Turn(self._profiles, message.author.id, learn, sent_at=sent_at)

    def _save_card(self, card, voice):
        try:
            card.commit()
        except (OSError, ValueError):
            self.notify(voice, "小档案未保存，请检查本机存储")
            return
        if self._has_key and card.unclear() and len(self._studies) < 20:
            task = asyncio.create_task(self._study(card, voice))
            self._studies.add(task)
            self._handlers.add(task)
            for tasks in (self._studies, self._handlers):
                task.add_done_callback(tasks.discard)

    async def _study(self, card, voice):
        """The member already has the reply. One at a time, so two results never overwrite each other."""
        try:
            async with self._study_lock:
                await asyncio.wait_for(card.study(
                    self._model.complete, lambda: not self._closing and not self._sight.gone(card.uid)), 30)
        except (brain.ServiceError, asyncio.TimeoutError):
            pass  # Nobody waits for this. The next chat gets its own chance.
        except (OSError, ValueError):
            self.notify(voice, "小档案未保存，请检查本机存储")

    async def _manage_profile(self, message, control, dm):
        op, value = control
        uid = message.author.id
        try:
            text = self._profiles.manage(uid, op, value)
        except (OSError, ValueError):
            text = "I couldn’t access your profile. Please try again later."
        allowed = discord.AllowedMentions.none()
        if not dm and op == "view":
            try:
                await message.author.send(text, allowed_mentions=allowed, suppress_embeds=True)
                return
            except discord.DiscordException:
                text = "I couldn’t DM you. Send me **profile** in a DM to view it privately."
        await message.reply(text, mention_author=False, allowed_mentions=allowed, suppress_embeds=True)

    async def _answer(self, voice, key, question, command, direct=False, source=None, card=None,
                      available=(), wanted=None, actions=None, reaction=None, name_context=None,
                      direct_reply=False):
        if command in ("帮助", "help"):
            return ("DM me, @mention me or say my name. Try “brief”, “forget” or “Koko roles”. "
                    "In public chat, Reply to one of my messages to ask me directly, even with the ping off. "
                    "DeepSeek can check a buddy's name anywhere in a public message and decide who should answer, if anyone. "
                    "In public chat, one other AI Buddy can be invited to chime in. "
                    "Your next follow-up goes to the last Buddy that answered. "
                    "DeepSeek handles chat and may check your follow-ups here for 3 minutes after each reply. "
                    "For a short reaction in public chat, DeepSeek may choose silence, one emoji or a short line. "
                    "Say “stop” to end. A public reply may use up to 20 nearby messages in the same "
                    "public text channel from the past 30 minutes, including display names, channel, times, "
                    "reply links and relevant public join notices. Add “no reply” to skip the automatic ping and nearby quotes.\n"
                    "Personal profiles are off by default. Opt in on Koko’s welcome form or DM **profile on**. "
                    "Only your own chats use your 1,000-byte profile. What you tell a Buddy, here or by DM, can save your "
                    "preferences, small wins and everyday activities. Say “don’t save this” to skip a memory. "
                    "DM me **profile** to view, **profile add** to append, **profile set** to replace, **profile off** to pause, "
                    "**profile on** to resume or **profile delete** to erase and disable. "
                    "Tell Yuki “don’t call me that” to opt out of the nickname."
                    + (" To become invisible to all six AI Buddies, use **Edit my roles** in #roles."
                       if visibility.enabled() else ""))
        day = brain.now().date().isoformat()
        lang = "zh" if re.search(r"[\u3400-\u9fff]", question) else "en"
        if command in ("早报", "brief"):
            return await self._brief(day, lang)
        if not self._has_key:
            return "Chat is not configured yet."
        # The digest is already part of the requesting reader's conversation. Never
        # copy a server-wide news cache into unrelated chats or private messages.
        context = self._opinion_context(key, question, direct)
        excerpts = [] if actions and actions.plan.fresh(question) else name_context
        if excerpts is None:
            excerpts = await self._nearby(source) if source is not None else []
        if direct_reply:
            turn = self._name_turns.get((key[0],source.id))
            if turn is None or not self._name_valid(source,turn):
                return None
        if reaction is not None and (source is None or not _can_react_here(source)
                                     or not self._current(key[0],source.id,key[1])):
            return None
        if source is not None and (self._closing or self._forget_after.get(key[1],(-1,))[0] >= getattr(source,"id",0)):
            return "Memory cleared."
        trigger = "follow_up"
        if direct:
            trigger = "mention" if any(m.id in settings.APP_IDS for m in getattr(source, "mentions", ())) else "name"
            if direct_reply:
                trigger = "reply"
        return await self._voices[voice].chat(key, question, public_context=context,
                                              nearby_chat=excerpts, scene=nearby.scene(source, trigger),
                                              allow_zako=self._yuki.allowed(key[1]), card=card,
                                              available=available, wanted=wanted, actions=actions, reaction=reaction)

    async def _brief(self, day, lang):
        key = (day, lang)
        async with self._brief_lock:
            if key in self._cache:
                return self._cache[key]
            for store in (self._cache, self._attempts):
                for old in list(store):
                    if old[0] != day:
                        del store[old]
            count, retry = self._attempts.get(key, (0, 0))
            if count < 3 and time.monotonic() >= retry:
                self._attempts[key] = (count + 1, time.monotonic() + 300)
                articles = await news.collect(self._session)
                post, _ = await digest.compose(articles, self._model.complete, day, lang)
                if post:
                    self._cache[key] = post
                    return post
            return "Today's brief is unavailable right now. Please try again later."
