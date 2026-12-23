"""One local chat client, sharing storage and the installation lock with the GUI."""
import desktop
from instance_lock import InstanceLock
from conversation_bootstrap import initialize, needed


def main():
    lock = InstanceLock(desktop.ROOT / ".myai.instance")
    if not lock.acquire():
        print("Эта копия MyAI уже запущена. Закрой её перед запуском консоли.")
        return 1
    try:
        if needed(desktop.DATA):
            print(initialize(desktop.DATA, report=print))
        print("MyAI 2.8 Alpha. Сеть выключена. История и обучение сохраняются в local_data.")
        print("Для выхода введи /exit.")
        while True:
            try:
                question = input("Вы > ").strip()
            except EOFError:
                break
            if question == "/exit":
                break
            if question:
                print("MyAI >", desktop.answer(question, online=False))
        return 0
    except KeyboardInterrupt:
        print("\nРабота остановлена.")
        return 130
    finally:
        lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
