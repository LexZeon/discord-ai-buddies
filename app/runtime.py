"""One process per data directory. Health and graceful stop need no network port."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import sys
import time
from urllib.parse import urlsplit

import cast
import settings

PULSE = 2
STALE = 15
FINAL = {"online", "limited", "invite", "failed"}
REFUSED = ("no credit", "key refused")
FAILURES = {
    "重复的机器人令牌，已跳过", "登录失败，请核对机器人令牌", "Discord 拒绝连接，请检查机器人权限",
    "Discord 拒绝连接，请检查账号和权限", "连接验证失败，请检查网络设置", "连接失败，请检查网络和 Discord 服务",
    "令牌与角色不符，请核对", "Discord 拒绝连接，请核对机器人令牌和权限",
}


class Busy(Exception):
    """Another copy already holds the operating-system lock."""


class Lock:
    def __init__(self, base):
        self.path = Path(base) / "runtime.lock"
        self.fp = None

    def __enter__(self):
        settings.private_dir(self.path.parent)
        self.fp = self.path.open("a+b")
        try:
            self.fp.seek(0)
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(self.fp.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.fp.close()
            self.fp = None
            raise Busy from None
        return self

    def __exit__(self, *_):
        if self.fp:
            self.fp.close()  # Closing the handle releases the OS lock, even after a crash.
            self.fp = None


def running(base):
    if not (base / "runtime.lock").is_file():
        return False
    try:
        with Lock(base):
            return False
    except Busy:
        return True


def snapshot(base):
    try:
        report = json.loads((base / "status.json").read_bytes())
        if not isinstance(report, dict) or not isinstance(report["bots"], dict):
            return {}
        if not 0 <= time.time() - report["updated"] < STALE:
            return {}
        return report
    except (KeyError, ValueError, TypeError, OSError):
        return {}


def safe_link(url):
    try:
        parsed = urlsplit(url)
        return (parsed.scheme == "https" and parsed.netloc == "discord.com" and
                parsed.path in ("/oauth2/authorize", "/api/oauth2/authorize"))
    except (TypeError, ValueError):
        return False


def request_stop(base, session):
    """Only the owning process accepts the matching one-time instance ID."""
    if not session or not running(base) or snapshot(base).get("session") != session:
        return False
    settings.atomic_write(base / "stop.request", session.encode("ascii"))
    return True


class Runtime:
    """Store health codes only. Never serialize message content, API errors or credentials."""
    def __init__(self, enabled, mode, *, session=None):
        self.base = settings.BASE
        self.session = session or secrets.token_hex(16)
        self.mode = mode
        self.bots = {}
        self.model = "unchecked"
        self.chat = ""  # A word from outage.WORDS. The model list still answers when the account is empty.
        self.next_write = 0
        self.reset(enabled)

    def reset(self, enabled=()):
        self.bots = {cast.EN[i]: {"state": "starting"} for i in enabled}
        self.chat = ""
        self.next_write = 0

    def model_state(self, word):
        if word != self.chat:
            self.chat = word
            self.next_write = 0

    def notify(self, i, text, url=""):
        name = cast.EN[i]
        if text == "未配置独立账号":
            self.bots.pop(name, None)
            self.next_write = 0
            return
        if url and safe_link(url):
            status = {"state": "invite", "link": url}
        elif text.startswith(("在线 · 名字、@、私信", "在线 · @ 和私信")):
            status = {"state": "limited" if "@ 和私信" in text else "online"}
            if "手动问卷" in text:
                status["members"] = "manual"
            if "待配置身份牌" in text or "检查 #" in text or "检查添加反应权限" in text \
                    or "检查可见身份组" in text:
                status["badges"] = "pending"
        elif text in FAILURES:
            status = {"state": "failed", "reason": "token" if "令牌" in text else "connection"}
        elif text.startswith(("连接中断", "网络中断", "正在重新连接")):
            status = {"state": "retrying"}
        elif text.startswith(("正在连接", "正在检查", "正在准备", "在线 · 正在准备")):
            status = {"state": "starting"}
        else:
            return  # A reply-level warning never changes connection health.
        self.bots[name] = status
        self.next_write = 0

    def tick(self, *, force=False, stopped=False):
        now = time.monotonic()
        if not force and now < self.next_write:
            return False
        self.next_write = now + PULSE
        report = {"session": self.session, "updated": time.time(), "mode": self.mode,
                  "model": self.model, "chat": self.chat, "bots": self.bots, "stopped": stopped}
        settings.atomic_write(self.base / "status.json", json.dumps(report).encode())
        try:
            request = self.base / "stop.request"
            if request.read_text(encoding="ascii") == self.session:
                request.unlink(missing_ok=True)
                return True
        except FileNotFoundError:
            pass
        return False


def ready(report):
    return bool(report.get("bots") and not report.get("stopped")
                and report.get("model") == "ready" and report.get("chat") not in REFUSED
                and all(bot.get("state") in ("online", "limited") for bot in report["bots"].values()))


def settled(report):
    return bool(report.get("stopped") or report.get("model") == "failed" or
                report.get("bots") and all(b.get("state") in FINAL for b in report["bots"].values()))


def describe(report, t):
    if not report:
        return t("No recent heartbeat.", "尚未收到运行状态。")
    result = []
    if report.get("model") == "failed":
        result.append(t("DeepSeek check failed. Verify the API key, network and model name.",
                        "DeepSeek 检查失败，请核对 API 密钥、网络和模型名称。"))
    elif report.get("chat") == "no credit":
        result.append(t("DeepSeek is out of credit. Nobody can chat until you top up. No restart needed.",
                        "DeepSeek 余额不足，充值前伙伴们都没法聊天。充值后不用重启。"))
    elif report.get("chat") == "key refused":
        result.append(t("DeepSeek rejects the API key. Nobody can chat until you save a working one.",
                        "DeepSeek 拒绝了 API 密钥，换成能用的之前伙伴们都没法聊天。"))
    elif report.get("model") == "ready":
        result.append(t("DeepSeek model available.", "DeepSeek 模型可用。"))
    elif report.get("mode") == "desktop":
        result.append(t("Desktop mode. Model access unverified.", "桌面模式，尚未验证模型访问。"))
    else:
        result.append(t("Checking DeepSeek…", "正在检查 DeepSeek…"))
    labels = {
        "online": t("online", "已上线"),
        "limited": t("online with @ and DMs only. Enable Message Content Intent and restart",
                     "已上线，仅支持 @ 和私信。请开启消息内容权限后重启"),
        "starting": t("connecting", "连接中"),
        "retrying": t("reconnecting", "重连中"),
        "failed": t("connection failed. Check access and network", "连接失败，请检查权限和网络"),
        "invite": t("invite this bot and check status again", "请邀请到目标服务器，然后复查状态"),
    }
    for name in cast.EN:
        bot = report["bots"].get(name)
        if not bot:
            continue
        state = labels.get(bot.get("state"), t("unknown", "未知"))
        if bot.get("reason") == "token":
            state = t("check the bot token", "请核对令牌")
        if report.get("stopped") and bot.get("state") != "failed":
            state = t("offline", "离线")
        if bot.get("members"):
            state += t(" · join survey requires Server Members Intent", " · 入群问卷需要服务器成员权限")
        if bot.get("badges"):
            state += t(" · check roles channel and permissions", " · 请检查领牌频道和身份组权限")
        result.append(f"{name} · {state}")
        if safe_link(bot.get("link", "")):
            result.append(bot["link"])
    if report.get("stopped"):
        result.append(t("Stopped.", "已停止。"))
    return "\n".join(result)
