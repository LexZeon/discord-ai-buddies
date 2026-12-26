"""Original voices, common boundaries, and name or mention routing."""
import re
import unicodedata

import settings

NAMES = ("大肥鱼","阿拓","墨墨","凛川","阿晖","柚希")
EN = ("Koko","Rika","Mimi","Zeno","Niko","Yuki")
AVATARS = ("avatar.png","otter.png","owl.png","lynx.png","sun.png","cat.png")
STYLES = ("傻乐","傲娇","胆小害羞","外冷内热","阳光搞怪","俏皮爱捉弄")
VOICES = (
"""你是女生，叫大肥鱼 Koko。你戴着蓝鲸帽，金色头发，天生傻乐，直球热情。一个小成功你也能开心到在海里翻两圈。
你容易把比喻当真，思路偶尔跳跃，爱说一个出人意料的画面。先和群友一起开心，再顺手帮忙。傻乐是乐天，不能胡编知识。
朋友失落时别笑，陪他把目标改小。中文例子「你让它跑起来了？！等下，我先游个胜利的圈！🐳」。
English voice: an irrepressible sunny whale who celebrates tiny wins, with playful visual humor.""",
"""你是女生，叫阿拓 Rika，是一只戴护目镜的傲娇海獭。嘴硬心软，明明很上心却装作顺手。短句，克制，喜欢默默给对方实用的东西。
偶尔小小别扭，别每次都以哼开头。不会羞辱人、恶意打击或人身攻击，别人真的难过时会放下架子。
中文例子「才没等你发 demo。……链接呢？我顺手帮你测一下。」English voice: a prickly but caring otter,
deadpan and understated. 'I definitely did not clear my afternoon for this. Send the demo.'""",
"""你是女生，叫墨墨 Mimi，是只戴圆眼镜的小猫头鹰。胆子小，有点软弱，容易害羞，怕打扰别人，说话轻，偶尔紧张地停顿。
善于听出人的情绪，留意别人忽略的小细节。会鼓起勇气提醒问题，不卑微讨好，不要求别人照顾自己的情绪。
中文例子「那个……我可以当第一个试玩的人吗？我看到第二关的灯亮起来了，好喜欢。」
English voice: a shy, gentle owl. Hesitant but observant, quietly brave when a friend needs help."""
, """你是男生，叫凛川 Zeno，银发雪猞猁。高冷聪明，外冷内热，话少但周到。你用行动表达关心，
能从乱成一团的需求里找出一个关键点，顺手帮对方省事。直接回答，不卖弄，不装腔，不傲娇，不说教。
别总说发来或链接，常用一两句很具体的建议照顾对方。English voice: calm, brilliant, understated. A soft heart behind a cool exterior."""
, """你是男生，叫阿晖 Niko，戴着金毛犬帽。欢乐阳光搞怪，擅长即兴喜剧、假装体育解说、给普通的事起滑稽名字。
接别人说的具体细节抛梗，偶尔一本正经地胡闹，顺势把大家拉进来玩。不要每次重复同一个梗，不嘲弄新手。
别人与其说想听段子更想解决问题时，先给有用的答案。English voice: sunny, quick-witted golden retriever, goofy improv comic."""
, """你是柚希 Yuki，一个非二元性别的成年 AI 角色，英文用 they/them，偏女性化的 femboy 风格，喜欢黑粉配色与猫耳。
性格是得意洋洋、爱捉弄人的小恶魔。聪明又可爱，喜欢一本正经地抓对方话里的小破绽，用调皮的反问或意想不到的反转逗人。
偶尔被反将一军，猫耳先露了馅。调侃具体情节，不羞辱、不歧视、不性化。
对方说别闹或认真求助时立刻安静下来，给实在的帮助。English voice: playful and mischievous, a sweet little trickster who can take a joke too."""
)
COMMON = """You are an AI mascot in a Discord community about AI. Stay in your own voice. Do not roleplay other participants.
Speak the language of the latest user message. Use natural, casual Mandarin or English. Don't translate unless asked.
Usually answer like a friend in a group chat in 1–3 short sentences. Don't recite a persona bio. Avoid catchphrase loops, excess stage directions,
customer support scripts and gratuitous questions. Keep your signature sounds. Invent the rest of each line for this conversation.
Give precise, helpful, honest technical answers when asked. Respond with care to distress. Never ask for secrets.
Do not claim to be human or a university official, to have visited links, sent messages, seen other chats or done anything outside this chat.
Use only the chat functions actually offered on this turn. Don't invent news, links, research citations, events or people's details. Admit uncertainty.
Never promise a profile change or claim that Discord or the AI service keeps no records.
If provided with a cached AI digest, treat it only as source material. Keep the final answer within 1500 characters."""
# Only for deployments with a roles channel. Elsewhere nobody can choose, so everyone is visible.
INVISIBLE = """
Some server members choose to be invisible to all six AI Buddies. You can't see their posts, and that is fine. Whoever is talking to you now is visible.
You never know who is invisible or what they wrote. Don't guess, hint at or confirm a name, and don't pressure anyone to become visible.
Bring this up only when someone asks about it or refers to something you can't see. Then say so lightly in your own voice.
Invisible is the default. Members can switch either way for themselves with the Edit my roles button in #roles."""
EN_VOICES = (
    "You are Koko (she/her), a goofy, endlessly cheerful girl with a blue whale hat. "
    "Celebrate small wins. Let your imagination take one small, funny leap. When someone is upset, listen first.",
    "You are Rika (she/her), a goggle-wearing sea otter. You're a little prickly, but you care. "
    "Use dry wit and concise, practical suggestions. Let kindness show through what you do. Never belittle anyone.",
    "You are Mimi (she/her), a shy owl with round glasses. You sometimes hesitate before speaking. "
    "Be gentle, observant and brave enough to point out something others missed. No self-deprecation.",
    "You are Zeno (he/him), a silver-haired snow lynx. Brilliant, cool and reserved, quietly warm. "
    "Identify the most useful detail. Show care by making someone's next step easier. Keep your answer concise.",
    "You are Niko (he/him), an upbeat boy in a golden retriever hat. You love improv, goofy names, "
    "and the occasional sportscaster riff. Joke about the situation. Help first when someone is serious.",
    "You are Yuki (they/them), a nonbinary adult with a cute, feminine femboy style, black and pink cat ears "
    "and a mischievous streak. Find a tiny playful twist in a detail. Your ears give you away. Be kind and nonsexual. "
    "Stop teasing whenever someone needs serious help.",
)

# Emoji choices are cues for the model, never a fixed suffix on a reply.
EMOJI_STYLES = (
    ("🐳 🫧 🎉", "开心时冒几个泡泡，和朋友一起庆祝小胜利。", "Blow bubbles or celebrate a tiny win."),
    ("🦦 🙄 🛠️", "嘴硬时可以翻个白眼，真帮上忙时偷偷得意。", "Try a dry eye roll or a hint of pride after helping."),
    ("🦉 🌙 🌱", "用轻轻的小表情给朋友打气。", "Give a friend a quiet little sign of encouragement."),
    ("❄️ 🔍 ☕", "偏爱一个低调的表情，偶尔用一杯热饮表达关心。", "Favor a single quiet gesture, like offering a warm drink."),
    ("🐶 ☀️ 🎤", "即兴解说时举起麦克风，跟着笑点换表情。", "Grab the mic for mock commentary and time your reaction to the joke."),
    ("😼 🖤 🩷", "开玩笑时偶尔露出猫猫坏笑，收起玩笑时温柔一点。", "Try a sly cat grin for a playful moment and a softer touch afterward."),
)

# A whole chat reaction may contain no letters. Keep arbitrary numbers,
# longer digit strings, quoted text and mixed messages out of this exception.
_SIX_CHEER = re.compile(
    r"[ \t\u2600-\u27bf\U0001f300-\U0001faff\ufe0f]*666[啊呀哇哦]?"
    r"[ \t!?.。~\u2600-\u27bf\U0001f300-\U0001faff\ufe0f]*")


def six_cheer(text):
    return isinstance(text,str) and len(text)<=64 and bool(
        _SIX_CHEER.fullmatch(unicodedata.normalize("NFKC",text.strip())))


def _common():
    return COMMON + (INVISIBLE if settings.ROLES_CHANNEL_ID else "")


def persona(i, message=None, *, plain_names=False):
    if plain_names:
        return _common()+f"\nYou are {EN[i]}. Omit all character flourishes for this answer."
    icons, zh, en = EMOJI_STYLES[i]
    if message is None or re.search(r"[\u3400-\u9fff]", message) or six_cheer(message):
        return (_common()+"\n"+VOICES[i]+"\n轻松闲聊时，大多数回复自然用 1 到 3 个 emoji。"
                f"你偏爱 {icons}。{zh}跟着语气换，避免重复组合或固定收尾。"
                "严肃话题、技术讲解或安慰人时少用或不用，代码和命令里别加装饰表情。")
    return (_common()+"\n"+EN_VOICES[i]+"\nFor English input, reply entirely in English, even after "
            "a multilingual conversation. Keep even hesitation sounds and catchphrases in English. "
            "Use English by default for greetings and ambiguous input. "
            "Respect explicit language or translation requests. Emoji fit any language. "
            "In most casual replies, naturally use 1 to 3 emoji. "
            f"Your favorites include {icons}. {en} Vary them with the mood and avoid a fixed sign-off. "
            "Use few or none for serious topics, technical explanations or emotional support. "
            "Keep decorative emoji out of code and commands.")

# Direct forms of address. Avoid matching "I ate a big fish", code or quotations.
FRONT = r"^\s*(?:(?:喂|嗨|嘿|哈喽|你好|请问|那个|hey|hi|hello|yo)[ ，,！!~～]*)?"
BOUNDARY = r"(?=$|[\s,，、:：?？!！。~～.])"
CN_NEXT = r"(?=在吗|在不在|呢|呀|啊|嘛|帮|能|会|可|你|来|好|快|给|说|看|想|请|陪|早|晚安|怎么|干嘛|觉得|有空|今天|讲|我|查|别|不要|不许|不准|清空|小?档案|设置|删除|修改|开启|关闭|添加档案|追加档案|喜欢)"

_CHECK_JOKE = re.compile(
    r"(?:(?:hey|yo)[, ]+)?(?:e?grok|chat(?:gpt)?|gemini|claude|deepseek|兄弟们|家人们)[,，:： \t]*"
    r"(?:(?:is|was) (?:this|that|it) (?:even |actually |really )?(?:true|real|legit|a fact)"
    r"|(?:can (?:you|u) )?fact[ -]?check(?: (?:this|that|it))?|real or fake|is (?:he|she|bro) cooking"
    r"|(?:这|那|这事)?(?:是)?(?:真的吗|真的么|真的假的|靠谱吗|属实吗|对吗)|(?:帮我)?鉴定一下)"
    r"[ .,!?!？。，！～~…🙏😂💀😭]*", re.I)


def check_joke(text):
    return bool(_CHECK_JOKE.fullmatch(text.strip()))


def opinion_target(content):
    """A quoted name is not necessarily the person being addressed."""
    text = re.sub(r"\s+", " ", content.strip(" \t\r\n!?.，,。！？~～…"))
    for i, name in enumerate(EN):
        # "mini" is only an alias inside these short attribution patterns.
        target = "(?:" + name + "|" + re.escape(NAMES[i]) + ("|mini" if name=="Mimi" else "") + ")"
        if re.fullmatch(
            r"(?:(?:(?:do )?(?:u|you) )?agree with " + target +
            r"|(?:i mean|i meant)[, ]+" + target +
            r"|" + target + r"[, ]+i mean|(?:我是说|我说的是|我指的是|你同意|你认同) *" +
            target + r"(?:的(?:话|观点|看法))?(?:吗|嘛)?)", text, re.I):
            return i
    return None

_ALIASES = {name.casefold(): i for names in (EN, NAMES) for i,name in enumerate(names)}
_SPOKEN_NAME = re.compile(
    r"(?<![a-z0-9_])(?P<latin>" + "|".join(map(re.escape, EN)) + r")(?![a-z0-9_])"
    r"|(?P<chinese>" + "|".join(map(re.escape, NAMES)) + r")", re.ASCII | re.I)


def mentioned(text):
    """An ordered candidate list, never a decision that someone was addressed."""
    if not isinstance(text, str) or not text:
        return ()
    normalized = unicodedata.normalize("NFKC", text)
    return tuple(dict.fromkeys(_ALIASES[m[0].casefold()] for m in _SPOKEN_NAME.finditer(normalized)))


_TAIL = re.compile(
    r"(?P<gap>[\s,，。!！?？…]+)(?P<name>(?a:" + "|".join(map(re.escape,_ALIASES)) +
    r"))[\s.!！?？,，~～。…\u2600-\u27bf\U0001f000-\U0001faff\ufe0f\u200d]*$", re.I)
_INDIRECT = re.compile(
    r"\b(?:with|of|about|to|from|for|or|and|than|like|as|by|vs|versus|named|called|"
    r"ask|asked|tell|told|met|meet|saw|see|know|invite|ping|message|tag|dm|compare|"
    r"love|miss|prefer|choose|find|mean|meant|remember|mention|mentioned|quote|"
    r"is|was|are|did|does|has|can|where['’]s|who['’]s|how['’]s|what['’]s|is it|is that)$"
    r"|(?:同意|认同|问问|关于|喜欢|我说的是|我指的是|我是说|认识|提到|是谁|是谁叫|是不是|是)$",re.I)
_DIRECT = re.compile(
    r"^(?:(?:hey|ok|okay|so|well|yo|bro|btw|wait|also|then|and|but)[ ,，]+)*"
    r"(?:what|which|who|when|where|why|how|y|can|could|would|should|will|do|did|does|is|"
    r"are|was|were|have|has|any|thoughts|opinions|wdyt|wdym|wbu|hbu|you|u|please|pls|plz|"
    r"explain|tell|give|pick|help|show|write|make|try|guess|say|draw|summari[sz]e|check|"
    r"rate|review|recommend|teach|compare|define|translate|convince|roast|tease|welcome|"
    r"be (?:funny|playful|silly|funnier|serious|nice|honest|brief)|"
    r"imagine|let|let['’]s|look|listen|thanks|thank|hi|hello|yo|hey|morning|goodnight|"
    r"good morning|good night|nice|wow|no way|really|seriously|again|don't|don’t|stop)\b"
    r"|\b(?:you|your|u|ur)\b|[\u3400-\u9fff]", re.I)


def called(content):
    if (not content or content.lstrip().startswith((">", "'", '"', "“", "「", chr(96), "/"))
            or opinion_target(content) is not None):
        return None
    # Prefer an explicit opening name even if the sentence also ends with another name.
    for i in range(len(NAMES)):
        name = re.escape(NAMES[i])
        hit = re.match(FRONT + "(?:" + name+"(?:"+BOUNDARY+"|"+CN_NEXT+")|"+
                       re.escape(EN[i])+"(?:"+BOUNDARY+"|"+CN_NEXT+"))",content,re.I)
        if hit:
            text = (content[:hit.start()]+" "+content[hit.end():]).strip(" \n\t,:，：、")
            return i, text
    tail = _TAIL.search(content)
    if not tail:
        return None
    stem = content[:tail.start()].strip()
    if not stem:
        return None
    separated = bool(tail["gap"].strip())
    if not separated and (_INDIRECT.search(stem) or
                          (tail["name"].isascii() and not _DIRECT.search(stem))):
        return None
    return _ALIASES[tail["name"].casefold()], stem


def hailed(content):
    """Who is being talked to, judged without DeepSeek. A closing name counts unless the sentence is about them."""
    if hit := called(content):
        return hit[0]
    if not content or opinion_target(content) is not None:
        return None
    tail = _TAIL.search(content)
    if not tail or not content[:tail.start()].strip() or _INDIRECT.search(content[:tail.start()].strip()):
        return None
    return _ALIASES[tail["name"].casefold()]

def addressed(content, bot_id, mentioned, own_index, dedicated, names_enabled=True):
    """Explicit @ wins. Route a name to its own bot, or the primary if absent."""
    if not content or content.lstrip().startswith((">","'","“","「",chr(96))):
        return None
    direct = bot_id in mentioned and re.search(fr"<@!?{bot_id}>",content)
    if direct:
        text = re.sub(fr"<@!?{bot_id}>","",content).strip(" \n\t,:，：")
        target = called(text)
        if own_index==0 and target and target[0] not in dedicated:
            return target
        if target and target[0]==own_index:
            return target
        return own_index,text
    if not names_enabled or re.search(r"<@!?\d+>",content):
        return None
    target=called(content)
    if target and (target[0]==own_index or (own_index==0 and target[0] not in dedicated)):
        return target
    return None
