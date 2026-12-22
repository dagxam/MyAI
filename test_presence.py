import unittest
from presence import Presence, phrase

class PresenceTests(unittest.TestCase):
    def test_varied_presence(self):
        previous=phrase()
        for _ in range(10):
            next_phrase=phrase(previous=previous)
            self.assertNotEqual(previous.split("?")[0],next_phrase.split("?")[0])
            previous=next_phrase
    def test_return_once(self):
        p=Presence()
        self.assertFalse(p.observe(0))
        self.assertFalse(p.observe(91))
        self.assertTrue(p.observe(1))
        self.assertFalse(p.observe(0))
        self.assertFalse(p.observe(100))
        self.assertTrue(p.observe(0))
    def test_busy_and_confirmation(self):
        p=Presence()
        p.observe(100)
        self.assertFalse(p.observe(1,ready=False))
        self.assertTrue(p.observe(3))
        p.observe(100)
        p.confirmed()
        self.assertFalse(p.observe(0))
    def test_disabled_and_stale(self):
        p=Presence()
        p.observe(100)
        p.observe(1,ready=False)
        self.assertFalse(p.observe(30))
        p.observe(100)
        self.assertFalse(p.observe(0,enabled=False))
        self.assertFalse(p.observe(1))
        p.observe(100)
        self.assertFalse(p.observe(None))
        self.assertFalse(p.observe(0))

if __name__=="__main__":unittest.main()
