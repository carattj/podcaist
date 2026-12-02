import json
import unittest

from podcaist import generate_digest
from podcaist.config import Settings, Paths
from pathlib import Path


def make_settings():
    return Settings(
        site_url="https://example.github.io/podcaist",
        title="Podcaist",
        tagline="",
        author="Tester",
        description="desc",
        language="en-us",
        podcast_title="Podcaist - HF Trends",
        podcast_category="Technology",
        podcast_explicit=False,
        podcast_owner_email="t@example.com",
        hosts={"a": {"name": "Aria", "voice": "v-a"}, "b": {"name": "Miles", "voice": "v-b"}},
        paths=Paths(root=Path("."), site=Path("."), posts=Path("posts"),
                    audio=Path("audio"), public=Path("public"), data=Path("data")),
    )


def valid_pack():
    return {
        "title": "Llama-4 dominates",
        "description": "One or two sentences.",
        "post_body": "## What's hot\n\nBody text.",
        "script": [{"speaker": "a", "line": "Hello!"} for _ in range(10)],
    }


class BuildInputTest(unittest.TestCase):
    def test_contains_all_sources(self):
        trends = {
            "models": [{"id": "m/m", "likes": 5, "downloads": 10, "pipeline_tag": "text-generation", "url": "https://huggingface.co/m/m"}],
            "datasets": [{"id": "d/d", "likes": 2, "url": "https://huggingface.co/datasets/d/d"}],
            "spaces": [{"id": "s/s", "likes": 1, "url": "https://huggingface.co/spaces/s/s"}],
            "papers": [{"id": "2611.1", "title": "P", "upvotes": 3, "authors": ["X"], "url": "https://huggingface.co/papers/2611.1", "summary": "sum"}],
        }
        text = generate_digest.build_input(trends)
        self.assertIn("m/m", text)
        self.assertIn("d/d", text)
        self.assertIn("s/s", text)
        self.assertIn("P", text)
        self.assertIn("TRENDING MODELS", text)
        # paper abstracts are source material even without fetched cards
        self.assertIn("SOURCE MATERIAL", text)
        self.assertIn("--- PAPER: P ---", text)

    def test_source_material_section(self):
        trends = {
            "models": [{"id": "m/m", "likes": 1, "downloads": 1, "pipeline_tag": None, "url": "u"}],
            "datasets": [], "spaces": [],
            "papers": [{"id": "1", "title": "Paper One", "upvotes": 2, "authors": [], "url": "u",
                        "summary": "The paper's abstract text."}],
        }
        cards = {"m/m": "# m/m model card\n\nIt does reasoning."}
        text = generate_digest.build_input(trends, cards=cards)
        self.assertIn("SOURCE MATERIAL", text)
        self.assertIn("--- PAGE: m/m ---", text)
        self.assertIn("It does reasoning.", text)
        self.assertIn("--- PAPER: Paper One ---", text)
        self.assertIn("The paper's abstract text.", text)


class SystemPromptTest(unittest.TestCase):
    def test_style_guide_and_hosts_present(self):
        prompt = generate_digest.build_system_prompt(make_settings())
        for marker in (
            "DIALOGUE STYLE",
            "Hey everyone, welcome back.",
            "deep dive",
            "You've hit the nail on the head",
            "So as we wrap things up",
            "And on that note",
            "Until next time, keep [relevant verb].",
            "Aria",
            "Miles",
        ):
            self.assertIn(marker, prompt, f"prompt missing: {marker!r}")

    def test_investigation_wording_no_google(self):
        prompt = generate_digest.build_system_prompt(make_settings())
        self.assertIn("INVESTIGATION", prompt)
        self.assertIn("SOURCE MATERIAL", prompt)
        self.assertIn("Do not recite the data block", prompt)
        self.assertNotIn("Google", prompt)
        self.assertIn("No URLs or markdown in script lines", prompt)

    def test_script_contract_targets_rich_dialogue(self):
        prompt = generate_digest.build_system_prompt(make_settings())
        self.assertIn("16-28 objects", prompt)
        self.assertIn("4-7 minutes", prompt)
        # written companion stays distinct from the spoken script
        self.assertIn("not a transcript", prompt)


class ExtractJsonTest(unittest.TestCase):
    def test_plain_json(self):
        text = '{"a": 1}'
        self.assertEqual(generate_digest.extract_json(text), {"a": 1})

    def test_fenced_json(self):
        text = '```json\n{"a": {"b": "}"}}\n```'
        self.assertEqual(generate_digest.extract_json(text), {"a": {"b": "}"}})

    def test_json_with_surrounding_prose(self):
        text = 'Sure! Here it is:\n{"a": [1, 2], "b": "with \\"quote\\""}\nHope this helps.'
        self.assertEqual(generate_digest.extract_json(text)["a"], [1, 2])

    def test_braces_inside_strings(self):
        text = '{"a": "literal } brace { inside"}'
        self.assertEqual(generate_digest.extract_json(text)["a"], "literal } brace { inside")

    def test_no_json_raises(self):
        with self.assertRaises(generate_digest.DigestError):
            generate_digest.extract_json("no json here")

    def test_unbalanced_raises(self):
        with self.assertRaises(generate_digest.DigestError):
            generate_digest.extract_json('{"a": [1, 2')


class ValidatePackTest(unittest.TestCase):
    def test_happy_path(self):
        pack = generate_digest.validate_pack(valid_pack())
        self.assertEqual(pack["title"], "Llama-4 dominates")

    def test_missing_key(self):
        pack = valid_pack()
        del pack["post_body"]
        with self.assertRaises(generate_digest.DigestError):
            generate_digest.validate_pack(pack)

    def test_script_too_short(self):
        pack = valid_pack()
        pack["script"] = pack["script"][:3]
        with self.assertRaises(generate_digest.DigestError):
            generate_digest.validate_pack(pack)

    def test_script_bad_speaker(self):
        pack = valid_pack()
        pack["script"][0] = {"speaker": "c", "line": "hi"}
        with self.assertRaises(generate_digest.DigestError):
            generate_digest.validate_pack(pack)

    def test_truncates_oversized_fields(self):
        pack = valid_pack()
        pack["title"] = "x" * 200
        pack["description"] = "y" * 400
        out = generate_digest.validate_pack(pack)
        self.assertLessEqual(len(out["title"]), 90)
        self.assertLessEqual(len(out["description"]), 220)


class TemplatedPackTest(unittest.TestCase):
    def _trends(self, with_previous_model=None):
        trends = {
            "date": "2026-11-30",
            "models": [
                {"id": "m/m", "likes": 5, "downloads": 10, "pipeline_tag": "text-generation", "url": "https://huggingface.co/m/m"},
                {"id": "a/b", "likes": 2, "downloads": 30, "pipeline_tag": None, "url": "https://huggingface.co/a/b"},
            ],
            "datasets": [{"id": "d/d", "likes": 2, "url": "https://huggingface.co/datasets/d/d"}],
            "spaces": [{"id": "s/s", "likes": 1, "url": "https://huggingface.co/spaces/s/s"}],
            "papers": [{"id": "2611.1", "title": "P", "upvotes": 3, "authors": ["X"], "url": "https://huggingface.co/papers/2611.1", "summary": ""}],
        }
        return trends

    def test_templated_pack_is_valid(self):
        pack = generate_digest.templated_pack(make_settings(), self._trends())
        validated = generate_digest.validate_pack(pack)
        self.assertIn("post_body", validated)
        self.assertIn("## Trending models", validated["post_body"])
        self.assertIn("[m/m](https://huggingface.co/m/m)", validated["post_body"])
        self.assertIn("text-generation", validated["post_body"])
        self.assertIn("[P](https://huggingface.co/papers/2611.1)", validated["post_body"])
        self.assertTrue(validated["title"].startswith("HF daily trends:"))

    def test_risers_section(self):
        trends = self._trends()
        previous = {
            "models": [
                {"id": "m/m", "likes": 4, "downloads": 8, "url": "u"},
                {"id": "gone/x", "likes": 9, "downloads": 9, "url": "u"},
            ]
        }
        body = generate_digest.templated_pack(make_settings(), trends, previous=previous)["post_body"]
        self.assertIn("## Risers vs yesterday", body)
        self.assertIn("+1 likes", body)
        self.assertIn("+2 downloads", body)
        self.assertNotIn("gone/x", body)

    def test_risers_empty_without_previous(self):
        trends = self._trends()
        self.assertEqual(generate_digest.risers(trends, None), [])
        self.assertEqual(generate_digest.risers(trends, {"models": [{"id": "other/y", "likes": 1, "downloads": 1}]}), [])

    def test_generate_pack_without_key_is_templated(self):
        settings = make_settings()  # no gemini_key
        pack = generate_digest.generate_pack(settings, self._trends())
        self.assertIn("## Trending models", pack["post_body"])

    def test_generate_pack_with_key_uses_llm(self):
        import dataclasses

        settings = dataclasses.replace(make_settings(), gemini_key="g-test")
        trends = self._trends()

        def fake_llm(payload):
            return json.dumps(valid_pack())

        pack = generate_digest.generate_pack(settings, trends, llm_call=fake_llm)
        self.assertEqual(pack["title"], "Llama-4 dominates")

    def test_generate_pack_with_key_but_stub_uses_templated(self):
        import dataclasses

        settings = dataclasses.replace(make_settings(), gemini_key="g-test")
        pack = generate_digest.generate_pack(settings, self._trends(), stub=True)
        self.assertIn("## Trending models", pack["post_body"])

    def test_generate_pack_falls_back_on_llm_failure(self):
        import dataclasses

        settings = dataclasses.replace(make_settings(), gemini_key="g-test")

        def broken_llm(payload):
            raise RuntimeError("simulated provider outage")

        previous = {"models": [{"id": "m/m", "likes": 4, "downloads": 8, "url": "u"}]}
        pack = generate_digest.generate_pack(
            settings, self._trends(), llm_call=broken_llm, previous=previous
        )
        self.assertIn("## Trending models", pack["post_body"])
        self.assertIn("Risers vs yesterday", pack["post_body"])  # templated pack gets the archive context


if __name__ == "__main__":
    unittest.main()
