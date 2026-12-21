"""Yuki's bilingual nickname and an opt-out scoped to the speaker, not the room."""
import json
import os
import re
import tempfile
import unicodedata

import cast
import settings


INDEX = cast.EN.index("Yuki")
ZH = "杂鱼❤~"
EN = "Zako ❤~"
_LINE = re.compile(r"(?:杂鱼|雜魚|(?<![A-Za-z0-9_])zako(?![A-Za-z0-9_]))(?:[ \t]*[❤♥♡💕💗💖]\ufe0f?)?(?:[ \t]*[~～]+)?", re.I)
_REQUEST = re.compile(r"口癖|口头禅|招牌台词|叫我(?:杂鱼|zako)|catch\s?phrase|signature (?:line|tease)|call me zako", re.I)
_DIRECT_PLAY = re.compile(
    r"(?:(?:ok(?:ay)?|then|please|pls|now|can (?:you|u)|could (?:you|u))[, ]+)*"
    r"(?:tease me|roast me|poke fun at me|call me zako|make fun of me)"
    r"(?: (?:a (?:little|bit)|again|then|please|pls|now|gently))?"
    r"|(?:来|那|再|继续|请|你|来吧|可以)*(?:捉弄我|逗逗我|逗我|调侃我|叫我杂鱼)(?:一下|呀|啊|吧|嘛|吗)*",re.I)
_FUN = re.compile(r"(?:(?:please|pls|can you|can u) )?(?:be (?:funny|silly|playful|funnier)|make me laugh)"
                  r"|(?:说点|来点)(?:好笑|搞笑|有趣)的|搞笑点|幽默点",re.I)
_CHALLENGE = re.compile(
    r"(?:is )?that (?:really )?all (?:you|u)(?:['’]ve| have)? got|(?:can|could) (?:you|u) do better"
    r"|i bet (?:you|u) can['’]?t (?:make me laugh|beat me|win)|try me|bring it on|rematch"
    r"|就这(?:点本事)?|就(?:这|这么)点能耐|再来一局|谁怕谁|不服再来",re.I)
_PLAY = re.compile(
    r"打赌|赌输了|愿赌服输|敢不敢|再来一局|再来一把|又输了|你输了|交出.{0,6}糖|比你.{0,5}(?:搞笑|有趣|会整活)|"
    r"赢不了|小鬼|捉弄我|逗我|调侃我|笨蛋|不服|猜猜我|恶作剧|整蛊|接招|挑战你|"
    r"\b(?:tease me|rematch|you beat me|i lost again|i dare you|bet (?:you|u)|try me|"
    r"(?:our|your|the|that|a) (?:little )?(?:bet|wager)|you lost|you owe me (?:a |some )?candy|"
    r"(?:hand over|give me) (?:the |my |your )?(?:strawberry )?candy|"
    r"out[- ]?(?:prank|joke|tease|wit|smart)|prank[- ]?off|prank war|joke[- ]?off|"
    r"(?:funnier|wittier|cheekier|more mischievous) than (?:you|me|u)|"
    r"fight me|beat you|bring it on|you win|you won|you got me|nice try)\b|😼|😝", re.I)
_AVOID = re.compile(r"欢迎|新成员|难受|帮帮我|沮丧|压力大|别叫|别这么|不要叫|(?:别|不要|不许|停止)(?:再)?(?:逗|捉弄|调侃)|"
                    r"\b(?:welcome|greet|help me|stressed|sad|struggling|sorry|new member|"
                    r"(?:don['’]?t|do not|never|stop|no) (?:call|tease|teasing|roast|joking|be funny|nicknames?|zako))\b|"
                    r"(?:别|不要|不许)(?:再)?(?:说|用|喊)(?:这个)?(?:外号|杂鱼|zako)|"
                    r"\b(?:don['’]?t|do not|never|stop) (?:use|say|using|saying) (?:that |the )?(?:nickname|zako)\b",re.I)
_NO = re.compile(
    r"(?:(?:please )?(?:stop (?:calling me (?:that|zako|small fry)|teasing me)"
    r"|(?:don'?t|do not|never) (?:call me (?:that|zako|small fry)|tease me)"
    r"|no (?:more )?zako)(?: again| anymore)?(?: please)?"
    r"|(?:请|以后)?(?:别|不要|不许|不准)(?:再)?(?:(?:这么|那样|这样|那么)叫我|叫我(?:杂鱼|雜魚|zako)|"
    r"叫我这个|逗我|捉弄我)(?:了|啦|啊|哦|好吗|谢谢)*|我不喜欢(?:你)?(?:这么叫我|叫我杂鱼))")
_YES = re.compile(
    r"(?:you (?:can|may) (?:call me (?:that|zako|small fry)|tease me) again|"
    r"(?:please )?call me zako again|bring back zako|zako (?:is )?ok(?:ay)? again|"
    r"(?:你)?(?:现在|以后)?(?:又|还)?可以(?:再|继续)?(?:(?:这么|这样|那么)叫我|"
    r"叫我(?:杂鱼|雜魚|zako)|逗我)(?:了|啦|啊|哦)*)")


def preference(text):
    """Only a first-person, whole-message preference may change the speaker's setting."""
    if not isinstance(text, str) or len(text) > 140:
        return None
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    text = re.sub(r"[❤♥\ufe0f~\"'“”「」,.。!?…]+", "", text)
    text = " ".join(text.split())
    if _NO.fullmatch(text):
        return False
    if _YES.fullmatch(text):
        return True
    return None


def is_setting(text):
    called = cast.called(text)
    return preference(called[1] if called and called[0] == INDEX else text) is not None


def playful_request(text):
    short = " ".join(text.split()).strip(" !?.,，。！？~～…😼😭😂🤣")
    return bool(_DIRECT_PLAY.fullmatch(short) or _FUN.fullmatch(short) or _CHALLENGE.fullmatch(short))


def nickname(question, turns, allowed, *, recent=True, invitation=""):
    """Return the permitted spelling and whether this exchange calls for it."""
    if not allowed or _AVOID.search(question) or preference(question) is not None:
        return "", False
    short = " ".join(question.split()).strip(" !?.,，。！？~～…😼😭😂🤣")
    line = ZH if re.search(r"[\u3400-\u9fff]", question) else EN
    if _REQUEST.search(question) or _DIRECT_PLAY.fullmatch(short):
        return line, True
    last=next((t["content"] for t in reversed(turns) if t.get("role")=="assistant"),"")
    if recent and _LINE.search(last):
        return "", False
    # Outside explicit challenges the model may spot a joke we don't have a
    # rule for. Never discard its choice merely because a keyword was missing.
    playful = playful_request(question) or _PLAY.search(question) or _PLAY.search(invitation)
    return line, bool(playful)


def signature(question, turns, allowed):
    line, required=nickname(question,turns,allowed)
    return line if required else ""


def render(text, line, *, allowed=True, required=True):
    """Normalize the heart and tilde once. Suppress any echoed nickname in quiet mode."""
    used = False
    def replace(match):
        nonlocal used
        if used:
            return ""
        used = True
        return line
    if not allowed:
        line = ""
    result = _LINE.sub(replace, text).strip()
    if not line:
        result = re.sub(r"(?i)\bzako\b|杂鱼|雜魚", "", result)
        if result != text:
            result = result.strip(" \n,，~～！!")
    if line and required and not used:
        # Avoid stacking two character sounds before the actual punchline.
        if re.match(r"^(?:oh+h*\b|he(?:he)+\b|aha+\b|嘻嘻|嘿嘿|哦|哎呀|哼)",result,re.I):
            result = result + " " + line
        else:
            result = (line + " " + result).strip()
    return result or ("嗯，我在听。" if re.search(r"[\u3400-\u9fff]", text) else "I'm listening.")


class Preferences:
    """Only local Discord IDs for people who asked Yuki to stop. No chat log."""
    def __init__(self):
        self.path = settings.HOME / "yuki-opt-outs.json"
        self.disabled = set()
        try:
            entries = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(entries, list):
                self.disabled = {uid for uid in entries if type(uid) is int and uid > 0}
        except (OSError, ValueError):
            pass

    def allowed(self, uid):
        return uid not in self.disabled

    def set_allowed(self, uid, enabled):
        if enabled:
            self.disabled.discard(uid)
        else:
            self.disabled.add(uid)
        # Update in memory even if storage is temporarily unavailable.
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile("w", dir=self.path.parent, delete=False) as f:
                tmp = f.name
                json.dump(sorted(self.disabled), f)
            os.replace(tmp, self.path)
        except OSError:
            return False
        return True


def confirm(text, enabled, saved):
    if not saved:
        return "Got it for now. I couldn’t save that for next time."
    return "Hehe, we’re back on 😼" if enabled else "Got it. I won’t call you that anymore."
