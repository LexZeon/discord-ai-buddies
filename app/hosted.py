"""The buddies on a Windows PC that keeps them online. server.py installs this as a start-up task.

It runs as LOCAL SERVICE, so nobody has to sign in. It opens no network port.

    hosted.py          go online and stay online
    hosted.py --check  try everything except going online, then exit
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys
import time
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cli
from language import Language
import runtime
import settings

HOLD = "hold"
REPORT = "hosted-check.json"
LOG = "run-log.txt"
MODEL = "model.txt"  # The DEEPSEEK_MODEL of the computer that installed this.
KEEP = 300  # Lines in the log.
WAITS = (30, 60, 120, 300, 600)  # Discord resets a token after too many logins, so never retry in a tight loop.


def held():
    """An empty file keeps the buddies off until it is removed. A time in it is a deadline.

    An update uses a deadline. If the connection to this PC drops halfway, the buddies come back by themselves.
    """
    try:
        text = (settings.BASE / HOLD).read_text("ascii").strip()
        return not text or float(text) > time.time()
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True


def log(text):
    """Times, fixed phrases and code positions. Never messages, names, keys or error text."""
    path = settings.BASE / LOG
    try:
        try:
            lines = path.read_text("utf-8").splitlines()
        except (FileNotFoundError, UnicodeDecodeError):
            lines = []
        if not lines or lines[-1][21:] != text:
            lines.append(f"{when(time.time())}  {text}")
            settings.replace(path, "\n".join(lines[-KEEP:]) + "\n")
    except OSError:
        pass  # A full disk never stops the buddies.


def when(moment):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(moment))


def failure(exc):
    frames = traceback.extract_tb(exc.__traceback__)
    return f"Error: {type(exc).__name__}" + (f" at {Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else "")


def booted():
    """When Windows started."""
    import ctypes
    ticks = ctypes.windll.kernel32.GetTickCount64
    ticks.restype = ctypes.c_uint64
    return time.time() - ticks() / 1000


def look_back():
    """Say why the last copy ended, if it could not say so itself."""
    try:
        last = json.loads((settings.BASE / "status.json").read_bytes())
        if not last["stopped"]:
            log(f"Did not stop normally. Last seen online at {when(last['updated'])}")
            if booted() > last["updated"]:
                log(f"The PC restarted at {when(booted())}")
    except (OSError, ValueError, KeyError, TypeError):
        pass


class Health(runtime.Runtime):
    def tick(self, **given):
        try:
            if super().tick(**given):
                return True
        except OSError:
            pass
        return held()


async def keep(data, health, once):
    """Each account reconnects by itself. This only starts over when all of them have given up."""
    tries = 0
    while True:
        began = time.monotonic()
        health.reset(cli.enabled(data))
        health.model = "unchecked"
        try:
            if not await once(data, health, Language("en"), foreground=False):
                return
            log("DeepSeek did not answer" if health.model == "failed" else "Every account gave up")
        except Exception as exc:
            log(failure(exc))
        if time.monotonic() - began > 600:
            tries = 0
        end = time.monotonic() + WAITS[min(tries, len(WAITS) - 1)]
        tries += 1
        while time.monotonic() < end:
            if health.tick():
                return
            await asyncio.sleep(0.2)


def use_model():
    """Before brain.py is imported."""
    try:
        os.environ["DEEPSEEK_MODEL"] = (settings.BASE / MODEL).read_text("ascii").strip()
    except (OSError, ValueError):
        pass


def main(once=cli.serve):
    """The task looks every minute. While the buddies are held, every new copy leaves at once."""
    if held():
        return 0
    try:
        with runtime.Lock(settings.BASE):
            use_model()
            data = settings.read()
            settings.validate(data)
            look_back()
            log("Started")
            health = Health(cli.enabled(data), "server")
            try:
                asyncio.run(keep(data, health, once))
            finally:
                health.tick(force=True, stopped=True)
            log("Stopped on request")
            return 0
    except runtime.Busy:
        return 0
    except Exception as exc:
        log(failure(exc))
        return 1


async def reach():
    """Whether both services answer from this account. Sends no key and connects no bot."""
    import aiohttp
    found = {}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
        for name, url in (("discord", "https://discord.com/api/v10/gateway"), ("deepseek", "https://api.deepseek.com/")):
            try:
                async with session.get(url) as answer:
                    found[name] = answer.status < 500
            except Exception as exc:
                found[name] = type(exc).__name__
    return found


def check():
    """Try everything except going online. Writes which parts work, never what is in them."""
    report = {"python": sys.version.split()[0]}
    try:
        use_model()
        data = settings.read()
        settings.configure(data)
        report["accounts"] = len(cli.enabled(data))
        import service
        service.Squad(lambda *_: None)
        report["loaded"] = True
        trial = settings.BASE / "write-test"
        settings.replace(trial, b"ok")
        trial.unlink()
        report["writes"] = True
        report["reach"] = asyncio.run(reach())
    except Exception as exc:
        report["error"] = type(exc).__name__
    report["ok"] = "error" not in report and all(value is True for value in report["reach"].values())
    settings.replace(settings.BASE / REPORT, json.dumps(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    settings.MACHINE = True
    runtime.PULSE = 5
    raise SystemExit(check() if "--check" in sys.argv[1:] else main())
