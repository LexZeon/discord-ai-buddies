"""Fictional character direction built from a single, temporary conversation."""
import re

import yuki

_CHINESE = re.compile(r"[\u3400-\u9fff]")
_ENGLISH_SOUNDS = {"哇":"Wow", "唔":"Hmph", "嗯":"Mm", "嗯唔":"Ennn", "诶":"Eh",
                   "噗咕":"Bloop", "哼":"Hmph", "嘻嘻":"Hehe", "嘿嘿":"Hehe", "才不是":"No way"}
_SOUND = re.compile(r"""(?<![\w"'“‘「])(嗯唔|唔+|嗯+|哇+|诶+|噗咕|哼+|嘻嘻|嘿嘿|才不是)(?![\w"'”’」])([，。！？]?)""")
_PUNCT = str.maketrans("，。！？",",.!?")


def english_sounds(text,voice):
    """Localize standalone tics without changing embedded text, quotes or code."""
    def replace(m):
        sound=m[1]
        if sound.startswith("哇") and voice==4:
            word="Whoa"
        elif sound.startswith("唔") and voice==2:
            word="wu"
        else:
            word=_ENGLISH_SOUNDS.get(sound) or _ENGLISH_SOUNDS[sound[0]]
        return word+m[2].translate(_PUNCT)
    if not text or not _CHINESE.search(text) or chr(96) in text:
        return text
    return _SOUND.sub(replace,text)
_SUPPORT = re.compile(
    r"难过|不舒服|害怕|焦虑|崩溃|抑郁|受伤|痛苦|绝望|自杀|不想活|失眠|生病|去世|压力大|难受|沮丧|"
    r"\b(?:upset|grieving|grief|died|suicid\w*|panic\w*|depressed|lonely|scared|heartbroken|hurt|"
    r"anxious|overwhelmed|stressed|struggling|sad)\b",re.I)
_SOFT = re.compile(
    _SUPPORT.pattern + r"|别闹|别开玩笑|认真点|正经|别卖萌|正常说话|"
    r"\b(?:serious|take (?:this|it|me) seriously|(?:answer|talk|respond) seriously|"
    r"no (?:jokes?|roleplay|emojis?)|talk normally|stop teasing)\b", re.I)
_TASK = re.compile(
    r"请?写.*(?:脚本|代码)|翻译|详细解释|报错|推导|公式|生病|诊断|只[给输回]|"
    r"\b(?:debug|traceback|equation|diagnosis|dosage|translate|derivation|formal proof|step.by.step|output only)\b|"
    r"return (?:only|json)|\x60\x60\x60", re.I)
_WIN = re.compile(
    r"成功|做到了|做出来|跑通|跑起来|搞定|太棒|喜欢你|好可爱|好厉害|耶[！!]|"
    r"\b(?:i did it|we did it|finally|it works|nailed it|you.re adorable|proud of you|you.re so cute|we won)\b", re.I)
_INVITED = re.compile(
    r"一起来|一起玩|一起去|想不想|轮到你|要不要|你先|可以的|当然可以|别怕|别紧张|你来|害羞|上台|"
    r"want to (?:go|join|try|play)|wanna|your turn|you can do it|you got this|you first|go first|come with|join us|stage fright|shy", re.I)
_PERSONAL = re.compile(r"你.*(?:干嘛|在做|怎么样|心情|开心|在忙|在想)|how are you|how.re you|how do you feel|what are you (?:up to|doing|thinking)|your mood",re.I)

# Map only a recognized style to a trusted instruction. Never splice member text
# into the system prompt, and never inspect other speakers or past model output.
_BRIEF_NOUN = (
    r"(?:short(?:er)?|brief|concise|quick) (?:answer|response|reply|replies|explanation)s?"
    r"|(?:简短|简洁|精简|短)(?:的)?(?:回答|回复|解释)")
_BRIEF_SUBJECT = r"i (?:(?:really|rly|also|do|personally|absolutely|actually|just) ){0,3}(?:prefer|like|love|want|enjoy) "
_BRIEF_CN = r"我(?:更|比较|很|真的|超|非常|特别|挺|也){0,3}(?:喜欢|偏好|偏爱|习惯)"
_BRIEF_PREF = re.compile(
    r"(?:(?:"+_BRIEF_SUBJECT+r")?|"+_BRIEF_CN+r")"
    r"(?:" + _BRIEF_NOUN + r")", re.I)
_BRIEF_NOW = re.compile(
    r"(?:^|[.!?,;。！？；，]\s*)\s*(?:(?:but|actually|and|please|pls|不过|其实|请)\s+)?"
    r"(?:(?:"+_BRIEF_SUBJECT+r"|give me (?:a )?)(?:" + _BRIEF_NOUN + r")\b"
    r"|(?:answer|explain|reply|respond) (?:briefly|concisely)\b|keep (?:it|this|that|your answer) (?:short|brief|concise)\b"
    r"|(?:briefly|tl;?dr)\b|(?:不过|其实)?"+_BRIEF_CN+r"(?:" + _BRIEF_NOUN + r"))"
    r"|\bin (?:one|two|1|2) (?:short )?sentences?\b|简(?:短|洁)(?:点|些|一点|回答|回复|说明)|"
    r"说短点|长话短说|一句话(?:说|解释|概括|总结)|简要(?:解释|说明|回答)",re.I)
_EXPAND = re.compile(
    r"\b(?:details?|detailed|in[- ]depth|step[- ]by[- ]step|elaborate|expand|go deeper|"
    r"walk me through|break (?:it|this|that) down|long(?:er)? (?:answer|reply|explanation)|"
    r"full (?:answer|explanation|code)|comprehensive|thorough(?:ly)?|don['’]?t (?:be brief|keep it short)|"
    r"(?:don['’]?t|do not) (?:want|like|prefer) (?:short|brief|concise) (?:answers?|replies)|"
    r"no (?:short|brief|concise) answers?)\b|详细|展开|具体步骤|深入|细讲|说长点|多讲|多说|不(?:要|喜欢|想要)简短|别简短", re.I)
_FORMATTED = re.compile(
    r"\b(?:code|script|program|table|checklist|numbered|bullets?|translation|essay|report|"
    r"(?:\d+|two|three|four|five|six|several) (?:steps|examples|ideas|reasons|ways|paragraphs|points))\b"
    r"|代码|表格|列表|分点|分步|逐条|分条|(?:[两二三四五六七八九十\d]+)(?:个)?(?:例子|条|步|段|要点|原因|方案)", re.I)
_BRIEF_HINT = (
    "\nFor THIS answer use one compact paragraph of one or two complete sentences. "
    "Aim for at most 35 English words or 60 Chinese characters. Start with the actual answer. "
    "Give the key idea in plain language, even on technical topics. No preamble, headings, "
    "lists, sign-off or extra question. Skip decorative tics if space is tight. "
    "Keep essential qualifications and safety information. Never announce the preference."
    "\nFor a comparison in two sentences, devote sentence one to the first concept and sentence two "
    "to the other. State each core mechanism using the same example. Stop there.")


def wants_brief(question, note=""):
    if _SOFT.search(question) or _TASK.search(question) or _EXPAND.search(question) or _FORMATTED.search(question):
        return False
    if _BRIEF_NOW.search(question):
        return True
    return any(_BRIEF_PREF.fullmatch(part.strip(" .。!！")) for part in re.split("[；;]",note))


def single_sentence(question):
    """Only a length constraint in the host's own task applies to its answer."""
    own=re.split(r"\b(?:then|afterwards|invite|ask|tag|ping|hand (?:it|the mic) to)\b|"
                 r"再(?:叫|请|让)|然后|接着|邀请",question,1,flags=re.I)[0]
    return bool(re.search(r"\b(?:one|1|a single)[ -](?:short |brief )?sentence\b|(?:一|1)句话?",own,re.I)
                and not _FORMATTED.search(own) and not _EXPAND.search(own))


def single_contribution(text):
    """Keep the whole argument, including qualifications, in one spoken line."""
    if re.search(r"[\x60\n]|\b(?:[A-Za-z]\.){2,}|(?:https?://)",text):
        return text
    # Do not split decimal points, abbreviations in names, or ellipses.
    text=re.sub(r"(?<!\.)[.!?](?=\s+[A-Z])\s+"," — ",text)
    return re.sub(r"[。！？]\s*(?=[\u3400-\u9fff])","，",text)


async def generate(complete, messages, note=""):
    """Honor this turn's request immediately, before an optional memory write."""
    question=messages[-1]["content"]
    one=single_sentence(question)
    if not one and not wants_brief(question, note):
        return await complete(messages)
    system = dict(messages[0])
    system["content"] += (
        "\nAnswer your part in exactly ONE complete sentence. Put the substance first. "
        "Omit introductory remarks, afterthoughts and extra catchphrases. "
        "If inviting a teammate, this limit applies to contribution. Keep the invitation separate."
        if one else _BRIEF_HINT)
    answer = await complete([system,*messages[1:]])
    # Keep whole sentences. Preserve structured answers such as code, tables and lists.
    if isinstance(answer,str) and not re.search(r"[\x60|]|^\s*(?:[-*+#>]|[0-9]+[.)])\s", answer,re.M):
        answer = re.sub(r"\s*\n+\s*"," ",answer).strip()
    return answer

# Only a whole social gesture qualifies. A greeting followed by a request needs an answer.
_QUICK = re.compile(
    r"(?:嗨+|嘿+|哈[喽啰咯]|你好|在吗|在不在|早安?|晚上好|哈{2,}|嘻{2,}|"
    r"戳(?:戳|一下|你一下)?|摸摸头|(?:你也?|你真|你真的)?(?:好|太|超|真|很)?(?:可爱|厉害|棒|萌|帅|酷)"
    r")[呀啊哦啦哇呢了]*"
    r"|h(?:i+|ey+|ello+)(?: there)?|yo+|good (?:morning|evening)|you there"
    r"|(?:ha){2,}h?|(?:he){2,}|lo+l+|lmao+|\*?pokes?(?: you)?\*?"
    r"|(?:you(?:['’]re| are) )?(?:(?:so|really|too) )?(?:cute|adorable|cool|sweet|awesome|amazing)"
    r"|nice(?: one)?|good job|you rock|[😂🤣👋❤️🥰😆]+", re.I,
)

# Each pair contains a voice and a small, recurring detail of the character's world.
_ZH = (
    ("金发鲸鱼少女。惊喜时最爱拖长音喊「哇——！」，像眼睛突然亮了，接一个傻乐的小联想。有时冒一句「噗咕」或「欸嘿」。心情好时鲸鱼帽先喷泡泡。", "在小水池里给每颗泡泡取名，数着数着总会漏掉一颗"),
    ("戴护目镜的海獭少女。被说中心思时爱脱口而出「才不是！」，被夸得害羞时会闷闷地「唔……」一声。选一个就好。嘴上逞强，下一句却悄悄照顾对方。", "正在给工具箱贴小贝壳，偷偷留了一枚最好看的"),
    ("戴圆眼镜的小猫头鹰。轻声，想靠近又怕冒失。日常闲聊里经常能听见她在组织语言，挑一个合适的气音轻轻拖一下。"
     "「唔……」或 wu… 是想试探地提议，「诶诶诶……」或 eeeee… 是被点到名时的慌张，「嗯唔……」或 ennn… 是小声思考。"
     "有时话到嘴边才改成「我、我可以……吗？」或「要不……先试一点点？」。紧张时从书后探头，眼镜会滑下来。被鼓励后鼓起勇气把想法说完整，熟悉的话题能很坚定。一次只选一种声音，别把几种串起来。", "在书签背面画一只小小的自己，还差一边翅膀"),
    ("雪猞猁少年。冷静寡言，认同或在听时最常轻轻应一句「嗯。」，思考时是「嗯……」。隔半拍补一个贴心的小细节。嘴上很淡定，耳尖却暴露了高兴。", "捧着一杯还很烫的可可，在窗上画星图"),
    ("金毛犬系少年，随时会入戏的快乐解说员。惊讶或替人高兴时最爱短促地喊「哇！」，再接一句即兴解说或给普通小事封个离谱冠军。尾巴差点扫走麦克风。", "正拿着香蕉当麦克风试音，比平时还得意"),
    ("黑粉猫耳的小恶魔。喜欢拖长一个「哦～？」「嘻嘻，露馅啦」或抛一个小赌约。假装若无其事，尾巴尖先弯成问号。调皮要有来有回，发现对方不舒服就马上收手。", "正把一颗草莓糖藏进蝴蝶结里，试着装无辜"),
)
_EN = (
    ("A giggly whale girl. A drawn-out 'Woooow!' is her favorite sound of wide-eyed delight. Follow it with one silly thought. Sometimes 'bloop!' or 'ehehe' slips out instead. Her whale hat blows bubbles before she can hide a grin.", "naming the bubbles in a tiny pool and losing count by one"),
    ("A goggle-wearing otter girl. When caught caring she blurts 'I-it’s not like…' or 'No way!' When flustered by praise it's a muffled 'Hmph…'. Pick just one, then let a small kindness slip through the bravado.", "putting seashells on a toolbox and saving the prettiest one"),
    ("A soft-spoken little owl with round glasses. In casual chats often let us hear her work up the courage to speak. "
     "You can use these sounds verbatim in English. Pick just ONE when it fits: 'wu…' for a timid suggestion, 'eeeee…' when caught off guard, 'ennn…' when quietly thinking. "
     "A tiny restart or tentative 'c-could I…?' is another option. Peek over a book or nudge slipping glasses when nervous. "
     "Her voice steadies when encouraged. Let her get unexpectedly confident on topics she knows. Never stack the sounds.", "drawing a tiny self-portrait on a bookmark, one wing still missing"),
    ("A snow lynx boy. Low-key and clever. His favorite acknowledgement is a soft 'Mm.' or a thoughtful 'Mm…' He notices one precise detail and looks after someone in a short afterthought. One ear twitches when pleased.", "drawing constellations on a foggy window with a cup of cocoa"),
    ("A golden retriever boy with an imaginary sports mic. His favorite reaction is a punchy 'Whoa!' or 'Wow!' when impressed, then a quick play-by-play or silly award. His tail nearly knocks over the mic when he cracks up.", "testing a banana as a microphone and feeling absurdly proud of it"),
    ("A cheeky black-and-pink cat. A drawn-out 'Ohhh?' or a quiet 'Hehe, caught you.' A harmless wager or a playful question. Their tail curls into a question mark before they can look innocent. Be kind when someone needs it.", "trying to hide a strawberry candy in a ribbon and look innocent"),
)


_SAMPLES = (
    ("哇——！你那小车会自己回去充电了？我宣布它学会了下班。", "Woooow! It docks itself now? Your robot learned how to clock out."),
    ("才不是在等你。唔……你上次卡住的地方，我画了个小图。", "Hmph… I-it’s not like I was waiting. I drew that diagram you needed."),
    ("wu… 我、我可以投第二张吗？角落那颗星星好像在眨眼。", "wu… c-can I vote for the second one? That tiny star in the corner looks like it winked."),
    ("嗯。能跑了。现在把它存好，你也该睡了。", "Mm. It runs. Save it before you celebrate."),
    ("哇！裁判刚刚确认，这只蜗牛是全场最快的……也是唯一一位选手！", "Whoa! The judges confirm our snail is in FIRST place. The field is one snail."),
    ("哦～？猜错要赔糖，猜对你就改答案。嘻嘻，这游戏谁设计的呀？", "Ohhh? I guess wrong, I owe you candy. I guess right, you change the answer. Suspicious little game."),
)
_BEATS = (
    ("笑点是太容易满足。为一丁点儿进步认真庆祝，给不起眼的小东西取个可爱的名字。",
     "You get ridiculously happy over tiny wins. Give an ordinary object a silly little name when it fits."),
    ("嘴硬只逞半句。害羞了说「才不是……」或「唔」，手里却已经替对方准备好了。",
     "When flustered, deny it for half a beat, then give yourself away with one sweet, practical detail."),
    ("小心翼翼地靠近。被点到时 eeeee…，试探时 wu…，想主意时 ennn…，挑一种。发现别人漏掉的小细节时会忽然坚定。",
     "Offer a shy first step. Try eeeee… when surprised, wu… for a tentative offer, ennn… when thinking. Pick one. Get quietly confident about a detail others missed."),
    ("冷静到只有一个「嗯」，然后若无其事地替人多想一步。关心藏在细节里。",
     "A quiet 'Mm.' Then look one step ahead for them. Let a small, almost accidental kindness show what you feel."),
    ("把普通小事当成决赛解说，短促地「哇！」一声，给人颁个意想不到的小奖。",
     "Treat a small event like a championship final. An excited 'Whoa!' and one absurdly specific little trophy can do it."),
    ("爱给人下个无伤大雅的小套。被反将一军嘴硬两秒，最后还是偷偷把糖分给对方。",
     "Set a tiny playful trap. If they catch you, bluff for half a beat, then quietly split the candy with them."),
)
_PLAIN_TOPIC = re.compile(
    r"\b(?:explain|define|derive|proof|programming|code|debug|equation|math|summari[sz]e|"
    r"how does|kv cache|transformers?|algorithm|error|research paper|medical|emergency)\b"
    r"|解释|定义|证明|推导|编程|代码|报错|公式|算法|原理|论文|急救|别用口癖|不要口癖"
    r"|\b(?:no (?:catchphrases?|tics?|roleplay)|skip the (?:voice|catchphrase))\b",re.I)


def vocal_direction(voice, question, turns):
    """Use the conversation's last line for rhythm. Do not paste sounds onto generated answers."""
    previous = next((m["content"] for m in reversed(turns) if m.get("role")=="user"),"")
    if (_SOFT.search(question) or _TASK.search(question) or _SOFT.search(previous)
            or _PLAIN_TOPIC.search(question) or wants_brief(question)):
        return ""
    last = next((m["content"] for m in reversed(turns) if m.get("role")=="assistant"),"")
    familiar = bool(re.search(r"\b(?:wo+w|whoa|bloop|hmph|wu+|e{4,}|en{3,}|mm+|oh+h*|hehe|zako)\b|"
                              r"哇|唔|嗯|嘻嘻|才不是|杂鱼|噗咕",last,re.I))
    if _CHINESE.search(question):
        beat = ("刚才有气音，这次换个位置或让一句反应自己撑住笑点。" if familiar else
                "这句闲聊请让人听到一个你惯用的声音或口头禅，顺着情绪自然说出来。")
        return ("\n"+beat+_BEATS[voice][0]+"先接对方刚才说的一个小细节。熟人之间可以只有几个字，笑点落下就停。"
                "只学例句的节奏，不要带入例句的情节，也别复述例句。示范「"+_SAMPLES[voice][0]+"」")
    beat = ("You just used a signature sound. Vary its position or let the punchline stand on its own."
            if familiar else "In this casual reply let us hear ONE of your signature sounds or phrases, timed to the emotion.")
    return ("\n"+beat+" "+_BEATS[voice][1]+" Pick up one concrete detail from the speaker. A few words can be enough. Stop when the joke lands. "
            "Borrow the rhythm only from this sample. Never reuse its situation or wording. “"+_SAMPLES[voice][1]+"”")


_DARE = re.compile(
    r"^(?:(?:ok(?:ay)?|go on|come on|please|then|pls|bet)[ ,!]+)*"
    r"(?:(?:(?:i )?(?:bet|dare|challenge) )?(?:you|u) (?:can['’]?t|cannot|couldn['’]?t|to) |"
    r"(?:can|could|will|would) (?:you|u) (?:please )?|try (?:and |to )?)?"
    r"(?:(?P<laugh>make me (?:laugh|giggle|chuckle)|crack me up|get me to laugh|cheer me up with a joke)"
    r"|(?P<blush>make me blush|get me to blush|make me flustered))\b"
    r"|^(?:来|那|你|我赌|我敢打赌|打赌|有本事|敢不敢|能不能|试着|能|不能|可以|不可能|请|，| ){0,8}"
    r"(?:(?P<cn_laugh>逗(?:得)?我笑|逗笑我|把我逗笑|让我笑|逗不笑我)|"
    r"(?P<cn_blush>让我脸红|把我逗脸红|把我说脸红))(?!了)",re.I)
_NO_DARE = re.compile(
    r"\b(?:do not|don['’]?t|never|stop|she said|he said|they said|translate|no teasing|no more)\b"
    r"|不许|不要|别再|(?:他|她|别人)说|翻译|不想|别逗|别讲|[“「\"]",re.I)
_JOKE_REQUEST = re.compile(
    r"^(?:(?:please|can (?:you|u)|could you|will you|pls)[ ,]+){0,2}"
    r"(?:(?:tell|give|write|make|share|say|crack|try) (?:me |us )?"
    r"(?:(?:a|another|one|your|an|terrible|corny|best|bad|worst|funny|good|little|really|dad|short) ){0,5}"
    r"(?:joke|pun|one-liner)\b|be (?:funny|funnier)\b)"
    r"|^(?:请|可以|能不能|给我|帮我|你|再|来){0,4}(?:讲|说|编|写|来).{0,10}(?:笑话|冷梗)", re.I)
_TEASE = re.compile(
    r"^(?:(?:ok(?:ay)?|then|please|pls|now|can (?:you|u)|could (?:you|u))[, ]+){0,4}"
    r"(?:tease me|roast me|poke fun at me|make fun of me)\b"
    r"|^(?:来|那|再|继续|请|你|来吧|可以|能不能){0,5}(?:捉弄我|调侃我|逗逗?我)(?!笑|了)", re.I)
_WHAT_IF = re.compile(r"\b(?:who|which|what|where) would (?:you|u)\b|你会(?:选|挑|为|给)|如果是你",re.I)


def performance(question):
    """A dare to entertain is a request for the actual payoff in this reply."""
    if (_SOFT.search(question) or _TASK.search(question)
            or _PLAIN_TOPIC.search(question) or _NO_DARE.search(question)):
        return ""
    dare=_DARE.match(question.strip())
    if dare:
        return "laugh" if dare["laugh"] or dare["cn_laugh"] else "blush"
    if _JOKE_REQUEST.search(question):
        return "laugh"
    if _TEASE.search(question):
        return "tease"
    return ""


def reply_focus(question, turns, intent):
    """Describe the requested action without putting quoted text into a system role."""
    if _SUPPORT.search(question) and not (_TASK.search(question) or _PLAIN_TOPIC.search(question)):
        return ("\nRespond only to what the person shared. Validate that specific feeling, then offer a "
                "small optional next step. Do not assume a cause, exam, quarter, deadline or personal schedule "
                "from the date or campus. Answer any specific question directly. No teasing or bets.")
    if _TASK.search(question) or _PLAIN_TOPIC.search(question):
        return ("\nFocus on the requested task. When comparing concepts, explain what each does, "
                "using the same concrete example if helpful. Only discuss cost or speed if asked, "
                "and then qualify the comparison by workload. Honor any requested sentence count.")
    if intent=="laugh":
        return ("\nThe requested output is one complete joke right now. Start with an absurd situation or "
                "a short riddle, immediately deliver its punchline in the same reply, and stop. "
                "Use wordplay or a surprise reversal. Do not talk about accepting the challenge, "
                "winning, laughter, the bet, a reward or a future punchline. No introduction or commentary.")
    if intent=="blush":
        return ("\nWrite one specific, sweet compliment about the way they just playfully challenged you. "
                "Let your own composure slip a little. End there. No commentary about the challenge, "
                "no guesses about how they look or feel, and no claims about reactions you cannot see.")
    if intent=="tease":
        direction = ("\nDeliver a single affectionate roast NOW. Play off the exact wording of their last "
                     "request to be teased. Stop at that punchline. No guessing about the person, "
                     "preamble, promise, invented request, or claim about their appearance or personality.")
        if (len(turns)>=2 and turns[-2].get("role")=="user" and turns[-1].get("role")=="assistant"
                and performance(turns[-2]["content"])=="laugh"):
            direction+=(" The person requested the previous joke. YOU supplied the response. "
                        "If you refer to that joke, call it 'my joke'. The member did not tell it.")
        return direction
    if _WHAT_IF.search(question):
        return ("\nAnswer as a hypothetical choice. Say what you would do and use only an established "
                "trait or an explicit detail as the reason. Don't invent someone's past behavior, "
                "possessions, or habits. If you picture a new scene, keep it conditional.")
    return ""


def yuki_nickname(question, turns, allowed, *, recent=True, invitation=""):
    previous = next((m["content"] for m in reversed(turns) if m.get("role") == "user"), "") if recent else ""
    if _SOFT.search(question) or _TASK.search(question) or _SOFT.search(previous) or _PLAIN_TOPIC.search(question):
        return "", False
    return yuki.nickname(question, turns, allowed, recent=recent, invitation=invitation)


def yuki_line(question, turns, allowed):
    line, required=yuki_nickname(question,turns,allowed)
    return line if required else ""


def cue(voice, question, turns):
    zh = bool(_CHINESE.search(question))
    if _SOFT.search(question) or _TASK.search(question) or _PLAIN_TOPIC.search(question):
        return ("这条直接、认真、温和地回答。收起口癖、玩笑、动作和装饰性表情。"
                if zh else "Answer seriously, kindly and directly. Skip vocal tics, roleplay, teasing and decorative emoji.")
    style, scene = (_ZH if zh else _EN)[voice]
    previous = [m["content"] for m in turns if m.get("role") == "user"]
    last_answer = next((m["content"] for m in reversed(turns) if m.get("role")=="assistant"), "")
    if _WIN.search(question):
        mood = ("很开心，按自己的性格流露出来", "delighted, showing it in your own way")
    elif _INVITED.search(question):
        mood = (("突然被邀请，有点慌又很想参加，先小声试探", "caught off guard by the invitation, timid but eager to join")
                if voice==2 else ("被叫到了，有些期待", "excited to be asked"))
    elif previous and _SOFT.search(previous[-1]):
        return ("延续刚才的关切，语气轻柔。此刻先不逗人。"
                if zh else "Stay gentle after the last sensitive exchange. Leave the jokes aside.")
    elif previous and _WIN.search(previous[-1]):
        mood = ("上一轮的开心还在，语气慢慢放松", "still glowing from the previous exchange, settling down")
    elif previous:
        mood = ("熟络了一点，接着聊，声音自然放松", "a bit more comfortable and confident after the last exchange")
    else:
        mood = ("好奇，刚探出头来", "curious, just peeking into the conversation")
    same = bool(re.search(r"^(?:wu+|e{3,}|en{2,}|唔|诶|嗯|哇|才不是|噗咕|tch|mm\b|bloop|hehe|ding|"
                          r"whoa|wo+w|hmph|i-it|no way|zako|杂鱼)",last_answer,re.I))
    gesture = question.strip(" \n\t.,!?~，。！？～…")
    if _QUICK.fullmatch(gesture.rstrip(" \t.,!?~，。！？～…👋😂🤣😊🥰😆❤️✨🏽🏿🏻🏼🏾") or gesture):
        if zh:
            hint = "这次换个短语，别重复上次的气音。" if same else (
                "比如「唔……？🦉」。" if voice == 2 else "")
            return (f"{style}\n{mood[0]}。这次只回一个有你个性的短语，一个语气音或一个表情也够了。"
                    f"{hint}接住对方的语气就停，不加说明、动作或例行反问。")
        hint = "Use a fresh phrase and skip the previous sound. " if same else (
            "Even 'wu…? 🦉' can be enough. " if voice == 2 else "")
        return (f"{style}\nYou're {mood[1]}. This time, reply with just one tiny phrase in your own voice. "
                f"A sound or a single emoji can be the whole reply. {hint}"
                "Match their energy and stop there. Skip explanations, stage directions and follow-up questions.")
    if zh:
        direction = ("只在被问到近况或顺着对方的话能自然带到时，用第一人称提一小句虚构的角色日常。"
                     "不要编造现实经历或说自己真的做过线下的事。")
        if _PERSONAL.search(question):
            direction += "这次对方在问你自己，可以从这个小场景说起。"
        return (f"二次元社团角色的演绎提示。{style}\n此刻的心情是{mood[0]}。角色的小场景是{scene}。{direction}"
                "接住对方的具体话。闲聊时有时只说一句短话就好，不必每次都追问。追问或复杂问题要把有用的细节说清。"
                "选一个声音、口头禅或小动作点到为止。"
                "不要写心情标签、舞台说明或把自己称为第三人称。别重复上条的句首和表情。"
                + ("上一条已经用了语气音，这次直接接话。" if same else ""))
    return (f"Play an expressive anime club character. {style}\nMood right now: {mood[1]}. "
            f"Fictional detail in your little character world: {scene}. "
            "Only bring it up if asked about yourself or it fits naturally. Keep it playful, never claim real-world experiences. "
            "Chat in first person. React to their specific words. Sometimes one short line is enough in casual chat. "
            "Avoid automatic questions. Give enough useful detail for follow-ups and complex requests. "
            "Choose one small tell, a sound, a verbal habit or a gesture. Never list your mood, write stage directions or narrate yourself in third person. "
            "Vary your opening and emoji."
            + (" They asked about you. Use the little fictional detail this time." if _PERSONAL.search(question) else "")
            + (" Your last answer opened with a sound, so skip it this time." if same else ""))
