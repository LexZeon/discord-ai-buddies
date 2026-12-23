"""The buddies on a server: the program there and the tool that installs it. No network, no scheduled task."""
import asyncio
import base64
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

import cli
import hosted
from language import Language
import runtime
import server
import settings
from test_deploy import PrivateSetup, sample

T = Language("en")
ONLINE = "在线 · 名字、@、私信"


class Hosted(PrivateSetup, unittest.TestCase):
    def setUp(self):
        super().setUp()
        settings.save_config(sample(0, 1))
        self.enterContext(patch.object(hosted, "booted", lambda: 0))
        self.enterContext(patch.object(hosted, "WAITS", (0.05,)))
        self.hold = settings.BASE / hosted.HOLD

    def log(self):
        return (settings.BASE / hosted.LOG).read_text("utf-8")

    async def online(self, data, health, t, *, foreground):
        """Stands in for cli.serve. Stays online until it is held."""
        health.model = "ready"
        for i in cli.enabled(data):
            health.notify(i, ONLINE)
        health.tick(force=True)
        self.seen = runtime.snapshot(settings.BASE)
        self.hold.touch()
        self.assertTrue(health.tick())
        return 0

    def test_it_goes_online_and_leaves_when_held(self):
        self.assertEqual(hosted.main(self.online), 0)
        self.assertTrue(runtime.ready(self.seen))
        self.assertEqual(list(self.seen["bots"]), ["Koko", "Rika"])
        self.assertTrue(json.loads((settings.BASE / "status.json").read_bytes())["stopped"])
        self.assertEqual([line[21:] for line in self.log().splitlines()], ["Started", "Stopped on request"])

    def test_nothing_starts_while_held(self):
        self.hold.touch()
        self.assertEqual(hosted.main(None), 0)
        self.assertFalse((settings.BASE / hosted.LOG).exists())

    def test_a_deadline_ends_by_itself(self):
        """If the connection drops during an update, the buddies come back."""
        for text, held in ((str(time.time() + 60), True), (str(time.time() - 1), False), ("", True), ("x", True)):
            self.hold.write_text(text)
            self.assertEqual(hosted.held(), held, text)

    def test_a_second_copy_leaves(self):
        with runtime.Lock(settings.BASE):
            self.assertEqual(hosted.main(None), 0)

    def test_it_tries_again_and_logs_only_the_kind_of_error(self):
        tries = []

        async def once(data, health, t, *, foreground):
            tries.append(health.model)
            if len(tries) == 1:
                raise LookupError("private text")
            if len(tries) == 2:
                health.model = "failed"
                return 1
            return await self.online(data, health, t, foreground=foreground)
        self.assertEqual(hosted.main(once), 0)
        self.assertEqual(tries, ["unchecked"] * 3)
        self.assertRegex(self.log(), r"Error: LookupError at test_server\.py:\d+")
        self.assertIn("DeepSeek did not answer", self.log())
        self.assertNotIn("private", self.log())

    def test_a_long_wait_ends_when_held(self):
        async def once(data, health, t, *, foreground):
            self.hold.touch()
            return 1
        began = time.monotonic()
        with patch.object(hosted, "WAITS", (60,)):
            self.assertEqual(hosted.main(once), 0)
        self.assertLess(time.monotonic() - began, 5)

    def test_the_log_tells_a_restart_from_a_crash(self):
        for boot, restarted in ((0, False), (time.time() + 60, True)):
            runtime.Runtime([0], "server").tick(force=True)
            with patch.object(hosted, "booted", lambda: boot):
                hosted.look_back()
            self.assertIn("Did not stop normally", self.log())
            self.assertEqual("The PC restarted" in self.log(), restarted)

    def test_a_full_disk_never_stops_the_buddies(self):
        health = hosted.Health([0], "server")
        with patch.object(settings, "atomic_write", side_effect=OSError), patch.object(settings, "replace", side_effect=OSError):
            self.assertFalse(health.tick(force=True))
            hosted.log("x")

    def test_a_broken_configuration_is_reported_once(self):
        settings.VAULT.unlink()
        self.assertEqual([hosted.main(None), hosted.main(None)], [1, 1])
        self.assertEqual(self.log().count("ConfigError"), 1)

    def test_the_trial_names_no_secret(self):
        for reach, ok in (({"discord": True, "deepseek": True}, True), ({"discord": "TimeoutError", "deepseek": True}, False)):
            async def answer():
                return reach
            with patch.object(hosted, "reach", answer):
                self.assertEqual(hosted.check(), int(not ok))
            text = (settings.BASE / hosted.REPORT).read_text()
            self.assertEqual(json.loads(text)["ok"], ok)
            for value in sample(0, 1).values():
                self.assertNotIn(value, text)

    def test_the_model_name_travels(self):
        (settings.BASE / hosted.MODEL).write_text("some-model\n")
        with patch.dict(os.environ):
            hosted.use_model()
            self.assertEqual(os.environ["DEEPSEEK_MODEL"], "some-model")


class FileTests(PrivateSetup, unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_a_file_that_is_being_read_is_replaced_a_moment_later(self):
        import threading
        path = self.base / "x"
        path.write_bytes(b"old")
        reader = open(path, "rb")
        threading.Timer(0.06, reader.close).start()
        settings.replace(path, b"new")
        self.assertEqual(path.read_bytes(), b"new")

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_data_for_the_server_can_be_opened_again(self):
        for machine in (False, True):
            with patch.object(settings, "MACHINE", machine):
                self.assertEqual(settings.protect(settings.protect(b"x"), True), b"x")


class Fake:
    """A server that answers from a table and remembers the order."""

    def __init__(self, host="", **answers):
        self.host, self.steps, self.sent = host, [], []
        self.answers = {"LOOK": {"admin": True, "machine": "ARM64", "installed": "", "sleeps": False},
                        "SWITCH": {"up": True, "gap": 9}, "HALT": {"ok": True}, "CLEAN": {"ok": True}} | answers

    def run(self, script, send=b"", timeout=0, **values):
        name = next(name for name, value in vars(server).items() if value is script)
        self.steps.append(name)
        if name == "RECEIVE":
            self.sent.append(json.loads(send))
            return {"files": len(self.sent[-1])}
        answer = self.answers[name]
        if isinstance(answer, Exception):
            raise answer
        return answer


class Moving(PrivateSetup, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.data = sample(0, 1)
        settings.save_config(self.data)
        self.home = settings.BASE / self.data["GUILD_ID"]
        settings.replace(self.home / "profiles" / "7.dat", settings.protect(b"note"))
        settings.replace(self.home / "log.json", b"{}")
        self.note = settings.BASE / server.AWAY
        self.local = []
        self.here = True
        for name, value in (("running", lambda base: self.here), ("snapshot", lambda base: {})):
            self.enterContext(patch.object(runtime, name, value))
        self.enterContext(patch.object(cli, "stop", lambda t: self.local.append(("stop", self.note.exists())) or 0))
        self.enterContext(patch.object(cli, "start", lambda t: self.local.append(("start", self.note.exists())) or 0))
        self.enterContext(patch.object(server, "deliver", lambda s, items, t: s.steps.append("deliver") or "folder"))

    def do(self, fake, action, host=None):
        text = io.StringIO()
        with patch.object(server, "Server", lambda host: setattr(fake, "host", host) or fake), patch.object(sys, "platform", "win32"), \
                redirect_stdout(text):
            code = server.main(action, host, T, self.data)
        for value in self.data.values():
            self.assertNotIn(value, text.getvalue())
        return code, text.getvalue()

    def test_install_moves_everything_and_keeps_this_computer_off(self):
        fake = Fake()
        code, _ = self.do(fake, "install", "box")
        self.assertEqual((code, fake.steps), (0, ["LOOK", "deliver", "RECEIVE", "SWITCH"]))
        self.assertEqual(self.local, [("stop", True)])  # The note is there first, so no supervisor starts a second copy.
        self.assertEqual(server.away(), "box")
        sent = {item["path"]: (item["secret"], base64.b64decode(item["data"])) for item in fake.sent[0]}
        self.assertEqual(json.loads(sent["config.secret"][1]), self.data)
        self.assertEqual(sent[f"{self.data['GUILD_ID']}/profiles/7.dat"], (True, b"note"))
        self.assertEqual(sent[f"{self.data['GUILD_ID']}/log.json"], (False, b"{}"))
        for action in ("--start", "--serve", "--desktop", "--agent"):
            with redirect_stdout(io.StringIO()) as said:
                self.assertEqual(cli.main([action, "--no-input", "--lang", "en"]), 1)
            self.assertIn("run on a server", said.getvalue())

    def test_a_failed_move_brings_them_back_and_leaves_no_secrets(self):
        fake = Fake(SWITCH={"up": False, "why": "x"})
        self.assertEqual(self.do(fake, "install", "box")[0], 1)
        self.assertEqual(fake.steps[-2:], ["HALT", "CLEAN"])
        self.assertEqual(self.local, [("stop", True), ("start", False)])
        self.assertIsNone(server.away())

    def test_two_copies_never_run_when_the_server_goes_silent(self):
        fake = Fake(SWITCH=server.Failed("cut"), HALT=server.Failed("cut"))
        self.assertEqual(self.do(fake, "install", "box")[0], 1)
        self.assertEqual(self.local, [("stop", True)])
        self.assertEqual(server.away(), "box")

    def test_a_failed_trial_changes_nothing_here(self):
        fake = Fake()
        with patch.object(server, "deliver", side_effect=server.Failed("no")):
            self.assertEqual(self.do(fake, "install", "box")[0], 1)
        self.assertEqual((fake.steps, self.local, server.away()), (["LOOK", "CLEAN"], [], None))

    def test_install_refuses_what_it_cannot_do_safely(self):
        look = Fake().answers["LOOK"]
        for change in ({"installed": "x"}, {"admin": False}):
            fake = Fake(LOOK=look | change)
            self.assertEqual(self.do(fake, "install")[0], 1)
            self.assertEqual(fake.steps, ["LOOK"])
        with patch.object(server.sysconfig, "get_platform", lambda: "win-arm64"):
            self.assertIn("x64", self.do(Fake(LOOK=look | {"machine": "AMD64"}), "install")[1])

    def test_update_sends_new_settings_only_from_the_computer_they_came_from(self):
        there = Fake().answers["LOOK"] | {"installed": "old"}
        sent = []
        with patch.object(server, "deliver", lambda s, items, t: sent.append([item["path"] for item in items]) or "new"):
            self.assertEqual(self.do(Fake(LOOK=there), "update", "box")[0], 0)
            self.note.write_text("box")
            self.assertEqual(self.do(Fake(LOOK=there), "update")[0], 0)
            code, text = self.do(Fake(LOOK=there, SWITCH={"up": False, "back": True}), "update")
        self.assertEqual(sent, [[], ["config.secret"], ["config.secret"]])
        self.assertEqual(code, 1)
        self.assertIn("previous version is back", text)

    def test_remove_brings_the_data_back_before_it_deletes_anything(self):
        guild = self.data["GUILD_ID"]
        other = settings.BASE / "81" / "profiles" / "9.dat"
        settings.replace(other, b"other server")
        self.note.write_text("box")

        def item(path, data, secret=False):
            return {"path": path, "secret": secret, "data": base64.b64encode(data).decode()}
        files = [item("config.secret", json.dumps(self.data).encode(), True), item(f"{guild}/profiles/8.dat", b"new", True),
                 item("../outside", b"x"), item("status.json", b"x")]
        self.assertEqual(self.do(Fake(LOOK=Fake().answers["LOOK"], FETCH={"files": [files[1]]}), "remove")[0], 1)
        self.assertEqual(server.away(), "box")
        fake = Fake(FETCH={"files": files})
        self.assertEqual(self.do(fake, "remove")[0], 0)
        self.assertEqual(fake.steps, ["LOOK", "HALT", "FETCH", "CLEAN"])
        self.assertEqual([file.name for file in (self.home / "profiles").iterdir()], ["8.dat"])
        self.assertEqual(settings.protect((self.home / "profiles" / "8.dat").read_bytes(), True), b"new")
        self.assertTrue(other.exists())
        self.assertFalse((settings.BASE.parent / "outside").exists())
        self.assertIsNone(server.away())

    def test_status_words(self):
        good = {"installed": True, "running": True, "held": False, "age": 2, "boot": "x", "log": ["a line"],
                "status": {"model": "ready", "stopped": False, "bots": {"Koko": {"state": "online"}}}}
        for change, code, words in (({}, 0, "Koko · online"), ({"age": 99}, 1, "No recent heartbeat"),
                                    ({"running": False, "held": True}, 3, "Stopped by the operator"),
                                    ({"installed": False}, 3, "Nothing is installed")):
            result = self.do(Fake(STATUS=good | change), "status")
            self.assertEqual(result[0], code)
            self.assertIn(words, result[1])


class Transport(unittest.TestCase):
    def test_secrets_only_travel_on_stdin(self):
        done = NS(returncode=0, stdout=b'noise\nRESULT {"ok": true}\n', stderr=b"")
        with patch.object(server.subprocess, "run", return_value=done) as run:
            self.assertEqual(server.Server("box").run("x", b"SECRET", name="it's"), {"ok": True})
        command, given = run.call_args.args[0], run.call_args.kwargs["input"]
        self.assertNotIn("SECRET", " ".join(command))
        self.assertLess(len(command[-1]), 8000)
        script, rest = given.split(b"\n", 1)
        self.assertEqual(rest, b"SECRET")
        self.assertIn(b"$name='it''s'", base64.b64decode(script))

    def test_a_host_is_never_an_option(self):
        for host in ("-oProxyCommand=x", "a b", "x;y"):
            with self.assertRaises(server.Failed):
                server.Server(host)

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_every_script_is_valid_powershell(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("BOOTSTRAP", "LOOK", "RECEIVE", "UNPACK", "SWITCH", "STATUS", "HALT", "START", "FETCH", "CLEAN"):
                Path(folder, name + ".ps1").write_text(server.HEAD + getattr(server, name), "utf-8-sig")
            code = (f"Get-ChildItem '{folder}' | ForEach-Object {{ $e=$null; [void][Management.Automation.Language.Parser]::ParseFile("
                    "$_.FullName, [ref]$null, [ref]$e); $_.Name + ' ' + @($e).Count }")
            done = subprocess.run(["powershell", "-NoProfile", "-Command", code], capture_output=True, text=True, timeout=60)
        self.assertEqual([line.split()[1] for line in done.stdout.splitlines()], ["0"] * 10, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
