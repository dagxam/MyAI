
from ollama import chat
from search import search_web
import json
import os

MEMORY_FILE = "memory.json"

if os.path.exists(MEMORY_FILE):
    with open(MEMORY_FILE, "r", encoding="utf-8") as f:
        messages = json.load(f)
else:
    messages = []

while True:

    user = input("Ты: ")

    if user.lower() == "выход":
        break

    if user.lower().startswith("найди"):

        query = user.replace("найди", "").strip()

        print("Поиск в интернете...")

        web_data = search_web(query)

        print("\nНайдено:\n")
        print(web_data)

        prompt = f"""
Используя найденную информацию, ответь пользователю.

Запрос:
{query}

Информация:
{web_data}
"""

        messages.append({
            "role": "user",
            "content": prompt
        })

    else:

        messages.append({
            "role": "user",
            "content": user
        })

    response = chat(
        model="qwen3:8b",
        messages=messages
    )

    answer = response["message"]["content"]

    print("\nAI:", answer, "\n")

    messages.append({
        "role": "assistant",
        "content": answer
    })

    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump(messages, f, ensure_ascii=False, indent=4)
