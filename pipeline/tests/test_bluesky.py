import unittest

from podcaist import publish_bluesky


class BuildRecordTest(unittest.TestCase):
    def test_facet_byte_ranges(self):
        record = publish_bluesky.build_record("Trending: model x is huge", "https://example.github.io/podcaist/posts/2026-11-30-today")
        text = record["text"]
        facet = record["facets"][0]
        start, end = facet["index"]["byteStart"], facet["index"]["byteEnd"]
        extracted = text.encode("utf-8")[start:end].decode("utf-8")
        self.assertEqual(extracted, "https://example.github.io/podcaist/posts/2026-11-30-today")
        self.assertEqual(facet["features"][0]["uri"], "https://example.github.io/podcaist/posts/2026-11-30-today")

    def test_byte_offsets_with_multibyte_text(self):
        emoji_free_but_unicode = "Trending — café time — él modelo del día"
        url = "https://example.github.io/podcaist/posts/2026-11-30"
        record = publish_bluesky.build_record(emoji_free_but_unicode, url)
        start, end = record["facets"][0]["index"]["byteStart"], record["facets"][0]["index"]["byteEnd"]
        self.assertEqual(record["text"].encode("utf-8")[start:end].decode("utf-8"), url)

    def test_trims_long_text_to_fit(self):
        long_text = "word " * 200
        url = "https://example.github.io/podcaist/posts/2026-11-30-today"
        record = publish_bluesky.build_record(long_text, url)
        self.assertLessEqual(len(record["text"]), publish_bluesky.POST_LIMIT)
        self.assertTrue(record["text"].endswith(url))

    def test_record_shape(self):
        record = publish_bluesky.build_record("hello", "https://x.example/y")
        self.assertEqual(record["$type"], "app.bsky.feed.post")
        self.assertIn("createdAt", record)
        self.assertEqual(record["langs"], ["en-US"])


if __name__ == "__main__":
    unittest.main()
