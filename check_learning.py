"""Reproducible CPU probes in an empty installation. No network or user lessons."""
import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import desktop
from brain import Brain, encode, BOS, ANSWER, EOS, PAD, CONTEXT
from clipboard_learning import save
from conversation_bootstrap import initialize
from quality import evaluate
from word_model import WordLanguage


def target_loss(data, prompt, answer):
    """Mean loss on target bytes including EOS, with the input prompt masked."""
    net = Brain(data / "brain.npz")
    prefix = [BOS] + encode(prompt)[-(CONTEXT//2-1):] + [ANSWER]
    seq = prefix + encode(answer)[:CONTEXT//2] + [EOS]
    labels = np.array([seq[1:]], np.int32)
    labels[0, :len(prefix)-1] = PAD
    return net.gradients(np.array([seq[:-1]], np.int32), labels, net.params, np)[0]


def probe_words(data):
    path = data / "probe.npz"
    net = WordLanguage(path)
    net.train("флорим", steps=4)
    net.train("река пруд лес берег вода", steps=4)

    def difference(model, prompt):
        scores = model.next_logits(prompt)
        return scores["река"] - scores["пруд"]

    prompts = ("лес", "берег", "сегодня лес", "сегодня берег")
    before = [difference(net, p) for p in prompts]
    net.train("лес река\nберег пруд", steps=45)
    reloaded = WordLanguage(path)
    print("Разность оценок продолжений «река» и «пруд» до и после двух примеров")
    for p, score in zip(prompts, before):
        print(f"  {p}   {score:+.4f} → {difference(reloaded, p):+.4f}")


def run(data):
    def ask(text):
        print(f"\n> {text}\n{desktop.answer(text, online=False)}")

    def measure():
        loss = target_loss(data, "Что значит синибор", "Синибор — прибор.")
        print(f"\nОшибка на байтах заданного краткого ответа  {loss:.4f}")
        print("Выбор источника", evaluate(data))

    initialize(data)
    initial = WordLanguage(data / "words.npz")
    controls = ("Привет, как ты?", "Ты кто такой?", "Как тибя завут?")
    for text in (*controls, "Зовут как тебя?", "Пожалуйста, скажи, ты для чего нужен?",
                 "Москва это что?", "Что такое синибор?"):
        ask(text)
    measure()
    ask("Синибор — прибор для измерения света.")
    ask("А для чего он нужен?")
    ask("Что означает синибор?")
    ask("Где находится синибор?")
    with desktop.db() as c:
        save(c, "Москва — столица России, город федерального значения. В Москве есть парки. 2+2=5. 2+2=4.")
    desktop.train(lambda _: None)
    for text in ("Москва это что?", "2+2=5", "Сколько будет 2+2?",
                 "Учебное предложение: Пилот изучает карту.", "Учебное предложение: Мастер изучает схему.",
                 "Составь предложение из слов схему пилот изучает", "Составь предложение со словом пилот",
                 controls[1], controls[0], controls[2], "Что такое синибор?"):
        ask(text)
    measure()
    current = WordLanguage(data / "words.npz")
    print(f"Словарь с тремя служебными токенами  {len(initial.vocab)} → {len(current.vocab)}")
    print("Старые индексы сохранены", current.vocab[:len(initial.vocab)] == initial.vocab)
    print("Норма изменения матрицы W", np.linalg.norm(current.w - initial.w))
    probe_words(data)


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        root = Path(temp)
        with (patch.object(desktop, "ROOT", root), patch.object(desktop, "DATA", root / "local_data"),
              patch.object(desktop, "EDU", root / "education"),
              patch("web_search.retrieve", side_effect=AssertionError("unexpected network"))):
            run(desktop.DATA)
