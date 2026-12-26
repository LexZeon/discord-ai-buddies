"""The manuals must match the program. An agent follows them literally."""
from pathlib import Path
import re
import unittest

import cast
import cli
from language import Language
import runtime
import settings
import visibility
import welcome

ROOT = Path(__file__).resolve().parents[1]
PAGES = [*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md")]


class Manuals(unittest.TestCase):
    def pages(self):
        for page in PAGES:
            with self.subTest(page.name):
                yield page, page.read_text(encoding="utf-8")

    def test_links_between_files_work(self):
        for page, text in self.pages():
            for target in re.findall(r"\]\((?!https?:|#)([^)\s#]+)", text):
                self.assertTrue((page.parent / target).exists(), target)

    def test_commands_exist(self):
        for _, text in self.pages():
            for line in re.findall(r"deploy\.py((?:[ ]--?[a-z-]+(?:[ ](?:en|zh|install|update|status|stop|start|remove|NAME)\b)?)+)", text):
                cli.args_for(Language("en"), line.split())  # An unknown flag exits.

    def test_named_files_and_values_exist(self):
        for _, text in self.pages():
            for name in re.findall(r"`((?:app|tests|tools|docs)/[\w./-]+\.\w+)`", text):
                self.assertTrue((ROOT / name).is_file(), name)
        guide = (ROOT / "docs" / "CUSTOMIZE.md").read_text(encoding="utf-8")
        for name, rest in re.findall(r"`(app/\w+\.py)`: ((?:`\w+`[^`|]*)+)", guide):
            source = (ROOT / name).read_text(encoding="utf-8")
            for value in re.findall(r"`(\w+)`", rest):
                self.assertRegex(source, rf"\b{value} ?=", f"{name}: {value}")

    def test_settings_exist(self):
        known = {"BUDDIES_" + name for name in settings.FIELDS} | {"BUDDIES_HOME", "BUDDIES_LANG"}
        for _, text in self.pages():
            self.assertLessEqual(set(re.findall(r"\bBUDDIES_[A-Z][A-Z_]*[A-Z]\b", text)), known)

    def test_status_table_uses_the_real_wording(self):
        states = [{"state": state} for state in ("online", "limited", "starting", "retrying", "failed", "invite")]
        states += [{"state": "failed", "reason": "token"}, {"state": "online", "members": "manual", "badges": "pending"}]
        shown = [runtime.describe({}, Language("en"))]
        for model in ("ready", "failed"):
            for state in states:
                shown.append(runtime.describe({"model": model, "bots": {cast.EN[0]: state}}, Language("en")))
        for chat in runtime.REFUSED:
            shown.append(runtime.describe({"model": "ready", "chat": chat, "bots": {}}, Language("en")))
        shown = "\n".join(shown)
        guide = (ROOT / "docs" / "PLAYBOOK.md").read_text(encoding="utf-8")
        table = guide.split("| Line contains |")[1].split("\n\n")[0]
        rows = re.findall(r"^\| `([^`]+)` \|", table, re.M)
        self.assertGreaterEqual(len(rows), 9)
        for row in rows:
            self.assertIn(row, shown)

    def test_choices_match_what_members_see(self):
        text = "\n".join(text for _, text in self.pages())
        for label in (*visibility.TITLES.values(), welcome.SEEN[2:].strip("* "), welcome.UNSEEN[2:].strip("* ")):
            self.assertIn(f"**{label}**", text)
        self.assertNotIn("**Bots can", text)


if __name__ == "__main__":
    unittest.main()
