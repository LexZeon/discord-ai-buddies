"""Desktop control panel. Tk owns the UI. One background asyncio loop owns networking."""
from __future__ import annotations

from language import Language
import asyncio
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from urllib.parse import urlsplit

import cast
import keybox
import settings
from keybox import BG, BLUE, FONT, INK, MUTED
from runtime import REFUSED

EDGE = "#cdddf7"
MINT = "#08776d"


def label(parent, text, size=13, color=MUTED, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, bd=0,
                    font=(FONT, -size, "bold" if bold else "normal"), **kw)


def button(parent, text, command, solid=False):
    widget = keybox.button(parent, text, command, solid)
    widget.configure(font=(FONT, -13, "bold"), padx=12, pady=7)
    return widget


class Worker:
    def __init__(self, events, lang):
        self.events, self.lang = events, lang
        self.loop = asyncio.new_event_loop()
        self.conversations = {}
        self.brief = ""
        self.day = ""
        self.squad = None
        self.starting = None
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_forever()
        finally:
            self.loop.close()

    def submit(self, coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop)

    async def local(self, i, text):
        """A blank input here means an explicit request for a preview."""
        t = self.lang
        speaker = cast.EN[i] if text else t("Digest preview", "简报预览")
        try:
            import aiohttp
            import brain
            import digest
            import news
        except ImportError:
            self.events.put(("reply", i, t("Notice", "提示"), t("Run deploy.py to install dependencies.", "请用 deploy.py 安装依赖。")))
            return
        try:
            key = settings.load()[0]
            day = brain.now().date().isoformat()
            if text and not key:
                raise brain.ServiceError("请在设置中填写 DeepSeek API Key。", "setup")
            async with aiohttp.ClientSession() as session:
                client = brain.DeepSeek(session, key)
                if text:
                    if i not in self.conversations:
                        self.conversations[i] = brain.Conversation(client.complete, voice=i)
                    convo = self.conversations[i]
                    convo.complete = client.complete
                    try:
                        reply = await convo.chat((0, 0), text, self.brief if self.day == day else "")
                    finally:
                        # The session is scoped to this request. Keep only conversation state.
                        convo.complete = None
                else:
                    items = await news.collect(session)
                    self.brief, _ = await digest.compose(items, client.complete, day, t.code)
                    self.day = day
                    reply = self.brief or t("No recent AI news available. Try again later.", "暂时没有近期 AI 新闻，请稍后重试。")
        except brain.ServiceError as exc:
            speaker, reply = t("Notice", "提示"), t(brain.chat_error(exc), str(exc))
        except Exception:
            speaker, reply = t("Notice", "提示"), t("Check your connection and API key.", "请检查网络和密钥配置后重试。")
        self.events.put(("reply", i, speaker, reply))

    async def connect(self):
        t = self.lang
        note = t("Discord stopped.", "Discord 已停止。")
        try:
            from brain import model_available
            from service import Squad
            data = settings.read()
            values = settings.configure(data)
            self.events.put(("starting", [i for i, v in enumerate(values[1:]) if v]))
            self.starting = asyncio.create_task(model_available(values[0]))
            if not await self.starting:
                self.events.put(("model", "failed"))
                note = t("Check the DeepSeek key, network and model name.", "请检查 DeepSeek 密钥、网络和模型名称。")
                return
            self.events.put(("model", "ready"))
            self.squad = Squad(self.notify)
            self.squad.model_state = lambda word: self.events.put(("chat", word))
            await self.squad.run(values)
        except settings.ConfigError as exc:
            note = t.error(exc)
        except Exception:
            note = t("Check bot settings and your connection.", "连接失败，请检查机器人配置和网络。")
        finally:
            self.starting = None
            self.squad = None
            self.events.put(("stopped", note))

    def notify(self, index, text, url=""):
        self.events.put(("status", index, text, url))

    async def disconnect(self):
        if self.starting is not None and not self.starting.done():
            self.starting.cancel()
        if self.squad is not None:
            await self.squad.stop()

    async def shutdown(self):
        try:
            await asyncio.wait_for(self.disconnect(), 3)
        except Exception:
            pass
        tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self.loop.shutdown_asyncgens()


class Panel:
    def __init__(self, root, test=False, *, lang=None, runtime=None):
        self.lang = lang or Language()
        self.runtime = runtime
        self.ui = []
        self.states = [("未连接", "")] * len(cast.EN)
        self.initial = [True] * len(cast.EN)
        self.root = root
        self.test = test
        self.events = queue.SimpleQueue()
        self.worker = Worker(self.events, self.lang)
        self.index = 0
        self.online = self.busy = self.closing = self.stopping = False
        self.images, self.cards, self.status, self.chats = [], [], [], []
        self.drafts = [""] * len(cast.EN)
        root.title("Discord AI Buddies")
        root.configure(bg=BG)
        root.minsize(800, 548)
        root.geometry("952x670")
        root.protocol("WM_DELETE_WINDOW", self.close)

        header = tk.Frame(root, bg=BG)
        header.pack(fill="x", padx=20, pady=(14, 10))
        self.toggle = button(header, "启动 Discord", self.discord, True)
        self.toggle.pack(side="right")
        self.setup = button(header, "", self.configure)
        self.setup.pack(side="right", padx=9)
        self.ui.append((self.setup, "Settings", "配置"))
        self.language_button = button(header, "", self.switch)
        self.language_button.pack(side="right")
        label(header, "DISCORD AI BUDDIES", 12, BLUE, True).pack(anchor="w")
        heading = label(header, "", 22, INK, True)
        heading.pack(anchor="w")
        self.ui.append((heading, "Who’s on your mind?", "今天想跟谁聊？"))

        team = tk.Frame(root, bg=BG)
        team.pack(fill="x", padx=16)
        for i, name in enumerate(cast.EN):
            team.columnconfigure(i, weight=1, uniform="cards")
            card = tk.Frame(team, bg="white", highlightthickness=2, highlightbackground=EDGE)
            card.grid(row=0, column=i, sticky="nsew", padx=4)
            self.cards.append(card)
            pic = tk.Frame(card, width=90, height=90, bg="white")
            pic.pack(pady=(6, 1))
            pic.pack_propagate(False)
            try:
                raw = tk.PhotoImage(master=root, file=str(settings.ASSETS / cast.AVATARS[i]))
                image = raw.subsample(max(1, round(max(raw.width(), raw.height()) / 82)))
                self.images.append(image)
                tk.Label(pic, image=image, bg="white", bd=0).pack(expand=True)
                if not i:
                    root.iconphoto(True, image)
            except tk.TclError:
                label(pic, name[0], 34, BLUE, True).pack(expand=True)
            label(card, name, 17, INK, True).pack()
            descriptor = label(card, "", 12)
            descriptor.pack()
            self.ui.append((descriptor, ("Bubbly", "Prickly & kind", "Soft-spoken", "Quiet & clever",
                                         "Play-by-play", "Mischievous")[i],
                            f"{cast.NAMES[i]} · {cast.STYLES[i]}"))
            for w in (card, *card.winfo_children(), *pic.winfo_children()):
                w.configure(cursor="hand2")
                w.bind("<Button-1>", lambda e, n=i: self.select(n))
            bar = tk.Frame(card, bg="white", height=56)
            bar.pack(fill="x")
            bar.pack_propagate(False)
            state = label(bar, "未连接", 12, MUTED, wraplength=120)
            state.pack(expand=True)
            invite = button(bar, "邀请加入 ↗", lambda: None)
            invite.configure(pady=0, padx=6, font=(FONT, -12, "bold"))
            self.status.append((state, invite))
            self.ui.append((invite, "Invite ↗", "邀请加入 ↗"))

        controls = tk.Frame(root, bg=BG)
        controls.pack(fill="x", padx=20, pady=(10, 7))
        self.title = label(controls, "", 15, INK, True)
        self.title.pack(side="left")
        self.preview = button(controls, "简报预览", lambda: self.request(False))
        self.preview.pack(side="right")
        self.clear = button(controls, "清空对话", self.forget)
        self.clear.pack(side="right", padx=8)
        self.ui.extend([(self.preview, "Preview digest", "简报预览"), (self.clear, "Clear chat", "清空对话")])

        footer = tk.Frame(root, bg=BG)
        footer.pack(side="bottom", fill="x", padx=20, pady=(7, 12))
        self.info = label(footer, "试聊调用 DeepSeek，聊天记录只留在内存。简报仅预览。", 12)
        self.info.pack(anchor="w")
        compose = tk.Frame(root, bg=BG)
        compose.pack(side="bottom", fill="x", padx=20, pady=(10, 0))
        self.send = button(compose, "发送", lambda: self.request(True), True)
        self.send.pack(side="right", padx=(10, 0))
        self.ui.append((self.send, "Send", "发送"))
        self.input = tk.Entry(compose, bg="white", fg=INK, bd=0, font=(FONT, -15),
                              highlightthickness=1, highlightbackground=EDGE, highlightcolor=BLUE)
        self.input.pack(fill="x", expand=True, ipady=8)
        self.input.bind("<Return>", lambda e: self.request(True))
        body = tk.Frame(root, bg="white", highlightthickness=1, highlightbackground=EDGE)
        body.pack(fill="both", expand=True, padx=20)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.scroll = tk.Scrollbar(body)
        self.scroll.grid(row=0, column=1, sticky="ns")
        for i, name in enumerate(cast.EN):
            box = tk.Text(body, width=1, height=1, bg="white", fg=INK, bd=0, wrap="word",
                          padx=16, pady=10, spacing2=3, font=(FONT, -14), state="disabled")
            box.tag_configure("speaker", foreground=BLUE, font=(FONT, -13, "bold"), spacing1=4)
            box.tag_configure("notice", foreground=MUTED, font=(FONT, -13))
            self.chats.append(box)
        self.select(0)
        self.render()
        if not test:
            self.offline_status()
        root.after(80, self.poll)

    def switch(self):
        try:
            self.lang.switch(self.lang("zh", "en"), remember=not self.test)
        except (settings.ConfigError, OSError) as exc:
            self.info.configure(text=self.lang.error(exc))
            return
        self.render()

    def render(self):
        t = self.lang
        self.root.title(t("Discord AI Buddies", "Discord AI 伙伴"))
        self.language_button.configure(text=t("中文", "English"))
        self.toggle.configure(text=(t("Stopping…", "正在停止…") if self.stopping else
                                    t("Stop Discord", "停止 Discord") if self.online else
                                    t("Start Discord", "启动 Discord")))
        for widget, en, zh in self.ui:
            widget.configure(text=t(en, zh))
        for i, (text, url) in enumerate(self.states):
            self.update_status(i, text, url)
            if self.initial[i]:
                self.greet(i)
        self.title.configure(text=t("Local chat", "本地试聊") + "   /   " + cast.EN[self.index])
        self.info.configure(text=t("Local chat uses DeepSeek. Preview messages stay out of Discord.",
                                   "试聊调用 DeepSeek，记录只留在本机内存。简报仅预览。"))

    def offline_status(self):
        try:
            configured = [bool(value) for value in settings.load()[1:]]
        except Exception:
            self.info.configure(text=self.lang("Could not read local settings.", "当前账户无法读取配置。"))
            return
        for i, ready in enumerate(configured):
            self.update_status(i, "已配置 · 未连接" if ready else "待填 Bot Token")
        if not any(configured):
            self.info.configure(text=self.lang("Open Settings to add bot tokens.", "点「配置」填写 Discord Bot Token。"))

    def write(self, i, speaker, text):
        if speaker:
            self.initial[i] = False
        box = self.chats[i]
        box.configure(state="normal")
        if speaker:
            box.insert("end", speaker + "\n", "speaker")
        box.insert("end", text + "\n\n", "" if speaker else "notice")
        if int(box.index("end").split(".")[0]) > 600:
            box.delete("1.0", "101.0")
        box.configure(state="disabled")
        box.see("end")

    def greet(self, i):
        self.initial[i] = True
        box = self.chats[i]
        box.configure(state="normal")
        box.delete("1.0", "end")
        self.write(i, "", self.lang(
            f"Try chatting with {cast.EN[i]}. Only DeepSeek receives this preview.\n"
            "Ask about a paper, pitch an app, or try a silly creative prompt.",
            f"在这里和 {cast.EN[i]} 试聊，内容会发给 DeepSeek，不会发到 Discord。\n"
            "聊聊你的研究点子、创业计划，或者一起想个有趣的 AI 作品。"))

    def select(self, i):
        self.drafts[self.index] = self.input.get()
        self.input.delete(0, "end")
        self.input.insert(0, self.drafts[i])
        self.cards[self.index].configure(highlightbackground=EDGE)
        self.chats[self.index].grid_remove()
        self.index = i
        self.cards[i].configure(highlightbackground=BLUE)
        self.title.configure(text=self.lang("Local chat", "本地试聊") + "   /   " + cast.EN[i])
        box = self.chats[i]
        self.scroll.configure(command=box.yview)
        box.configure(yscrollcommand=self.scroll.set)
        box.grid(row=0, column=0, sticky="nsew")
        self.input.focus_set()

    def configure(self):
        if self.test or self.online:
            return
        try:
            saved = keybox.show(self.root, lang=self.lang)
        except (OSError, settings.ConfigError) as exc:
            self.info.configure(text=self.lang.error(exc))
            return
        self.render()
        if saved:
            self.worker.loop.call_soon_threadsafe(self.worker.conversations.clear)
            self.worker.brief = self.worker.day = ""
            self.offline_status()
            self.info.configure(text=self.lang("Saved. Start Discord to connect.", "已保存。点击「启动 Discord」连接。"))

    def forget(self):
        if self.busy:
            return
        i = self.index
        self.worker.loop.call_soon_threadsafe(self.worker.conversations.pop, i, None)
        self.chats[i].configure(state="normal")
        self.chats[i].delete("1.0", "end")
        self.greet(i)

    def request(self, chat):
        if self.busy or self.test or self.closing:
            return
        text = self.input.get().strip() if chat else ""
        if chat:
            if not text:
                return
            import brain
            if brain.SECRET.search(text) or len(text) > 3000:
                self.info.configure(text=self.lang("Remove any keys and use at most 3,000 characters.", "请移除消息中的密钥，并将输入控制在 3000 字以内。"))
                return
            self.write(self.index, self.lang("You", "你"), text)
            self.input.delete(0, "end")
        self.busy = True
        for control in (self.send, self.preview, self.clear):
            control.configure(state="disabled")
        name = cast.EN[self.index]
        self.info.configure(text=self.lang(f"{name} is thinking…", f"{name} 正在想…") if chat
                            else self.lang("Preparing a local preview…", "正在整理新闻，仅在本机预览…"))
        self.worker.submit(self.worker.local(self.index, text))

    def discord(self):
        if self.test or self.closing:
            return
        if self.online:
            self.stopping = True
            self.toggle.configure(text=self.lang("Stopping…", "正在停止…"), state="disabled")
            self.worker.submit(self.worker.disconnect())
        else:
            self.online = True
            self.setup.configure(state="disabled")
            self.toggle.configure(text=self.lang("Stop Discord", "停止 Discord"))
            self.info.configure(text=self.lang("Connecting. See each account’s status below its avatar.",
                                               "正在连接 Discord，每个角色的连接状态显示在头像下方。"))
            for i in range(len(self.cards)):
                self.update_status(i, "等待连接")
            self.worker.submit(self.worker.connect())

    def update_status(self, i, text, url=""):
        if not 0 <= i < len(self.status):
            return
        state, invite = self.status[i]
        invite.pack_forget()
        self.states[i] = (text, url)
        full = self.lang.status(text)
        short = self.lang.status("等待邀请") if url else full
        if "在线" in text:
            short = " · ".join(full.split(" · ")[:2])
        elif len(short) > 28:
            short = short.split("，")[0][:26] + "…"
        if short != full:
            self.info.configure(text=f"{cast.EN[i]}   ·   {full}")
        state.configure(text=short, fg=MINT if "在线" in text else MUTED)
        if url:
            link = urlsplit(url)
            if link.scheme == "https" and link.netloc == "discord.com" and link.path in (
                    "/oauth2/authorize", "/api/oauth2/authorize"):
                invite.configure(command=lambda: webbrowser.open(url))
                invite.pack(side="bottom", pady=(0, 3))

    def poll(self):
        if self.closing:
            return
        while not self.events.empty():
            kind, *data = self.events.get()
            if kind == "starting" and self.runtime:
                self.runtime.reset(data[0])
                self.runtime.model = "unchecked"
            elif kind == "model" and self.runtime:
                self.runtime.model = data[0]
            elif kind == "chat" and self.runtime:
                self.runtime.model_state(data[0])
                if data[0] in REFUSED:
                    self.info.configure(text=self.lang(
                        "DeepSeek refuses every chat. Check the credit and the key.",
                        "DeepSeek 拒绝了所有聊天，请检查余额和密钥。"))
            elif kind == "status":
                self.update_status(*data)
                if self.runtime:
                    self.runtime.notify(*data)
            elif kind == "reply":
                self.busy = False
                self.write(*data)
                for control in (self.send, self.preview, self.clear):
                    control.configure(state="normal")
                self.info.configure(text=self.lang("Local preview updated. History stays in memory.",
                                                   f"{cast.EN[data[0]]} 的试聊窗口已更新。记录只留在本机内存。"))
            elif kind == "stopped":
                self.online = False
                self.toggle.configure(text=self.lang("Start Discord", "启动 Discord"), state="normal")
                self.setup.configure(state="normal")
                if self.runtime:
                    self.runtime.reset()
                self.info.configure(text=data[0])
                for i, (state, invite) in enumerate(self.status):
                    text = self.states[i][0]
                    if self.stopping or "在线" in text or text.startswith(("等待连接", "正在连接", "连接中")):
                        self.update_status(i, "未连接")
                self.stopping = False
        if self.runtime and self.runtime.tick():
            self.close()
            return
        self.root.after(80, self.poll)

    def close(self):
        if self.closing:
            return
        self.closing = True
        self.root.withdraw()
        worker = self.worker
        done = worker.submit(worker.shutdown())
        done.add_done_callback(lambda _: worker.loop.call_soon_threadsafe(worker.loop.stop))

        def finish(remaining=100):
            if worker.thread.is_alive() and remaining:
                self.root.after(50, finish, remaining - 1)
            else:
                self.root.destroy()
        finish()


class LaunchSignal:
    """One panel per Windows session. Later shortcuts signal the running copy."""
    def __init__(self, name="DiscordAIBuddies-Panel"):
        import ctypes as ct
        from ctypes import wintypes as w
        self.api = api = ct.WinDLL("kernel32", use_last_error=True)
        api.CreateEventW.argtypes = [ct.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR]
        api.CreateEventW.restype = w.HANDLE
        api.SetEvent.argtypes = [w.HANDLE]
        api.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
        api.WaitForSingleObject.restype = w.DWORD
        api.CloseHandle.argtypes = [w.HANDLE]
        self.show = api.CreateEventW(None, False, False, "Local\\"+name+"-show")
        self.existing = ct.get_last_error() == 183
        self.connect = api.CreateEventW(None, False, False, "Local\\"+name+"-connect")
        if not self.show or not self.connect:
            raise ct.WinError(ct.get_last_error())

    def request(self, online):
        self.api.SetEvent(self.connect if online else self.show)

    def read(self):
        start = self.api.WaitForSingleObject(self.connect,0)==0
        show = self.api.WaitForSingleObject(self.show,0)==0
        return start or show, start

    def close(self):
        self.api.CloseHandle(self.connect)
        self.api.CloseHandle(self.show)


def launch(lang, *, runtime=None, online=True, test=False, signal=None):
    root = tk.Tk()
    panel = Panel(root, test, lang=lang, runtime=runtime)

    def poll_launch():
        if panel.closing:
            return
        show, start = signal.read()
        if show:
            root.deiconify()
            root.lift()
        if start and not panel.online and not panel.stopping:
            panel.discord()
        root.after(400, poll_launch)

    if signal:
        root.after(400, poll_launch)
    if test:
        assert len(panel.images) == len(cast.EN)
        root.after(140, panel.switch)
        root.after(350, panel.close)
    elif online:
        root.after(250, panel.discord)
    root.mainloop()
