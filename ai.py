from ollama import chat


def ask_ai(messages):

    response = chat(
        model="qwen3:8b",
        messages=messages
    )

    return response["message"]["content"]
