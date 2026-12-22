"""Coarse Windows session activity; never records keys, coordinates or identity."""
import os
import re

def setup(c):
    c.execute("CREATE TABLE IF NOT EXISTS presence_phrases(phrase TEXT PRIMARY KEY)")

def learn(c,texts):
    """Keep short, impersonal questions about presence, never commands or identity."""
    setup(c)
    c.execute("DELETE FROM presence_phrases")
    when=r"(?:(?:сегодня|теперь|сейчас|снова|уже|ещё|еще) )?"
    state=r"(?:подош[её]л|приш[её]л|заглянул|появился|заш[её]л|вернулся|возвратился|подоспел|здесь|рядом|на месте|на связи|у компьютера)"
    pattern=re.compile(r"(?<![\w-])кто "+when+state+r"(?: (?:сюда|сегодня|снова|на связь|к компьютеру|к нам))?\?",re.I)
    questions=set()
    for text in texts:
        for m in pattern.finditer(text):
            questions.add(m[0][0].upper()+m[0][1:])
            if len(questions)>=30:break
        if len(questions)>=30:break
    c.executemany("INSERT INTO presence_phrases VALUES(?)",((v,) for v in sorted(questions)))

def idle_seconds():
    if os.name!="nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        class LASTINPUTINFO(ctypes.Structure):
            _fields_=[("cbSize",wintypes.UINT),("dwTime",wintypes.DWORD)]
        info=LASTINPUTINFO()
        info.cbSize=ctypes.sizeof(info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        ticks=ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        return ((ticks-info.dwTime)&0xFFFFFFFF)/1000.0
    except (AttributeError,OSError):
        return None

class Presence:
    """Emit one return notice per idle period; defer while another task runs."""
    def __init__(self,idle_threshold=90,active_window=12):
        self.idle_threshold=idle_threshold
        self.active_window=active_window
        self.armed=False
        self.pending=False
    def reset(self):
        self.armed=False
        self.pending=False
    def confirmed(self):
        self.reset()
    def observe(self,idle,ready=True,enabled=True):
        if not enabled or idle is None or idle<0:
            self.reset()
            return False
        if idle>=self.idle_threshold:
            self.armed=True
            self.pending=False
            return False
        if self.armed and idle<=self.active_window:
            self.armed=False
            self.pending=True
        if idle>self.active_window:
            self.pending=False
        if self.pending and ready:
            self.pending=False
            return True
        return False

def phrase(confirmed=False, previous="", c=None, data=None,recent=()):
    """Compose short presence messages without collecting identity or input logs."""
    import random
    if confirmed:
        starts=("Рад, что ты здесь.", "Хорошо, ты на месте.", "Отлично, продолжим.", "Я на связи.")
        ends=("Чем займёмся?", "Можешь задать вопрос.", "Что будем делать?", "")
    else:
        starts=("Кто здесь?", "Кто подошёл?", "Кто сейчас у компьютера?",
                "Ты вернулся?", "Кто-то снова за компьютером?", "Есть кто-нибудь?")
        ends=("Нажми «Я здесь», если ты рядом.", "Если это ты, дай знать.", "")
    learned=()
    if not confirmed and c is not None:
        setup(c)
        learned=tuple(r[0] for r in c.execute("SELECT phrase FROM presence_phrases ORDER BY phrase LIMIT 30"))
    starts=tuple(dict.fromkeys((*learned,*starts)))
    fresh=tuple(a for a in starts if not any(msg.startswith(a) for msg in (previous,*recent)))
    if not fresh:fresh=tuple(a for a in starts if not previous.startswith(a))
    starts=fresh or starts
    # Keep fresh learned wording among the candidates; randomize cold-start
    # fallback order rather than deterministically oscillating between two.
    taught=[s for s in starts if s in learned];defaults=[s for s in starts if s not in learned]
    random.shuffle(taught);random.shuffle(defaults);starts=(*taught,*defaults)
    if c is not None:
        from phrasing import choose
        prompt="Пользователь подтвердил, что он здесь" if confirmed else "После паузы появилась активность. Уточни, кто рядом"
        try:
            return choose(c,prompt,starts,ends,data,previous,limit=24)
        except (OSError,ValueError):
            pass
    return random.choice(starts)+(" "+tail if (tail:=random.choice(ends)) else "")
