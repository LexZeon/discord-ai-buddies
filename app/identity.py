"""Short questions about the sender's own Discord identity, answered locally."""
import re
import unicodedata

import discord

import nearby


_SELF = re.compile(
    r"who (?:am|im|i'm) i|whoami|who i am|who (?:do|did) (?:you|u) think i am"
    r"|(?:do |can )?(?:you|u) (?:know|remember|tell me) who i am"
    r"|(?:guess|tell me) who i am|(?:can )?(?:you|u) recognize me"
    r"|(?:(?:你还?|还)?(?:记得|知道|认识)|猜猜|猜一下|告诉我)?我是谁[吗嘛么呢呀啊不]*")
_ASK = re.compile(
    r"(?:(?:what(?:'s| is|s)|what was|say|tell me|(?:do |can |could )?(?:you|u) "
    r"(?:know|see|read|remember|say|tell me)) )?my (?:discord )?"
    r"(?P<kind>user ?name|handle|display ?name|nick ?name|name)(?: here| on discord| in (?:this|the) server)?"
    r"|(?:你(?:能|可以|还)?(?:看到|看见|读到|记得|知道|说出)|告诉我|说下)?我(?:的)?(?:discord ?|dc ?|服务器|群)?"
    r"(?P<zh>用户名|显示名|昵称|名字|网名|群名片|账号名)(?:叫|是|叫做)?(?:啥|什么|多少)?[吗嘛么呢呀啊不]*"
    r"|(?:你(?:还)?(?:记得|知道))?我叫(?:什么|啥)(?:名字|名)?[吗么呀啊呢]*")


def intent(question):
    if not isinstance(question, str) or len(question) > 100:
        return None
    text = " ".join(unicodedata.normalize("NFKC", question).casefold().split())
    text = text.replace("’", "'").strip(" !?,.。~…")
    text = re.sub(r"^(?:and |but |so |then |那|所以)", "", text)
    if _SELF.fullmatch(text):
        return "display"
    match = _ASK.fullmatch(text)
    if not match:
        return None
    kind = (match["kind"] or match["zh"] or "").replace(" ", "")
    return "handle" if kind in ("username", "handle", "用户名", "账号名") else "display"


_EN = (
    "Ehehe, you’re {name}!! 🐳",
    "You’re {name}. Of course I noticed. 🦦",
    "wu… you’re {name}, right? 🦉",
    "You’re {name} here. ☕",
    "Give it up for {name}!! 🎤🐶",
    "Hehe, nice try, {name} 🐾",
)
_ZH = (
    "欸嘿，你是 {name} 呀！🐳",
    "你是 {name} 啊。这点事我当然记得。🦦",
    "唔……你是 {name}，对吧？🦉",
    "在这里，你叫 {name}。☕",
    "掌声欢迎 {name} 出场！🎤🐶",
    "嘻嘻，想考我呀，{name}？🐾",
)


def reply(voice, author, question, kind):
    zh = bool(re.search(r"[\u3400-\u9fff]", question))
    if kind == "handle":
        handle = getattr(author, "name", None)
        if isinstance(handle, str) and re.fullmatch(r"[a-zA-Z0-9_.]{2,32}", handle):
            return (f"你的 Discord 用户名是 `@{handle}`。" if zh
                    else f"Your Discord username is `@{handle}`.")
        return "I can’t see your Discord username here."
    name = nearby.display_name(author)
    if not name:
        return "I can’t read your display name here."
    return (_ZH if zh else _EN)[voice].format(name=discord.utils.escape_markdown(name))
