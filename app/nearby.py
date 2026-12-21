"""Bounded public Discord context. Never cache the channel history locally."""
import asyncio
from datetime import datetime
import re
import unicodedata

import discord

import brain
import cast
import followup
import short_chat
import profiles
import settings
import unanswered
import yuki

LIMIT = 20
SECONDS = 1800
MAX_TEXT = 180
MAX_TOTAL = 3000
PAUSE = 180  # Seconds between two posts that can still belong to one thought.
_SENSITIVE = re.compile(
    r"(?i)\b(?:passphrase|private.?key|api.?key|authorization|access.?key|session.?id|"
    r"client.?secret|bearer|password|passcode|secret)\b|"
    r"令牌|口令|密钥|密码|验证码|(?:[0-9][\s.-]*){7,}|discord\.gg/|<[^>]+>")
_EXCLUDE = re.compile(r"(?i)^(?:[!/#.$>\x60]|(?:koko|大肥鱼)[,， ]+(?:auto|roles|morning|setup roles|早报|身份|问卷)\b)")
_FORGET = re.compile(r"(?i)(?:(?:koko|rika|mimi|zeno|niko|yuki|大肥鱼|墨墨|阿拓|凛川|阿晖|柚希)[,， ]*)?(?:forget|清空)[.!。！ ]*")
_BOT_TAG = re.compile(r"<@!?(\d{1,20})>")
def _buddy_names():
    return {str(uid): name for uid, name in zip(settings.APP_IDS, cast.EN, strict=True) if uid > 0}


def bot_excerpt(text, limit=MAX_TEXT):
    """Keep the speaker's opening and the end of a long answer inside one quote."""
    if limit<=0:
        return ""
    if len(text)<=limit:
        return text
    if limit<48:
        return text[:limit-1].rstrip()+"…"
    head=text[:limit//6].rstrip()
    if " " in head and text[len(head)]!=" ":
        head=head.rsplit(" ",1)[0]
    start=len(text)-(limit-len(head)-3)
    if text[start-1]!=" ":
        # Round inward to a nearby word boundary without dropping unspaced CJK.
        space=text.find(" ",start,start+12)
        if space!=-1:
            start=space+1
    return head+" … "+text[start:].lstrip()


def public_room(message):
    """The same scope applies to the sender's display name and earlier posts."""
    ch, guild = message.channel, message.guild
    return bool(guild and guild.id == settings.GUILD_ID and isinstance(ch, discord.TextChannel)
                and ch.type == discord.ChannelType.text and ch.id != settings.ROLES_CHANNEL_ID
                and getattr(guild, "default_role", None)
                and ch.permissions_for(guild.default_role).view_channel)


def _label(raw):
    if not isinstance(raw, str):
        return None
    name = " ".join(raw.split())
    normalized = unicodedata.normalize("NFKC", name)
    if (not name or len(name) > 48 or any(unicodedata.category(c) in ("Cc","Cf","Cs") for c in raw)
            or _SENSITIVE.search(normalized) or followup.private_text(normalized)
            or unanswered._EXCLUDE.search(normalized) or brain.sanitize(normalized) != normalized):
        return None
    return name


def display_name(author):
    """Expose only a short, safe Discord display name, never an ID or profile."""
    return _label(getattr(author, "display_name", None))


def _timestamp(stamp):
    return stamp.astimezone(brain.PACIFIC).isoformat(timespec="seconds")


def _ago(seconds):
    """Models judge a stated age more reliably than the gap between two clock times."""
    return "under 1 min ago" if seconds < 60 else f"{int(seconds // 60)} min ago"


def scene(message, trigger):
    if (message is None or not public_room(message) or message.author.bot
            or getattr(message, "webhook_id", None) or followup.opted_out(message.content)):
        return None
    person = {"speaker": "you", "kind": "member"}
    if name := display_name(message.author):
        person["display_name"] = name
    info = {"current_speaker": person, "trigger": trigger}
    if name := _label(getattr(message.channel, "name", None)):
        info["channel"] = "#" + name
    if getattr(message, "created_at", None):
        info["sent_at"] = _timestamp(message.created_at)
    return info


def thought(rows, sent_at):
    """Count the asker's posts just before the final one when together they form one thought.

    People often write an idea over several posts and end with "hmm". Nobody else may have
    spoken in between. A Discord Reply is aimed at someone, so it ends the count. Return 0
    if every one of these posts is only a short reaction.
    """
    lines, later = [], datetime.fromisoformat(sent_at)
    for row in reversed(rows):
        if (row["speaker"], row["kind"]) != ("you", "member") or "reply_to" in row or "text" not in row:
            break
        stamp = datetime.fromisoformat(row["sent_at"])
        if (later - stamp).total_seconds() > PAUSE:
            break
        lines.append(row["text"])
        later = stamp
    return len(lines) if any(not short_chat.candidate(text) for text in lines) else 0


_ASKS_JOIN = re.compile(
    r"\b(?:welcome|greet|say (?:hi|hello)|who(?:'s| is) new|new (?:member|arrival|person|joiner)s?|"
    r"who (?:has |just |recently )*(?:joined|arrived|came|got here|is joining))\b"
    r"|欢迎|新人|新成员|谁.{0,6}(?:来|加入|进群)|(?:进群|加入|来的).{0,5}谁|打个招呼", re.I)


def select(messages, current, *, include_others, hidden=frozenset()):
    """Newest-first input. Only unprivileged, same-channel text may enter a quote.

    hidden lists posts by invisible members. Each run of them becomes one empty marker,
    so a character knows that it missed something, but not who wrote it or what it said.
    """
    cid = current.channel.id
    if (getattr(current.guild, "id", None) != settings.GUILD_ID
            or cid == settings.ROLES_CHANNEL_ID):
        return []
    others, chosen, blocked = {}, [], set()
    gaps = {}  # Every hidden post in a run points at the marker that stands for it.
    budget = MAX_TOTAL
    replying_to = getattr(getattr(current, "reference", None), "message_id", None)
    asks_about_join = _ASKS_JOIN.search(current.content or "")
    for m in messages[:LIMIT]:
        if (getattr(m.guild,"id",None) != settings.GUILD_ID or m.channel.id != cid
                or m.id >= current.id or getattr(m,"webhook_id",None)):
            continue
        age = (current.created_at-m.created_at).total_seconds()
        if age < 0 or age > SECONDS:
            continue
        if m.id in hidden:
            if not chosen or chosen[-1][1]["kind"] != "invisible":
                chosen.append((m.id, {"speaker": "invisible member", "kind": "invisible"}, None))
            gaps[m.id] = chosen[-1][0]
            if replying_to == m.id:
                chosen[-1][1]["current_reply_target"] = True
            continue
        uid = m.author.id
        if uid in blocked or (m.author.bot and uid not in settings.APP_IDS):
            continue
        text = (m.content or "").strip()
        invited = []
        is_join = getattr(m, "type", None) == discord.MessageType.new_member
        if is_join and (m.author.bot or not include_others or cid != settings.GENERAL_CHANNEL_ID
                        or not (asks_about_join or replying_to == m.id)):
            continue
        if not m.author.bot:
            if yuki.is_setting(text) or profiles.is_control(text):
                continue
            if followup.stops(text) or _FORGET.fullmatch(text):
                if uid == current.author.id:
                    break
                blocked.add(uid)
                continue
            if uid != current.author.id and not include_others:
                continue
        else:
            # Only a known club bot's mention of another club bot can be
            # resolved to a name. No Discord identifiers are sent to the model.
            def buddy_name(match):
                name=_buddy_names().get(match[1])
                if name is None:
                    return match[0]
                invited.append(name)
                return name
            text = _BOT_TAG.sub(buddy_name, text.split("\n-#")[0])
            text = re.sub(r"^<@!?\d+>\s*", "", text).strip()
            if text in brain.CHAT_ERRORS.values():
                continue
            if text.startswith(("One-minute replies", "Daily posts", "Memory cleared",
                                "I didn’t send this to the AI service.", "Please keep your message to",
                                "I’ve reached today’s chat limit.", "Please give me a moment",
                                "Chat is not configured", "Lots of chats at once", "Profile on.", "Profile off.", "Profile deleted",
                                "Your profile was updated.", "Your shared profile", "DM me, @mention",
                                "Already in your profile.", "That addition would exceed", "Use up to 1,000 UTF-8 bytes",
                                "With your permission, the six AI Buddies share", "With your permission, the six bots share", "I couldn’t access your profile.",
                                "I couldn’t DM you. Send me **profile**",
                                "已清除", "还没配置", "暂时没连上", "🐳 先喘口气")):
                continue
        if (not is_join and (not text or getattr(m,"attachments",None) or getattr(m,"stickers",None)
                or followup.opted_out(text) or _SENSITIVE.search(text)
                or _EXCLUDE.search(text) or unanswered._EXCLUDE.search(text)
                or followup.private_text(text) or brain.sanitize(text) != text)):
            continue
        if m.author.bot:
            speaker = cast.EN[settings.APP_IDS.index(uid)]
        elif uid == current.author.id:
            speaker = "you"
        else:
            speaker = others.setdefault(uid, "member"+str(len(others)+1))
        clean = " ".join(text.split())
        limit=min(MAX_TEXT,budget)
        excerpt = bot_excerpt(clean,limit) if m.author.bot else clean[:limit]
        row = {"speaker": speaker, "kind": "bot" if m.author.bot else "member",
               "sent_at": _timestamp(m.created_at), "age": _ago(age)}
        if is_join:
            row.update(kind="event", event="member_joined")
        else:
            row["text"] = excerpt
            if len(clean)>limit:
                row["excerpted"]=True
            if len(invited)==1:
                row["addressed_to"]=invited[0]
        if replying_to == m.id:
            row["current_reply_target"] = True
        if not m.author.bot and (name := display_name(m.author)):
            row["display_name"] = name
        parent = getattr(getattr(m, "reference", None), "message_id", None)
        chosen.append((m.id, row, parent))
        budget -= len(excerpt)
        if budget < 16:
            break
    # Reply links can only point at other included excerpts. Do not expose IDs
    # or fetch a quoted message from outside the agreed time/channel boundary.
    result = []
    positions = {}
    for mid, row, parent in reversed(chosen):
        parent = gaps.get(parent, parent)
        if parent in positions:
            row["reply_to"], row["reply_to_line"] = positions[parent]
        result.append(row)
        positions[mid] = (row["speaker"], len(result))
    return result


def with_invitation(rows, invitation):
    """Reserve a post for the host, retaining only links within the remaining window."""
    budget=MAX_TOTAL-len(invitation)
    selected=[]
    for row in reversed(rows):
        cost=len(row.get("text",""))
        if len(selected)>=LIMIT-1 or cost>budget:
            break
        selected.append(dict(row))
        budget-=cost
    lost=len(rows)-len(selected)
    for row in selected:
        if "reply_to_line" in row:
            if row["reply_to_line"]<=lost:
                row.pop("reply_to",None)
                row.pop("reply_to_line")
            else:
                row["reply_to_line"]-=lost
    return list(reversed(selected))


def after_resets(messages, forgotten):
    """Newest first. Leave out what a member wrote before a memory reset, and the bots' answers to it.

    An answer whose question can't be checked is left out as well.
    """
    kept, ids, latest = [], set(), max(forgotten.values(), default=0)
    for m in reversed(messages):
        if not m.author.bot:
            lost = m.id <= forgotten.get(m.author.id, 0)
        else:
            link = getattr(m, "reference", None)
            asked, asker = getattr(link, "message_id", None), getattr(getattr(link, "resolved", None), "author", None)
            lost = m.id <= latest and asked not in ids and (
                asker is None or asker.bot or asked <= forgotten.get(asker.id, 0))
        if not lost:
            kept.append(m)
            ids.add(m.id)
    return kept[::-1]


async def fetch(message, *, sight, forgotten={}):
    """Fetch on demand, excluding private channels, threads, DMs, #roles and invisible members."""
    ch = message.channel
    if (not public_room(message) or not getattr(message,"id",0)
            or followup.opted_out(message.content)):
        return []
    async def read():
        cutoff = discord.utils.utcnow().timestamp() - SECONDS
        prior = [m async for m in ch.history(limit=LIMIT,before=message)
                 if m.created_at.timestamp() >= cutoff]
        prior = after_resets(prior, forgotten)
        kept, hidden = await sight.only(prior, message)
        # Replace nothing but the member's posts, so the order of the talk stays intact.
        shown = {m.id for m in kept}
        prior = [m for m in prior if m.id in shown or m.id in hidden]
        return select(prior, message, include_others=True, hidden=hidden) if public_room(message) else []
    try:
        return await asyncio.wait_for(read(), timeout=2.5)
    except (discord.DiscordException, OSError, asyncio.TimeoutError):
        return []
