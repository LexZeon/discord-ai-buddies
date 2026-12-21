"""Local bilingual setup. No HTTP requests, plaintext config, or prefilled secrets."""
from __future__ import annotations

import os
import sys
import tkinter as tk
from tkinter import messagebox
import webbrowser

import cast
from language import Language
import settings

BG, INK, BLUE, MUTED = "#f3f7ff", "#142955", "#234fc8", "#465e81"
EDGE, READY = "#cedbf2", "#08776d"
FONT = "Microsoft YaHei UI" if sys.platform == "win32" else "Helvetica"
PORTAL = "https://discord.com/developers/applications"
DEEP = "https://platform.deepseek.com/api_keys"
HELP = "https://support.discord.com/hc/en-us/articles/206346498"
FIELD_LABELS = {
    "GUILD_ID": ("Server ID", "服务器 ID"),
    "GENERAL_CHANNEL_ID": ("Welcome channel ID", "欢迎频道 ID"),
    "ROLES_CHANNEL_ID": ("Roles channel ID", "身份组频道 ID"),
    "TEST_CHANNEL_ID": ("Auto-reply channel ID", "自动接话频道 ID"),
    "DEEPSEEK_API_KEY": ("DeepSeek API key", "DeepSeek API 密钥"),
}
for _name, _cn, _key in zip(cast.EN, cast.NAMES, settings.NAMES[1:], strict=True):
    FIELD_LABELS[_key] = (f"{_name} bot token", f"{_name} · {_cn} 令牌")


def button(parent, text, action, solid=False):
    return tk.Button(parent, text=text, command=action, font=(FONT, -13, "bold"),
                     bg=BLUE if solid else "#e3edff", fg="white" if solid else BLUE,
                     activebackground="#d2f4fb", activeforeground=INK,
                     bd=0, relief="flat", padx=14, pady=8, cursor="hand2")


def merge(local, values):
    """Blank preserves saved credentials. A lone dash clears a saved token."""
    data = dict(local)
    for name, raw in values.items():
        if "BUDDIES_" + name in os.environ:
            continue
        raw = raw.strip()
        if raw == "-" or (not raw and name in settings.IDS):
            data.pop(name, None)
        elif raw:
            data[name] = raw
    return data


class Setup:
    def __init__(self, root, lang, *, test=False, lock_scope=False):
        self.root, self.lang, self.test = root, lang, test
        self.local = {} if test else settings.saved()
        self.inputs, self.labels, self.badges = {}, [], {}
        self.saved = False
        self.lock_scope = lock_scope
        root.configure(bg=BG)
        root.withdraw()
        root.resizable(True, True)
        root.protocol("WM_DELETE_WINDOW", self.cancel)
        root.bind("<Escape>", lambda _: self.cancel())
        header = tk.Frame(root, bg=BG)
        header.pack(fill="x", padx=24, pady=(17, 12))
        self.lang_button = button(header, "", self.switch)
        self.lang_button.pack(side="right")
        self.label(header, "DISCORD AI BUDDIES", "DISCORD AI BUDDIES", 11, BLUE, True).pack(anchor="w")
        self.label(header, "Connect your buddies", "连接你的 AI 伙伴", 23, INK, True).pack(anchor="w")
        try:
            raw = tk.PhotoImage(file=str(settings.ASSETS / cast.AVATARS[0]), master=root)
            self.logo = raw.subsample(max(1, raw.width() // 64))
            root.iconphoto(True, self.logo)
        except tk.TclError:
            pass
        self.note = self.label(root, "Use your own credentials. Blank tokens keep saved values. Type a single - to clear one.",
                               "请使用自己的密钥和令牌。令牌留空保留原值，输入一个 - 可清除。")
        self.note.pack(anchor="w", padx=24, pady=(0, 12))
        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=24)
        for index in range(2):
            body.grid_columnconfigure(index, weight=1, uniform="col")
        left = self.card(body, 0)
        right = self.card(body, 1)
        self.label(left, "1    Server & model", "1    服务器与模型", 16, INK, True).pack(anchor="w")
        for name in ("GUILD_ID", "DEEPSEEK_API_KEY"):
            self.field(left, name)
        row = tk.Frame(left, bg="white")
        row.pack(fill="x", pady=(8, 12))
        self.link(row, "Copy IDs ↗", "如何复制 ID ↗", HELP).pack(side="left")
        self.link(row, "DeepSeek keys ↗", "管理 DeepSeek 密钥 ↗", DEEP).pack(side="right")
        tk.Frame(left, height=1, bg=EDGE).pack(fill="x", pady=(0, 10))
        self.label(left, "Optional channels", "可选频道", 15, INK, True).pack(anchor="w")
        self.label(left, "Leave blank to keep each feature off.", "留空即可关闭对应功能。", 12).pack(anchor="w")
        for name in settings.IDS[1:]:
            self.field(left, name)
        self.label(right, "2    Discord bots", "2    Discord 机器人", 16, INK, True).pack(anchor="w")
        for name in settings.NAMES[1:]:
            self.field(right, name)
        self.link(right, "Discord Developer Portal ↗", "Discord 开发者后台 ↗", PORTAL).pack(anchor="w", pady=(10, 0))
        self.label(root, "Start with one bot. Each extra account needs its own token. Enable Message Content for name calls.\n"
                         "A roles channel lets Koko create 18 badges and post a picker. Members then stay invisible to the bots until they opt in. A welcome channel enables greetings.",
                   "至少填一位伙伴的令牌。每个独立账号使用不同的令牌，按名字唤醒需要打开消息内容权限。\n"
                   "填写身份组频道后，Koko 可创建 18 个身份组并发布领牌消息，成员要自己选择可见，机器人才看得到。填写欢迎频道后，伙伴会问候新人。",
                   12, wrap=770).pack(fill="x", padx=24, pady=(12, 8))
        actions = tk.Frame(root, bg=BG)
        actions.pack(side="bottom", fill="x", padx=24, pady=(2, 18))
        self.ok = button(actions, "", self.submit, True)
        self.ok.pack(side="right")
        self.back = button(actions, "", self.cancel)
        self.back.pack(side="right", padx=8)
        self.label(actions, "Encrypted locally · No messages sent here", "本机加密保存 · 此窗口不发消息", 12, READY).pack(side="left")
        self.render()
        root.update_idletasks()
        width = min(max(root.winfo_reqwidth(), 820), root.winfo_screenwidth() - 24)
        height = root.winfo_reqheight()
        root.minsize(min(width, 760), height)
        x = max(0, (root.winfo_screenwidth() - width) // 2)
        y = max(0, (root.winfo_screenheight() - height) // 2 - 20)
        root.geometry(f"{width}x{height}+{x}+{y}")
        root.deiconify()
        root.lift()
        for key in ("GUILD_ID", *settings.NAMES):
            if not self.local.get(key) and self.inputs[key]["state"] == "normal":
                self.inputs[key].focus_set()
                break

    def card(self, parent, col):
        card = tk.Frame(parent, bg="white", highlightthickness=1, highlightbackground=EDGE,
                        padx=17, pady=13)
        card.grid(row=0, column=col, sticky="nsew", padx=(7, 0) if col else (0, 7))
        return card

    def label(self, parent, en, zh, size=13, color=MUTED, bold=False, wrap=0):
        widget = tk.Label(parent, bg=parent["bg"], fg=color, bd=0, justify="left", anchor="w",
                          wraplength=wrap, font=(FONT, -size, "bold" if bold else "normal"))
        self.labels.append((widget, en, zh))
        return widget

    def link(self, parent, en, zh, url):
        widget = self.label(parent, en, zh, 12, BLUE, True)
        widget.configure(cursor="hand2")
        widget.bind("<Button-1>", lambda _: webbrowser.open(url))
        return widget

    def field(self, parent, name):
        line = tk.Frame(parent, bg="white")
        line.pack(fill="x", pady=(8, 2))
        self.label(line, *FIELD_LABELS[name], 13, INK, True).pack(side="left")
        env = not self.test and "BUDDIES_" + name in os.environ
        if env:
            tag = ("Environment", "环境变量")
        elif self.lock_scope and name in settings.IDS:
            tag = ("Locked", "已锁定")
        elif self.local.get(name):
            tag = ("Saved", "已保存")
        else:
            tag = ("", "")
        self.label(line, *tag, 11, READY).pack(side="right")
        secret = name in settings.NAMES
        widget = tk.Entry(parent, show="●" if secret else "", relief="flat", bg="#f6f9ff",
                          fg=INK, width=28, font=(FONT, -14), highlightthickness=1,
                          highlightcolor=BLUE, highlightbackground=EDGE, exportselection=False)
        if not secret:
            widget.insert(0, os.getenv("BUDDIES_" + name, "") if env else self.local.get(name, ""))
        else:
            for seq in ("<<Copy>>", "<<Cut>>"):
                widget.bind(seq, lambda _: "break")
        if env or (self.lock_scope and not secret):
            widget.configure(state="disabled")
        widget.pack(fill="x", ipady=4)
        self.inputs[name] = widget

    def render(self):
        t = self.lang
        self.root.title(t("AI Buddies · Setup", "AI Buddies · 本机配置"))
        for label, en, zh in self.labels:
            label.configure(text=t(en, zh))
        self.lang_button.configure(text=t("中文", "English"))
        self.ok.configure(text=t("Save locally", "加密保存"))
        self.back.configure(text=t("Cancel", "取消"))

    def switch(self):
        try:
            self.lang.switch(self.lang("zh", "en"), remember=not self.test)
        except (OSError, settings.ConfigError) as exc:
            self.warn(exc)
            return
        self.render()

    def warn(self, exc):
        messagebox.showwarning(self.lang("Check setup", "请检查配置"), self.lang.error(exc), parent=self.root)

    def submit(self):
        if self.test:
            return
        try:
            data = merge(self.local, {k: v.get() for k, v in self.inputs.items()})
            settings.save_config(data)
        except (settings.ConfigError, OSError) as exc:
            self.warn(exc)
            return
        self.saved = True
        self.cancel()

    def cancel(self):
        for key in settings.NAMES:
            self.inputs[key].delete(0, "end")
        self.root.destroy()


def show(parent=None, *, lang=None, test=False, lock_scope=False):
    lang = lang or Language()
    root = tk.Toplevel(parent) if parent else tk.Tk()
    try:
        dialog = Setup(root, lang, test=test, lock_scope=lock_scope)
    except BaseException:
        root.destroy()
        raise
    if test:
        root.after(100, dialog.switch)
        root.after(250, dialog.cancel)
    if parent:
        root.transient(parent)
        root.grab_set()
        parent.wait_window(root)
    else:
        root.mainloop()
    return dialog.saved
