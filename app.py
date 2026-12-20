from ai import ask_ai
from search import search_web
from memory import *

messages = load_chat()

while True:

    user = input("Ты: ")

    if user.lower() == "выход":

        save_chat(messages)
        break

    if user.lower().startswith("запомни:"):

        text = user[8:].strip()

        data = load_knowledge()

        if "notes" not in data:
            data["notes"] = []

        data["notes"].append(text)

        save_knowledge(data)

        print("AI: Запомнил.")

        continue

    if user.lower() == "покажи знания":

        data = load_knowledge()

        print(data)

        continue

    if user.lower().startswith("найди"):

        query = user.replace("найди", "").strip()

        print("Поиск в интернете...")

        web_data = search_web(query)

        prompt = f"""
Ответь на вопрос пользователя.

Вопрос:
{query}

Информация из интернета:
{web_data}
"""

        messages.append(
            {
                "role": "user",
                "content": prompt
            }
        )

    else:

        messages.append(
            {
                "role": "user",
                "content": user
            }
        )

    answer = ask_ai(messages)

    print("\nAI:", answer, "\n")

    messages.append(
        {
            "role": "assistant",
            "content": answer
        }
    )

    save_chat(messages)
