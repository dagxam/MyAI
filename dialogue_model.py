"""Small supervised dialogue model trained locally from annotated lessons.

The encoder uses unordered word features. The second network predicts one
token from the act and preceding tokens. Only edges observed for that act
are legal, so a new name can be copied without generating arbitrary facts.
Factual retrieval and permission decisions never use this classifier.
"""
from functools import lru_cache
from pathlib import Path
import re
import numpy as np
from neural_model import atomic_save, softmax
from reasoning import normalize

# Multiple utterances can express one act. The two sides are independent
# training sets, not a mapping of a question to a stored answer.
INPUTS = {
    "who": ("кто ты", "кто ты вообще такой", "кто ты вообще такая", "кто ты вообще", "расскажи о себе"),
    "name": ("как тебя зовут", "как тебя звать", "твое имя", "как твое имя",
             "как к тебе обращаться", "какое у тебя имя", "как тебя называют",
             "как тебя зовут сейчас", "как мне тебя называть"),
    "purpose": ("зачем ты", "зачем ты нужен", "зачем ты создан", "зачем тебя создали",
                "почему тебя создали", "для чего ты", "для чего ты нужен", "для чего тебя создали",
                "какая у тебя задача", "какое у тебя назначение", "какая твоя цель",
                "зачем ты существуешь", "в чем твоя задача", "для чего ты создан"),
    "capability": ("что ты умеешь", "что умеешь", "что ты можешь", "что можешь",
                   "твои возможности", "что ты умеешь делать", "чем ты можешь помочь",
                   "как ты учишься", "как ты обучаешься", "как ты устроен", "как ты работаешь"),
    "status": ("как дела", "как у тебя дела", "как твои дела", "как ты", "как ты поживаешь",
               "как поживаешь", "как настроение", "как у тебя настроение", "как жизнь",
               "как сам", "как сама", "как себя чувствуешь", "как у тебя все"),
    "activity": ("что делаешь", "что ты делаешь", "чем занят", "чем ты занят",
                 "что нового", "как работаешь", "чем занимаешься", "чем ты занимаешься"),
    "thanks": ("спасибо", "спасибо большое", "благодарю", "спасибочки", "спасибо тебе",
               "благодарю тебя", "большое спасибо тебе"),
    "bye": ("пока", "до свидания", "до встречи", "спокойной ночи"),
    "help": ("можешь помочь", "помоги мне", "ты можешь мне помочь", "мне нужна помощь",
             "я хочу поговорить", "давай поговорим", "поговорим"),
    "human": ("ты человек", "ты живой", "ты настоящий человек", "ты живой человек",
              "у тебя есть чувства", "у тебя есть сознание"),
    "storage": ("где хранятся знания", "где ты хранишь знания"),
    "limits": ("ты знаешь все", "если ты не знаешь ответ", "ты все знаешь"),
    "unknown": ("почему ты спрашиваешь", "зачем ты спрашиваешь"),
    "documents": ("как добавить документы", "как добавить учебник"),
    "praise": ("молодец", "отлично", "хорошо", "понятно", "класс", "супер",
               "отличная работа", "спасибо молодец"),
}
OUTPUTS = {
    "hello": ("Привет @user !", "Здравствуй @user !", "Приветствую @user !"),
    "salam": ("Салам @user !", "Ва алейкум ассалам @user !"),
    "who": ("Я @name , твой локальный помощник .", "Я @name , обучаемый помощник .",
            "Я @name , твой обучаемый помощник ."),
    "name": ("Меня зовут @name .", "Моё имя — @name .", "Можешь звать меня @name ."),
    "purpose": ("Я учусь помогать тебе с вопросами .", "Я помогаю тебе решать задачи .",
                "Я учусь решать задачи ."),
    "capability": ("Я учусь на твоих объяснениях .", "Учусь на разрешённых материалах .",
                   "Могу учиться на твоих исправлениях ."),
    "status": ("Я готов учиться .", "Сейчас я готов работать .", "Я готов продолжать обучение ."),
    "ask_user": ("А у тебя как дела ?", "А у тебя что нового ?"),
    "activity": ("Сейчас общаюсь с тобой .", "Я готов изучать новое ."),
    "thanks": ("Пожалуйста @user !", "Пожалуйста @user , обращайся !",
               "Пожалуйста @user , рад помочь !"),
    "bye": ("До встречи !", "Пока @user !", "До следующего разговора !"),
    "help": ("Что хочешь обсудить ?", "Какую задачу разберём ?", "Чем займёмся ?"),
    "human": ("Я программа без человеческих чувств .", "Я локальный помощник без сознания ."),
    "storage": ("Я храню знания в локальной базе .", "Знания хранятся в папке local_data ."),
    "limits": ("Я могу ошибаться .", "Мне нужны проверенные примеры ."),
    "unknown": ("Мне не хватает данных .", "Можешь уточнить вопрос ?"),
    "documents": ("Положи материалы в папку education .", "Выбери документы для изучения ."),
    "praise": ("Спасибо !", "Хорошо !", "Продолжим ?"),
}
ACTS = tuple(INPUTS)
TAGS = tuple(OUTPUTS)
WORDS = sorted({w for rows in INPUTS.values() for line in rows for w in line.split()})
VOCAB = ["<start>", "<end>"] + sorted({w for rows in OUTPUTS.values() for line in rows for w in line.split()})
FILE = "dialogue-v1.npz"


def features(words):
    x = np.zeros(len(WORDS), np.float32)
    for word in words:
        x[WORDS.index(word)] = 1
    return x / max(1., np.linalg.norm(x))


def context(tag, left, last):
    size = len(VOCAB)
    x = np.zeros(len(TAGS) + 2 * size, np.float32)
    x[TAGS.index(tag)] = 1.5
    x[len(TAGS) + left] = .5
    x[len(TAGS) + size + last] = 1
    return x


def examples():
    # Build constraints from adjacent words, never from a list of complete replies.
    edges = {}
    inputs, targets = [], []
    for tag, rows in OUTPUTS.items():
        for sentence in rows:
            left = last = 0
            for token in sentence.split() + ["<end>"]:
                current = VOCAB.index(token)
                inputs.append(context(tag, left, last))
                targets.append(current)
                edges.setdefault((tag, last), set()).add(current)
                left, last = last, current
    return np.stack(inputs), np.array(targets), edges


X, Y, EDGES = examples()


def fit(x, y, outputs, rng, cancel):
    # Full-batch backpropagation, Adam moments live only during bootstrap.
    weights = [rng.normal(0, .12, shape).astype(np.float32)
               for shape in ((x.shape[1], 48), (48, outputs))]
    first, second = [np.zeros_like(w) for w in weights], [np.zeros_like(w) for w in weights]
    for step in range(1, 81):
        if cancel():
            return None
        h = np.tanh(x @ weights[0])
        delta = softmax(h @ weights[1])
        delta[np.arange(len(y)), y] -= 1
        delta /= len(y)
        gradients = (x.T @ ((delta @ weights[1].T) * (1 - h*h)), h.T @ delta)
        for i, g in enumerate(gradients):
            first[i] = .9 * first[i] + .1 * g
            second[i] = .999 * second[i] + .001 * g*g
            weights[i] -= .035 * (first[i] / (1 - .9**step)) / (np.sqrt(second[i] / (1 - .999**step)) + 1e-8)
    return weights


def train(cancel=lambda: False):
    rng = np.random.default_rng(263)
    rows = [(features(line.split()), i) for i, tag in enumerate(ACTS) for line in INPUTS[tag]]
    x, y = zip(*rows)
    encoder = fit(np.stack(x), np.array(y), len(ACTS), rng, cancel)
    if encoder is None:
        return None
    decoder = fit(X, Y, len(VOCAB), rng, cancel)
    return (*encoder, *decoder) if decoder is not None else None


@lru_cache(maxsize=1)
def default():
    return train()


def initialize(path, cancel):
    weights = train(cancel)
    if weights and not cancel():
        atomic_save(path, **dict(zip(("enc", "intent", "dec", "token"), weights)))


@lru_cache(maxsize=4)
def load(path, modified):
    shapes = [(len(WORDS), 48), (48, len(ACTS)), (X.shape[1], 48), (48, len(VOCAB))]
    with np.load(path, allow_pickle=False) as f:
        weights = tuple(f[k] for k in ("enc", "intent", "dec", "token"))
    if any(w.shape != shape or not np.isfinite(w).all() for w, shape in zip(weights, shapes)):
        raise ValueError("Повреждены веса диалога")
    return weights


def model(data):
    path = Path(data) / FILE if data else None
    if path and path.is_file():
        return load(path, path.stat().st_mtime_ns)
    # Console clients can ask before the GUI has bootstrapped its files.
    return default()


def intent(text, data=None):
    from conversation import _one_edit
    key = re.sub(r"^(?:(?:а|ну|пожалуйста|скажи(?: мне)?|подскажи(?: мне)?) )+", "", normalize(text))
    words = key.removesuffix(" пожалуйста").split()
    if not 1 <= len(words) <= 7:
        return None
    edits = 0
    for i, word in enumerate(words):
        if word in WORDS:
            continue
        if len(word) < 4 or edits >= 2:
            return None
        choices = [w for w in WORDS if len(w) >= 4 and _one_edit(w, word) == 1]
        if len(choices) != 1:
            return None
        words[i] = choices[0]
        edits += 1
    if edits == len(words):
        return None
    enc, head, _, _ = model(data)
    scores = softmax(np.tanh(features(words) @ enc) @ head)
    best = int(scores.argmax())
    tag = ACTS[best]
    # Avoid routing an unrelated topic, request or incomplete fragment based
    # only on a high softmax score. Allow permutations and extra known qualifiers.
    support = [set(line.split()) for line in INPUTS[tag]]
    tokens = set(words)
    if scores[best] < .80 or not any(s <= tokens for s in support) or not tokens <= set.union(*support):
        return None
    return tag


def speak(c, data, prompt, tags, name, user):
    """Autoregressive constrained decoding with a trainable word-model prior."""
    _, _, dec, head = model(data)
    from word_model import WordLanguage
    path = Path(data) / "words.npz" if data else None
    lm = WordLanguage(path) if path and path.is_file() else None
    recent = [row[0].casefold() for row in c.execute(
        "SELECT answer FROM history WHERE answer!='Ожидает ответа.' ORDER BY rowid DESC LIMIT 4")]
    profile = {"@name": name, "@user": ", " + user if user else ""}
    text = ""
    for tag in tags:
        left = last = 0
        for _ in range(24):
            options = sorted(EDGES[tag, last])
            logits = np.tanh(context(tag, left, last) @ dec) @ head
            prior = lm.next_logits(prompt + " " + text) if lm and len(options) > 1 else {}
            def score(i):
                word = profile.get(VOCAB[i], VOCAB[i])
                continuation = (text + ("" if word in ".,!?" else " ") + word).strip().casefold()
                penalty = sum((6 - j) for j, reply in enumerate(recent) if reply.startswith(continuation))
                return float(logits[i]) + .25 * prior.get(word.casefold(), 0.) - penalty
            current = max(options, key=score)
            if current == 1:
                break
            word = profile.get(VOCAB[current], VOCAB[current])
            if word:
                text += ("" if word[0] in ".,!?" or not text else " ") + word
            left, last = last, current
    return text
