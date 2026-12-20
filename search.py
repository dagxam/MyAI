"""Legacy explicit network-search entry point."""
def search_web(query):
    from web_search import search
    return search(query)[0]
