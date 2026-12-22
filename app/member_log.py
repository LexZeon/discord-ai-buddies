"""When members came and left. Account IDs and times only, kept on this PC for the server owner.

Discord keeps no record of members who leave on their own. Nothing here reaches the model,
and no character can read it.
"""
import asyncio
import json
import time

import discord

import settings

COMMANDS = {"member log", "进出记录"}
KEEP = 180 * 86400  # Seconds.
MOST = 2000
SHOWN = 10  # Fits one Discord message.


class Log:
    """One row per stay: joined, got past the join questions, left. An unknown time is None."""

    def __init__(self):
        self.path = settings.HOME / "member-log.json"
        self.rows = []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data["guild"] == settings.GUILD_ID:
                self.rows = [dict(id=int(r["id"]), late=r["late"] is True,
                                  **{k: None if r[k] is None else float(r[k]) for k in ("in", "ok", "out")})
                             for r in data["rows"]]
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def _save(self):
        cutoff = time.time() - KEEP
        self.rows = [r for r in self.rows if max(r[k] or 0 for k in ("in", "ok", "out")) > cutoff][-MOST:]
        settings.replace(self.path, json.dumps(dict(guild=settings.GUILD_ID, rows=self.rows)))

    def _last(self, uid):
        return next((r for r in reversed(self.rows) if r["id"] == uid), None)

    def joined(self, uid, when):
        last = self._last(uid)
        if last and last["out"] is None:
            if last["in"] is not None and abs(when - last["in"]) < 1:
                return  # Discord may deliver one event twice.
            last["out"], last["late"] = when, True  # They left while Koko was offline.
        self.rows.append(dict(id=uid, ok=None, out=None, late=False, **{"in": when}))
        self._save()

    def entered(self, uid, when):
        last = self._last(uid)
        if last and last["out"] is None and last["ok"] is None:
            last["ok"] = when
            self._save()

    def left(self, uid, when, *, late=False):
        """`late` means Koko only noticed later, so the real time is earlier."""
        last = self._last(uid)
        if last and last["out"] is not None:
            if when - last["out"] < 5:
                return
            last = None
        if last is None:
            last = dict(id=uid, ok=None, **{"in": None})
            self.rows.append(last)
        last["out"], last["late"] = when, late
        self._save()

    def staying(self):
        """Copies of the newest rows without a leaving time."""
        return [dict(r) for r in self.rows if r["out"] is None][-50:]

    async def report(self, client):
        """English text for the owner's DM. Names are looked up now and never stored."""
        rows = self.rows[:-SHOWN - 1:-1]
        if not rows:
            return "Nobody has joined or left since I started keeping track."

        async def name(uid):
            try:
                user = await client.fetch_user(uid)
                return f"**{discord.utils.escape_markdown(user.name)}**"
            except discord.DiscordException:
                return f"`{uid}`"

        names = await asyncio.gather(*[name(r["id"]) for r in rows])
        return "\n".join(["**Who came and left, newest first**",
                          *(f"• {who} {_story(r)}" for who, r in zip(names, rows))])


def _story(row):
    def at(stamp):
        return f"<t:{int(stamp)}:f>"

    parts = ["joined " + at(row["in"]) if row["in"] is not None else "joined at a time I didn’t record"]
    if row["ok"] is not None and row["in"] is not None and row["ok"] - row["in"] >= 5:
        parts.append("got past the join questions " + at(row["ok"]))
    if row["out"] is not None:
        if row["late"]:
            parts.append(f"was already gone when I checked {at(row['out'])}")
        else:
            parts.append(("left " if row["ok"] is not None or row["in"] is None
                          else "left without finishing the join questions ") + at(row["out"]))
    elif row["ok"] is None:
        parts.append("hasn’t finished the join questions")
    return ", ".join(parts)
