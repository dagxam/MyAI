"""Legacy compatibility entry point, always offline."""
def ask_ai(messages):
    from desktop import answer
    questions=[str(m.get("content","")) for m in messages if m.get("role")=="user"]
    if not questions:return "Задай вопрос."
    return answer(questions[-1],questions[-2] if len(questions)>1 else "",online=False)
