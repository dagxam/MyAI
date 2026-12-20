import json
import os

CHAT_FILE = "data/chat.json"
KNOWLEDGE_FILE = "data/knowledge.json"


def load_chat():

    if not os.path.exists(CHAT_FILE):
        return []

    with open(CHAT_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_chat(messages):

    with open(CHAT_FILE, "w", encoding="utf-8") as f:
        json.dump(messages, f, ensure_ascii=False, indent=4)


def load_knowledge():

    if not os.path.exists(KNOWLEDGE_FILE):
        return {}

    with open(KNOWLEDGE_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_knowledge(data):

    with open(KNOWLEDGE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)
