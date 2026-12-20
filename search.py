
from ddgs import DDGS


def search_web(query):

    result_text = ""

    with DDGS() as ddgs:

        results = ddgs.text(query, max_results=5)

        for r in results:

            result_text += f"""
Название: {r.get('title','')}
Ссылка: {r.get('href','')}
Описание: {r.get('body','')}

"""

    return result_text
