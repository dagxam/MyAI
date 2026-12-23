"""Conservative language analysis and comparison of previously learned questions.

Question types and ordered subject tokens are separate: knowing what an object
is does not establish where it is, why it fails, or how much it costs.
No external language model or network is used here.
"""
import re
from dataclasses import dataclass
from reasoning import normalize, token_similarity

@dataclass(frozen=True)
class Question:
    intent: str
    subject: tuple
    negative: tuple

# Only introductory phrases that do not alter the request are removed.
INTRO=r"^(?:(?:пожалуйста|скажи(?: мне)?|подскажи(?: мне)?|объясни(?: мне)?|расскажи(?: мне)?|ответь(?: мне)?|можешь сказать|не мог бы сказать)\s+)+"
PATTERNS=(
    ("definition",r"^(?:что такое|что значит|что означает|что за слово|что за термин|что это за|что представляет собой|дай определение(?: слову)?|обозначение термина)\s+"),
    ("location",r"^(?:где находится|где расположен[аоы]?|где|в каком месте)\s+"),
    ("cause",r"^(?:почему|по какой причине|из за чего|в чем причина)\s+"),
    ("time",r"^(?:когда|в какое время|в каком году|в каком месяце)\s+"),
    ("price",r"^(?:сколько стоит|какова стоимость|какая цена|цена)\s+"),
    ("quantity",r"^(?:сколько|какое количество|в каком количестве)\s+"),
    ("purpose",r"^(?:зачем нужен|зачем нужна|зачем нужны|для чего нужен|для чего нужна|для чего нужны|для чего используется|зачем|для чего)\s+"),
    ("person",r"^(?:кто|кем является)\s+"),
    ("procedure",r"^(?:как именно|каким образом|как)\s+"),
    ("verification",r"^(?:правда ли что|верно ли что|следует ли что)\s+"),
    ("membership",r"^является ли\s+"),
    ("permission",r"^можно ли\s+"),
    ("existence",r"^есть ли\s+"),
)
# Limit synonym mapping to equivalences within procedure questions.
ACTIONS={"сделать":"создать","сделаю":"создам","создавать":"создать","установить":"установить","устанавливать":"установить","установка":"установить"}
FILLER={"пожалуйста"}
NEGATION={"не","нет","без","против","кроме"}
def analyze(text):
    key=normalize(text).strip()
    key=re.sub(INTRO,"",key).strip()
    key=re.sub(r"\s+пожалуйста$","",key)
    intent="topic"
    # Natural Russian definition questions can place the topic first:
    # "Москва это что?", "SSD — что это?". Keep the original subject.
    postfix=re.fullmatch(r"(.+?) (?:это что|что это|что такое|это что такое|что значит)",key)
    if postfix and 1<=len(postfix[1].split())<=6:
        key="что такое "+postfix[1]
    for label,pat in PATTERNS:
        m=re.match(pat,key)
        if m:
            intent=label
            # Keep qualifiers such as a year, date or price of a specific item.
            key=key[m.end():];break
    words=tuple(w for w in key.split() if w not in FILLER)
    if intent=="definition" and len(words)==2 and words[0] in {"слово","словом","термин","понятие"}:
        words=words[1:]
    if intent=="procedure":
        words=tuple(ACTIONS.get(w,w) for w in words)
    return Question(intent,words,tuple(w for w in words if w in NEGATION))

def equivalent(left,right):
    """High precision comparison; do not match reordered roles or negation.

    Bare topic headings and definitions may share an explicit saved answer.
    Other intent pairs are distinct. Short tokens, identifiers, numbers and
    sensitive operators never participate in typo matching.
    """
    if normalize(left)==normalize(right):return 2.
    a,b=analyze(left),analyze(right)
    if a.intent!=b.intent and not {a.intent,b.intent}<={"definition","topic"}:return 0.
    if not a.subject or len(a.subject)!=len(b.subject) or a.negative!=b.negative:return 0.
    score=[]
    for i,(x,y) in enumerate(zip(a.subject,b.subject)):
        if x==y:score.append(1.);continue
        # A changed operation or prefix may reverse the meaning (включить /
        # выключить, исправный / неисправный). Require an exact action, and
        # restrict fuzzy matching to the same beginning of longer content words.
        if a.intent=="procedure" and i==0:return 0.
        if x[:4]!=y[:4] or x in NEGATION or y in NEGATION or not re.fullmatch(r"[а-я]{5,}",x) or not re.fullmatch(r"[а-я]{5,}",y):return 0.
        s=token_similarity(x,y)
        if s<.84:return 0.
        score.append(s)
    if len(score)==1 and score[0]<.86:return 0.
    return .9*sum(score)/len(score) if min(score)>=.84 else 0.

def context_question(current, previous):
    """Resolve a single known topic in a direct follow-up, locally only.
    No guess when there are multiple candidate entities.
    """
    if not previous or len(current)>240:return None
    a=analyze(previous)
    if a.intent not in {"definition","location","purpose","price","topic"} or not 1<=len(a.subject)<=4:return None
    if any(w in {"и","или","не","без","между","сравни","ты","я","мой","моя","твоя","твой","он","она","это"} for w in a.subject):return None
    if a.intent=="topic" and len(a.subject)>1:return None
    q=normalize(current)
    if q.startswith("а "):q=q[2:]
    subject=" ".join(a.subject)
    # Resolve word order without pretending the subject can be declined.
    special=(
        (r"где (?:он|она|оно|они) (?:находится|находятся|расположен|расположена)","где находится "),
        (r"сколько (?:он|она|оно|они) (?:стоит|стоят)","сколько стоит "),
        (r"(?:для чего|зачем) (?:он|она|оно|они) (?:нужен|нужна|нужно|нужны|используется)","для чего нужен "),
    )
    for regex,prefix in special:
        if re.fullmatch(regex,q):return prefix+subject
    if not re.match(r"^(?:а )?(?:как|где|когда|почему|зачем|сколько|для чего|что)",q):return None
    # Substitute only exactly one anaphoric token in a short question.
    refs=list(re.finditer(r"\b(?:он|она|оно|они|его|ее|их|этого|этой|это)\b",q))
    if len(refs)!=1:return None
    m=refs[0]
    return (q[:m.start()]+" ".join(a.subject)+q[m.end():]).strip()


# Evidence must answer the requested kind of question, not only mention its topic.
def supports(intent,sentence):
    text=sentence.lower().replace("ё","е")
    rules={
        "location":r"\b(?:наход\w*|располож\w*|размещ\w*|леж\w*|располага\w*|хран\w*|раст\w*|обита\w*|жив\w*|стоит|около|рядом|возле|внутри)\b",
        "purpose":r"\b(?:для|чтобы|назначени\w*|предназнач\w*|служ\w*|нуж\w*|использ\w*|применя\w*)\b",
        "cause":r"\b(?:потому\s+что|из-за|из за|причин\w*|вызыва\w*|обусловл\w*|вследствие|привод\w*\s+к|зависит\s+от|связано\s+с)\b",
        "price":r"(?:(?:\d|бесплатно).{0,30}(?:руб\w*|цен\w*|₽|€|\$|доллар\w*|евро)|(?:стоит|стоимость|цена)\W.{0,30}\d|\bбесплатно\b)",
        "quantity":r"\d|\b(?:один|одна|два|две|три|четыре|пять|несколько|десят\w*|сот\w*|тысяч\w*)\b",
        "time":r"\d|\b(?:январ\w*|феврал\w*|март\w*|апрел\w*|мае|май|июн\w*|июл\w*|август\w*|сентябр\w*|октябр\w*|ноябр\w*|декабр\w*|утром|вечером|ночью|сегодня|завтра|вчера)\b",
    }
    return intent not in rules or bool(re.search(rules[intent],text))
