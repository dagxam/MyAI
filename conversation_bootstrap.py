"""One-time local initialization using only bundled conversational lessons.

Never reads user documents, history, the network, or replaces existing weights.
Normal self-learning continues through the existing approved-material pipeline.
"""
from pathlib import Path
from neural_model import STARTER, NeuralRanker, TinyLanguage
from word_model import WordLanguage
from brain import Brain
import dialogue_model

MODEL_FILES=("ranker.npz","language.npz","words.npz","brain.npz",dialogue_model.FILE)

def needed(data):
    return any(not (Path(data)/p).is_file() for p in MODEL_FILES)

def initialize(data, report=lambda s:None, cancel=lambda:False):
    data=Path(data)
    data.mkdir(parents=True,exist_ok=True)
    corpus="\n".join("вопрос: "+q+"\nответ: "+a for q,a in STARTER)
    trained=[]
    jobs=(
        (dialogue_model.FILE,lambda p:dialogue_model.initialize(p,cancel)),
        ("ranker.npz",lambda p:NeuralRanker(p).train(STARTER,steps=40,report=report,cancel=cancel)),
        ("language.npz",lambda p:TinyLanguage(p).train(corpus,steps=50,report=report,cancel=cancel)),
        ("words.npz",lambda p:WordLanguage(p).train(corpus,steps=70,report=report,cancel=cancel)),
        ("brain.npz",lambda p:Brain(p).train([],STARTER,steps=50,report=report,cancel=cancel)),
    )
    for name,run in jobs:
        path=data/name
        if cancel():return "Начальное обучение остановлено. Выполненные шаги сохранены."
        if path.is_file():continue
        report("Обучаю основы общения: "+name)
        run(path)
        if path.is_file():trained.append(name)
    if cancel():return "Начальное обучение остановлено. Выполненные шаги сохранены."
    return "Основы знакомства, общения и обучения подготовлены." if not needed(data) else "Начальная тренировка не полностью завершена. Можно продолжить обучение."
