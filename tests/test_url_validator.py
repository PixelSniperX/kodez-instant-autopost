"""Run with:  python -m unittest discover -s tests -v   (no extra dependencies needed)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.url_validator import find_urls, normalize_url  # noqa: E402


class NormalizeTests(unittest.TestCase):
    def test_accepts_http_and_https(self):
        self.assertEqual(normalize_url("https://example.com/a?b=1#c"), "https://example.com/a?b=1#c")
        self.assertEqual(normalize_url("HTTP://Example.COM"), "http://example.com")

    def test_rejects_bad_schemes_and_hosts(self):
        for bad in [
            "ftp://example.com", "javascript:alert(1)", "https://localhost/x", "http://127.0.0.1",
            "http://192.168.1.5", "https://example", "https://exa mple.com", "https://",
            "https://user:pw@example.com", "https://example.com:99999", "example.com",
            "https://1.2.3.999", "", "   ",
        ]:
            self.assertIsNone(normalize_url(bad), bad)

    def test_too_long(self):
        self.assertIsNone(normalize_url("https://example.com/" + "a" * 2100))

    def test_strips_trailing_punctuation(self):
        self.assertEqual(normalize_url("https://example.com/path)."), "https://example.com/path")
        self.assertEqual(
            normalize_url("https://en.wikipedia.org/wiki/Foo_(bar)"),
            "https://en.wikipedia.org/wiki/Foo_(bar)",
        )

    def test_non_ascii_is_encoded(self):
        from urllib.parse import quote

        word = "සිංහල"
        self.assertEqual(normalize_url(f"https://example.com/{word}"), "https://example.com/" + quote(word))
        self.assertEqual(normalize_url("https://bücher.de/x"), "https://xn--bcher-kva.de/x")

    def test_public_ip_ok(self):
        self.assertEqual(normalize_url("http://8.8.8.8:8080/x"), "http://8.8.8.8:8080/x")


class FindUrlsTests(unittest.TestCase):
    def test_no_text(self):
        self.assertEqual(find_urls(None).valid, [])
        self.assertEqual(find_urls("hello world").valid, [])

    def test_first_valid_wins_and_dedupes(self):
        scan = find_urls("a https://one.example/x b https://two.example c https://one.example/x")
        self.assertEqual(scan.valid, ["https://one.example/x", "https://two.example"])

    def test_invalid_reported(self):
        scan = find_urls("https://localhost/x and https://good.example")
        self.assertEqual(scan.valid, ["https://good.example"])
        self.assertEqual(scan.invalid, ["https://localhost/x"])

    def test_text_link_entity(self):
        entity = SimpleNamespace(type="text_link", url="https://hidden.example/p", offset=0, length=4)
        scan = find_urls("Click here", [entity])
        self.assertEqual(scan.valid, ["https://hidden.example/p"])

    def test_bare_domain_entity_is_invalid(self):
        entity = SimpleNamespace(type="url", url=None, offset=5, length=11)
        scan = find_urls("Link example.com", [entity])
        self.assertEqual(scan.valid, [])
        self.assertEqual(scan.invalid, ["example.com"])

    def test_emoji_offsets(self):
        text = "😀😀 Click https://after.example"
        entity = SimpleNamespace(type="text_link", url="https://hidden.example", offset=5, length=5)
        scan = find_urls(text, [entity])
        self.assertEqual(scan.valid, ["https://hidden.example", "https://after.example"])


if __name__ == "__main__":
    unittest.main()
