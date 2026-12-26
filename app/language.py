"""Language preferences for the operator UI. Discord chat language is independent."""
from __future__ import annotations

import locale
import os
import re

import settings


def preferred():
    override = os.getenv("BUDDIES_LANG", "").lower()
    if override in ("zh", "en"):
        return override
    try:
        saved = (settings.BASE / "language").read_text(encoding="ascii").strip()
        if saved in ("zh", "en"):
            return saved
    except (OSError, UnicodeError):
        pass
    try:
        local = locale.getlocale()[0] or ""
    except ValueError:
        local = ""
    return "zh" if local.lower().startswith(("zh", "chinese")) else "en"


class Language:
    def __init__(self, code=None):
        self.code = code or preferred()

    def __call__(self, en, zh):
        return zh if self.code == "zh" else en

    def switch(self, code, *, remember=True):
        if code not in ("en", "zh"):
            raise ValueError("Unknown language")
        if remember:
            settings.atomic_write(settings.BASE / "language", code.encode("ascii"))
        self.code = code

    def error(self, exc):
        if isinstance(exc, settings.ConfigError):
            message = str(exc)
            if self.code == "en":
                return message
            if message in _CONFIG:
                return _CONFIG[message]
            for field in settings.FIELDS:
                if field in message:
                    if field in settings.IDS:
                        return f"请在 Discord 开发者模式下复制数字 ID，检查 {field}。"
                    return f"请检查 {field}，完整粘贴密钥或令牌，不要添加前缀或空格。"
            return "无法打开本地配置，请检查目录权限和保存时使用的账户。"
        return self("Check the data directory and permissions.", "请检查数据目录和读写权限。")

    def status(self, text):
        if text in _CHAT_ERRORS:
            return self(text, _CHAT_ERRORS[text])
        if self.code == "zh":
            return text
        if match := re.fullmatch(r"网络中断 · (\d+) 秒后重试", text):
            return f"Retry in {match[1]}s"
        return " · ".join(_STATUS.get(part, part) for part in text.split(" · "))


_CONFIG = {
    "Add a Discord bot token for at least one character.": "请至少为一位角色填写 Discord Bot Token。",
    "Each character needs a different Discord bot token.": "每位角色都需要不同的 Discord Bot Token。",
    "Join greetings and badge setup need Koko's token.": "入群欢迎和身份组功能需要填写 Koko 的令牌。",
    "Use a separate channel for the role picker.": "请给身份组选择器单独指定一个频道。",
    "Use an owner-only BUDDIES_HOME directory (mode 0700).": "请将 BUDDIES_HOME 目录权限设为 0700。",
    "Use an owner-only local storage key (mode 0600).": "请将本地存储密钥文件的权限设为 0600。",
    "Local configuration could not be read. Check the account and BUDDIES_HOME.":
        "无法读取本地配置，请检查当前账户和 BUDDIES_HOME 目录。",
    "Select one Discord server before connecting.": "连接前请先选择一个 Discord 服务器。",
    "Choose a private BUDDIES_HOME folder outside this repository.": "请选择项目目录之外的私有 BUDDIES_HOME 文件夹。",
}

_STATUS = {
    "未配置独立账号": "No token",
    "重复的机器人令牌，已跳过": "Duplicate token",
    "正在连接 Discord…": "Connecting…",
    "Discord 拒绝连接，请检查机器人权限": "Check intents",
    "正在检查可用的 Discord 功能": "Checking intents…",
    "登录失败，请核对机器人令牌": "Invalid token",
    "Discord 拒绝连接，请检查账号和权限": "Access denied",
    "Discord 拒绝连接，请核对机器人令牌和权限": "Access denied",
    "连接验证失败，请检查网络设置": "TLS check failed",
    "连接失败，请检查网络和 Discord 服务": "Connection failed",
    "正在重新连接…": "Reconnecting…",
    "连接中断": "Disconnected",
    "等待恢复": "Reconnecting",
    "令牌与角色不符，请核对": "Account mismatch",
    "请邀请到已配置的服务器": "Invite needed",
    "正在准备自选身份牌": "Preparing badges",
    "在线": "Online",
    "正在准备表情选牌": "Setting up reactions",
    "名字、@、私信": "Names, @, DM",
    "@ 和私信": "@ and DM only",
    "入群问卷": "Join survey",
    "手动问卷": "Manual survey",
    "待配置身份牌": "Badges pending",
    "检查 #roles": "Check roles channel",
    "检查添加反应权限": "Check Add Reactions",
    "检查可见身份组": "Check visibility roles",
    "缺少密钥": "Missing key",
    "表情选牌未完成，请检查身份组设置": "Check reaction roles",
    "入群欢迎未全部完成，请检查 #general 和身份组权限": "Check welcome and badge permissions",
    "已离开服务器": "Left server",
    "请检查发言和历史权限": "Check chat permissions",
    "回复失败，请检查连接和频道权限": "Could not reply",
    "本次自动接话未发送，请检查服务和频道权限": "Auto-reply failed",
    "小档案未保存，请检查本机存储": "Profile save failed",
    "没能查看 DeepSeek 的状态": "Could not check DeepSeek",
    "未连接": "Offline",
    "已配置": "Ready",
    "待填 Bot Token": "No token",
    "等待连接": "Starting…",
    "等待邀请": "Invite needed",
}

_CHAT_ERRORS = {
    "I got an empty answer twice. Please try again in a moment.": "连续两次收到空回复，请稍后重试。",
    "The AI service timed out. Please try again in a moment.": "AI 服务超时，请稍后重试。",
    "I couldn’t reach the AI service. Please try again shortly.": "无法连接 AI 服务，请稍后重试。",
    "The AI service is busy. Please try again in a moment.": "AI 服务繁忙，请稍后重试。",
    "Chat needs a server admin’s attention. Please let them know.": "请检查 DeepSeek 的配置和余额。",
    "Sorry, I can’t chat right now. If this goes on, please tell the server owner.": "没法聊天，请检查 DeepSeek 的余额和密钥。",
    "I couldn’t read the AI service’s response. Please try again.": "AI 服务响应格式异常，请重试。",
    "The AI service is unavailable right now. Please try again later.": "AI 服务暂时不可用，请稍后重试。",
    "I couldn’t finish this reply. Please try again or tell a server admin.": "回复失败，请重试或检查配置。",
}
