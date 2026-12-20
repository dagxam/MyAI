import unittest
from unittest.mock import patch
from web_search import general_web,bing_rss,public_url,read_public_article

class WebResearchTests(unittest.TestCase):
    def test_reads_article_not_only_snippet(self):
        article=("В статье описывается работа устройства и его важные технические свойства. "*8)
        row={"url":"https://example.org/a","title":"Устройство","text":"Краткая выдержка","kind":"snippet"}
        with patch("web_search.fetch_public_page",return_value="<nav>Не использовать меню</nav><p>"+article+"</p><script>private script</script>"):
            result=read_public_article(row)
        self.assertEqual(result["kind"],"article")
        self.assertIn("технические свойства",result["text"])
        self.assertNotIn("private script",result["text"])
    def test_fallback_general_search(self):
        rss="<rss><channel><item><title>Статья</title><link>https://example.org/page</link><description>Статья о многолетних деревьях.</description></item></channel></rss>"
        with patch("web_search.duckduckgo",return_value=[]),patch("web_search.fetch",return_value=rss),patch("web_search.read_public_article",side_effect=lambda x:x):
            self.assertEqual(general_web("деревья")[0]["url"],"https://example.org/page")
    def test_blocks_private_destination(self):
        import socket
        with patch("socket.getaddrinfo",return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,"",("127.0.0.1",443))]):
            self.assertFalse(public_url("https://example.org/"))
        self.assertFalse(public_url("file:///C:/test"))
        self.assertFalse(public_url("https://user:password@example.org"))
        self.assertFalse(public_url("https://example.org:444"))
    def test_redirect_to_private_is_not_requested(self):
        from web_search import fetch_public_page
        from unittest.mock import MagicMock
        import socket
        first=MagicMock()
        first.status=302
        first.getheader.return_value="https://127.0.0.1/secret"
        public=(socket.AF_INET,socket.SOCK_STREAM,6,"",("93.184.216.34",443))
        private=(socket.AF_INET,socket.SOCK_STREAM,6,"",("127.0.0.1",443))
        with patch("socket.getaddrinfo",side_effect=[[public],[private]]),patch("socket.create_connection") as connect,patch("ssl.create_default_context"),patch("http.client.HTTPSConnection") as connection:
            connection.return_value.getresponse.return_value=first
            with self.assertRaises(ValueError):fetch_public_page("https://example.org/")
            connect.assert_called_once_with(("93.184.216.34",443),timeout=7)

if __name__=="__main__":unittest.main()
