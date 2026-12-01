import unittest

from podcaist import frontmatter


class RoundTripTest(unittest.TestCase):
    def test_flat_scalars(self):
        data = {"title": 'Quoting "stuff"', "description": "plain", "n": 3, "ok": True}
        text = frontmatter.dump(data)
        parsed = frontmatter.parse(text)
        self.assertEqual(parsed["title"], 'Quoting "stuff"')
        self.assertEqual(parsed["description"], "plain")
        self.assertEqual(parsed["n"], "3")  # writer quotes all scalars
        self.assertTrue(parsed["ok"])

    def test_string_lists(self):
        data = {"tags": ["one", "two words", 'with "quote"']}
        parsed = frontmatter.parse(frontmatter.dump(data))
        self.assertEqual(parsed["tags"], ["one", "two words", 'with "quote"'])

    def test_inline_empty_list(self):
        parsed = frontmatter.parse("tags: []\ntitle: \"x\"")
        self.assertEqual(parsed["tags"], [])
        self.assertEqual(parsed["title"], "x")

    def test_newlines_stripped_in_scalars(self):
        parsed = frontmatter.parse(frontmatter.dump({"title": "a\nb"}))
        self.assertEqual(parsed["title"], "a b")


class SplitMarkdownTest(unittest.TestCase):
    def test_split(self):
        md = '---\ntitle: "T"\nn: 1\n---\n\n## Body\n\nText.\n'
        meta, body = frontmatter.split_markdown(md)
        self.assertEqual(meta["title"], "T")
        self.assertEqual(meta["n"], 1)
        self.assertTrue(body.startswith("## Body"))

    def test_no_frontmatter_raises(self):
        with self.assertRaises(ValueError):
            frontmatter.split_markdown("## Just a body")

    def test_astro_compatible_edge_cases(self):
        md = '---\ndescription: "colon: inside"\n---\n\nbody'
        meta, _ = frontmatter.split_markdown(md)
        self.assertEqual(meta["description"], "colon: inside")


if __name__ == "__main__":
    unittest.main()
