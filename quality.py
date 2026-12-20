"""Small fixed diagnostic, not a measure of general intelligence."""
from reasoning import compose
from neural_model import NeuralRanker

CASES=(
 ("Как заменить аккумулятор ноутбука?", "Аккумулятор ноутбука заменяют по инструкции производителя.", "Аккумуляция капитала зависит от доходов."),
 ("Что такое теплотрасса?", "Теплотрасса снабжает здания теплом.", "Теплоизоляция снижает потери энергии."),
 ("Как настроить беспроводную сеть?", "Беспроводная сеть настраивается через параметры Wi-Fi.", "Настройка сетки на странице HTML."),
 ("Где хранится резервная копия?", "Резервная копия хранится на отдельном диске.", "Резервирование мест в гостинице."),
 ("Как создать бегущую строку?", "Бегущая строка создаётся с помощью CSS-анимации.", "Создание страницы HTML с заголовком."),
 ("Как работает принтер?", "Принтер печатает документы на бумаге.", "Принцип работы процессора."),
)
NEGATIVE=(
 ("компьютер","Компьютеризация производства продолжается."),
 ("принтер","Принцип работы устройства описан в инструкции."),
 ("аккумулятор","Аккумуляция капитала зависит от дохода."),
 ("теплотрасса","Теплоизоляция уменьшает потери энергии."),
 ("Как создать бегущую строку в HTML?","Создание обычного HTML документа и таблицы."),
 ("автоматизация","Автомобиль движется по дороге."),
)

def evaluate(data):
    rank=NeuralRanker(data/"ranker.npz")
    hits=violations=rank_hits=0
    for q,good,bad in CASES:
        chosen=compose(q,[("good","",good),("bad","",bad)],rank,limit=1)
        hits+=bool(chosen and chosen[0][0]=="good")
        if rank.steps:
            scores=rank.scores(q,[good,bad])
            rank_hits+=bool(scores[0]>scores[1])
    for q,bad in NEGATIVE:
        violations+=bool(compose(q,[("bad","",bad)],rank))
    return {"correct":hits,"cases":len(CASES),"false_matches":violations,"negative_cases":len(NEGATIVE),"rank_correct":rank_hits,"rank_trained":bool(rank.steps)}

def report(data):
    r=evaluate(data)
    return (f"Контрольный набор (фиксированные примеры, не общий интеллект):\n"
            f"Правильный источник: {r['correct']}/{r['cases']}\nЛожные совпадения: {r['false_matches']}/{r['negative_cases']}\n"
            +(f"Отдельно нейронное ранжирование: {r['rank_correct']}/{r['cases']}" if r["rank_trained"] else "Ранжировщик ещё не обучен.")
            +"\nЯзыковые модели экспериментальные; свободная генерация не проверяется этим тестом.")
