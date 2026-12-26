"""Local lifecycle, preflight and interactive setup used by deploy.py."""
from __future__ import annotations

import argparse
import asyncio
import getpass
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import time
import warnings

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cast
from language import Language
import runtime
import settings


def args_for(t, argv):
    parser = argparse.ArgumentParser(prog="deploy.py", description=t(
        "Deploy Discord AI Buddies for a single server.",
        "为一个 Discord 服务器部署 AI 伙伴。"))
    group = parser.add_mutually_exclusive_group()
    actions = {
        "agent": t("Test, configure, start and check all accounts.", "依次自检、配置、启动并验证所有账号。"),
        "start": t("Start in the background and verify readiness (default).", "后台启动并检查上线状态（默认）。"),
        "serve": t("Run in the foreground until stopped.", "在前台运行，直到主动停止。"),
        "desktop": t("Open the bilingual desktop panel and connect.", "打开双语控制面板并连接。"),
        "configure": t("Edit local settings without going online.", "编辑本机配置，不连接网络。"),
        "doctor": t("Validate local configuration without contacting any service.", "离线检查本机配置。"),
        "status": t("Check this installation’s heartbeat.", "查看当前实例的在线状态。"),
        "stop": t("Gracefully stop this installation.", "正常停止当前实例。"),
        "check": t("Run the offline regression suite.", "运行离线回归测试。"),
        "test-ui": t("Smoke test both interface languages without credentials.", "离线测试中英文界面。"),
    }
    for flag, help_text in actions.items():
        group.add_argument("--" + flag, action="store_const", dest="action", const=flag, help=help_text)
    group.add_argument("--server", choices=("install", "update", "status", "stop", "start", "remove"), help=t(
        "Keep the buddies online on a Windows PC, without anybody signing in.",
        "让一台 Windows 电脑一直运行伙伴们，不需要有人登录。"))
    parser.add_argument("--host", help=t("The PC to use with --server, by its ssh name. Without it, this PC.",
                                         "配合 --server 使用，填另一台电脑的 ssh 名称。不填就是本机。"))
    parser.set_defaults(action="start")
    parser.add_argument("--lang", choices=("en", "zh"), help=t("Interface language.", "界面语言。"))
    parser.add_argument("--no-input", action="store_true", help=t(
        "Exit if configuration is missing. Never show a dialog.", "配置不足时退出，不弹窗。"))
    parser.add_argument("--terminal", action="store_true", help=t(
        "Use a private interactive terminal for setup.", "在本机交互终端中隐藏输入。"))
    args = parser.parse_args(argv)
    if args.server:
        args.action = "server"
    elif args.host is not None:
        parser.error("--host needs --server")
    return args


def terminal_setup(t):
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        print(t("Open an interactive terminal or inject BUDDIES_* variables through your secret manager.",
                "请打开本机交互终端，或通过密钥管理器注入 BUDDIES_* 环境变量。"))
        return False
    data = settings.saved()
    print(t("Enter keeps the saved value. A single - clears a field. Secrets are hidden.",
            "回车保留原有设置，单独输入 - 清除一项。密钥输入不可见。"))
    print(t("Optional channels enable public greetings, 18 badge roles with opt-in visibility and the one-minute responder.",
            "填写可选频道可开启公开欢迎、创建 18 个身份组（成员默认对机器人隐形）、启用一分钟自动接话。"))
    try:
        for name in settings.FIELDS:
            if "BUDDIES_" + name in os.environ:
                continue
            prompt = name + (t(" [saved]", " [已保存]") if data.get(name) else "") + " > "
            if name in settings.NAMES:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", getpass.GetPassWarning)
                    value = getpass.getpass(prompt).strip()
            else:
                value = input(prompt).strip()
            if value == "-":
                data.pop(name, None)
            elif value:
                data[name] = value
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
        print(t("Setup canceled. No changes saved.", "已取消配置，未保存更改。"))
        return False
    settings.save_config(data)
    return True


def setup(t, args):
    if args.no_input:
        return False
    if not args.terminal and (sys.platform in ("win32", "darwin") or os.getenv("DISPLAY")):
        try:
            import tkinter
            import keybox
        except ImportError:
            pass
        else:
            try:
                return keybox.show(lang=t)
            except tkinter.TclError:
                pass
    return terminal_setup(t)


def configured(t, args):
    data = settings.read()
    try:
        settings.validate(data)
    except settings.ConfigError as exc:
        print(t.error(exc))
        required = [name for name in ("GUILD_ID", "DEEPSEEK_API_KEY") if not data.get(name)]
        if not enabled(data):
            required.append(t("at least one bot token", "至少一个 Bot Token"))
        if required:
            print(t("Missing", "待填") + " · " + ", ".join(required))
        if args.action == "doctor" or not setup(t, args):
            print(t("Run deploy.py --configure locally. Never paste tokens into a chat.",
                    "请在本机运行 deploy.py --configure，不要把密钥发到聊天里。"))
            return None
        data = settings.read()
        settings.validate(data)
    return data


def enabled(data):
    return [i for i, name in enumerate(settings.NAMES[1:]) if data.get(name)]


async def serve(data, health, t, *, foreground):
    from brain import model_available
    from service import Squad
    values = settings.configure(data)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    if sys.platform != "win32":
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
    health.tick(force=True)
    if not await model_available(values[0]):
        health.model = "failed"
        if foreground:
            print(t("DeepSeek preflight failed. Check the API key, model name and network.",
                    "DeepSeek 预检失败，请检查 API 密钥、模型名称和网络。"))
        return 1
    health.model = "ready"
    if health.tick(force=True) or stop.is_set():
        return 0

    def notify(index, text, url=""):
        health.notify(index, text, url)
        if foreground:
            print(f"{cast.EN[index]} · {t.status(text)}", flush=True)
            if url and runtime.safe_link(url):
                print(url, flush=True)

    squad = Squad(notify)
    squad.model_state = health.model_state
    job = asyncio.create_task(squad.run(values))
    try:
        while not job.done():
            if stop.is_set() or health.tick():
                return 0
            await asyncio.wait((job,), timeout=0.4)
        await job
        return 1  # All clients disconnected without a stop request.
    finally:
        await squad.stop()
        await asyncio.gather(job, return_exceptions=True)


def desktop(data, health, t):
    import desktop as panel
    settings.configure(data)
    marker = None
    if sys.platform == "win32":
        marker = panel.LaunchSignal(f"DiscordAIBuddies-{settings.GUILD_ID}")
    try:
        panel.launch(t, runtime=health, signal=marker)
    finally:
        if marker:
            marker.close()
    return 0


def run_here(data, t, action):
    with runtime.Lock(settings.BASE):
        child_session = os.environ.pop("_BUDDIES_CHILD", "")
        health = runtime.Runtime(enabled(data), action, session=child_session or None)
        try:
            health.tick(force=True)
            if action == "desktop":
                return desktop(data, health, t)
            return asyncio.run(serve(data, health, t, foreground=not child_session))
        finally:
            health.tick(force=True, stopped=True)


def status(t):
    if not runtime.running(settings.BASE):
        print(t("AI Buddies is stopped.", "AI 伙伴未运行。"))
        return 3
    report = runtime.snapshot(settings.BASE)
    print(runtime.describe(report, t))
    return 0 if runtime.ready(report) else 1


def start(t, *, timeout=65):
    if runtime.running(settings.BASE):
        return status(t)
    session = secrets.token_hex(16)
    options = {}
    if sys.platform == "win32":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    env = dict(os.environ, _BUDDIES_CHILD=session, PYTHONUTF8="1")
    child = subprocess.Popen(
        [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()),
         "--serve", "--no-input", "--lang", t.code],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        cwd=Path(__file__).resolve().parents[1], env=env, close_fds=True, **options)
    print(t("Checking DeepSeek and waiting for Discord…", "正在验证 DeepSeek，等待 Discord 上线…"), flush=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        report = runtime.snapshot(settings.BASE)
        if report.get("session") == session and runtime.settled(report):
            print(runtime.describe(report, t))
            return 0 if runtime.ready(report) and child.poll() is None else 1
        if child.poll() is not None:
            if runtime.running(settings.BASE):
                return status(t)
            print(t("Startup failed. Run deploy.py --serve for diagnostics.",
                    "启动失败，请用 deploy.py --serve 在前台查看诊断信息。"))
            return 1
        time.sleep(0.4)
    print(t("Still waiting. Check again with deploy.py --status.",
            "仍在等待，请稍后用 deploy.py --status 复查。"))
    return status(t)


def stop(t, *, timeout=30):
    if not runtime.running(settings.BASE):
        print(t("Already stopped.", "当前没有运行中的实例。"))
        return 0
    session = runtime.snapshot(settings.BASE).get("session")
    if not runtime.request_stop(settings.BASE, session):
        print(t("No current heartbeat. No process was killed.", "暂无有效心跳，未强制结束任何进程。"))
        return 1
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not runtime.running(settings.BASE):
            print(t("AI Buddies stopped.", "AI 伙伴已停止。"))
            return 0
        time.sleep(0.25)
    print(t("Stop requested. Check again with --status.", "已请求停止，请稍后用 --status 确认。"))
    return 1


def verify():
    """Run the offline tests without any credential in reach."""
    script = Path(__file__).resolve().parents[1] / "tests" / "verify.py"
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(
        ("BUDDIES_", "DISCORD_", "DEEPSEEK_")) and not k.upper().endswith(("_BOT_TOKEN", "_API_KEY"))}
    return subprocess.call([sys.executable, "-I", "-B", "-X", "utf8", str(script)], env=env)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    language = next((argv[i+1] for i, x in enumerate(argv[:-1]) if x == "--lang"), None)
    t = Language(language if language in ("zh", "en") else None)
    args = args_for(t, argv)
    if args.lang:
        t.switch(args.lang, remember=False)
    try:
        if args.action == "server":
            import server
            data = configured(t, args) if args.server == "install" or args.server == "update" and settings.VAULT.exists() else None
            if args.server == "install" and data is None:
                return 2
            return server.main(args.server, args.host, t, data)
        if args.action in ("start", "agent", "serve", "desktop") and (settings.BASE / "on-server").is_file():
            print(t("The buddies run on a server. A second copy would answer twice. Use --server status, "
                    "or bring them back with --server remove.",
                    "伙伴们在服务器上运行，再开一份会重复回复。用 --server status 查看，或用 --server remove 搬回来。"))
            return 1
        if args.action == "status":
            return status(t)
        if args.action == "stop":
            return stop(t)
        if args.action == "agent" and runtime.running(settings.BASE):
            return status(t)
        if args.action in ("check", "agent"):
            result = verify()
            if result or args.action == "check":
                return result
            args.action = "start"
        if args.action == "test-ui":
            import desktop as panel
            import keybox
            keybox.show(lang=t, test=True)
            panel.launch(t, online=False, test=True)
            print(t("Both interfaces opened.", "双语界面测试完成。"))
            return 0
        if args.action != "doctor" and runtime.running(settings.BASE):
            if args.action == "desktop" and sys.platform == "win32":
                import desktop as panel
                raw = settings.read().get("GUILD_ID")
                if raw and raw.isdecimal() and len(raw) <= 20:
                    marker = panel.LaunchSignal(f"DiscordAIBuddies-{raw}")
                    try:
                        if marker.existing:
                            marker.request(True)
                            return 0
                    finally:
                        marker.close()
            print(t("Another instance is running. Use --stop before changing settings or mode.",
                    "已有实例运行。请先用 --stop 停止，再修改配置或切换模式。"))
            result = status(t)
            return result if args.action == "start" else 1
        if args.action == "configure":
            if not setup(t, args):
                return 2
            print(t("Configuration saved locally.", "配置已保存到本机。"))
            return 0
        data = configured(t, args)
        if data is None:
            return 2
        if args.action == "doctor":
            print(t("Valid local configuration. No network check.", "本地配置格式正确，未联网验证。"))
            print(t("Accounts", "已配置账号") + " · " + ", ".join(cast.EN[i] for i in enabled(data)))
            return 0
        if args.action == "start":
            return start(t)
        return run_here(data, t, args.action)
    except runtime.Busy:
        print(t("Already running.", "已有实例在运行。"))
        return 1
    except (settings.ConfigError, OSError) as exc:
        print(t.error(exc))
        return 2
    except KeyboardInterrupt:
        return 130
    except ImportError:
        print(t("Check Python dependencies. Desktop mode also requires Tk.",
                "请检查 Python 依赖，桌面模式还需要 Tk。"))
        return 2
    except Exception as exc:
        # No tracebacks or response bodies in an agent transcript.
        print(t("Startup error", "启动失败") + f" ({type(exc).__name__}).")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
