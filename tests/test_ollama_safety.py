import unittest

from backend.app.rag.ollama_synthesizer import OllamaSynthesizer


class OllamaSafetyTests(unittest.TestCase):
    def test_loopback_url_is_accepted(self):
        client = OllamaSynthesizer("http://127.0.0.1:11434/api/chat")
        self.assertEqual(client.url, "http://127.0.0.1:11434/api/chat")

    def test_remote_url_is_rejected(self):
        with self.assertRaises(ValueError):
            OllamaSynthesizer("https://example.com/api/chat")


if __name__ == "__main__":
    unittest.main()
