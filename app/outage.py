"""Say so when DeepSeek refuses every request. Without this the buddies look online and stay silent.

No credit and a rejected key need the server owner, unlike a slow or busy service. The owner gets one DM. A member
who talks to a buddy gets one short line, and not again for ten minutes unless they @mention, reply or DM.
"""
import json
import re
import time

import settings

FILE = "deepseek-refusal.json"
QUIET = 600  # Seconds before the same member hears the line again in the same channel.
APART = 6*3600  # Never two notes to the owner closer than this, whatever DeepSeek answers.
CHECK = 15  # Minutes between two looks at the balance. Asking is free.
WORDS = {"": "ready", "credit": "no credit", "key": "key refused"}

OWNER = {
    "credit": ("DeepSeek is out of credit, so none of us can chat right now. Top up at platform.deepseek.com and we "
               "answer again right away. No restart needed.\n"
               "DeepSeek 余额不足，我们暂时都没法聊天。去 platform.deepseek.com 充值后马上恢复，不用重启。"),
    "key": ("DeepSeek rejected the saved API key, so none of us can chat right now. Check the key at "
            "platform.deepseek.com and save a working one in the settings.\n"
            "DeepSeek 拒绝了保存的 API 密钥，我们暂时都没法聊天。请去 platform.deepseek.com 核对，再在配置里换成能用的。"),
}


def line(text):
    if re.search(r"[\u3400-\u9fff]", text or ""):
        return "抱歉，我现在没法聊天。如果一直这样，请告诉群主。"
    return "Sorry, I can’t chat right now. If this goes on, please tell the server owner."


class Notes:
    """Who has already been told. The note to the owner survives the nightly restart."""

    def __init__(self):
        self.said = {}
        try:
            data = json.loads((settings.HOME/FILE).read_bytes())
            self.owner = {"reason": str(data["reason"]), "at": float(data["at"]), "over": data["over"] is True}
        except (OSError, ValueError, KeyError, TypeError):
            self.owner = None

    def member(self, channel, user):
        now = time.monotonic()
        self.said = {k: v for k, v in self.said.items() if now-v < QUIET}
        if (channel, user) in self.said:
            return False
        self.said[channel, user] = now
        return True

    def due(self, reason):
        if not self.owner:
            return True
        return time.time()-self.owner["at"] >= APART and (self.owner["over"] or self.owner["reason"] != reason)

    def told(self, reason):
        self._save({"reason": reason, "at": time.time(), "over": False})

    def works(self):
        if self.owner and not self.owner["over"]:
            self._save(self.owner | {"over": True})
        self.said.clear()

    def _save(self, owner):
        self.owner = owner
        try:
            settings.replace(settings.HOME/FILE, json.dumps(owner).encode())
        except OSError:
            pass  # Only costs the owner a second note after a restart.
