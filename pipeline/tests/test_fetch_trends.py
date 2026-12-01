import unittest

from podcaist import fetch_trends
from podcaist.config import Settings, Paths
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name):
    import json

    return json.loads((FIXTURES / name).read_text())


def make_settings():
    return Settings(
        site_url="https://example.github.io/podcaist",
        title="Podcaist",
        tagline="",
        author="Tester",
        description="desc",
        language="en-us",
        podcast_title="Podcaist",
        podcast_category="Technology",
        podcast_explicit=False,
        podcast_owner_email="t@example.com",
        hosts={"a": {"name": "Aria", "voice": "v-a"}, "b": {"name": "Miles", "voice": "v-b"}},
        paths=Paths(root=Path("."), site=Path("."), posts=Path("posts"),
                    audio=Path("audio"), public=Path("public"), data=Path("data")),
    )


class ParseModelsTest(unittest.TestCase):
    def test_normalizes_fields(self):
        models = fetch_trends.parse_models(load_fixture("hf_models.json"))
        self.assertEqual(len(models), 3)
        self.assertEqual(models[0]["id"], "meta-llama/Llama-4-13B-Instruct")
        self.assertEqual(models[0]["likes"], 4321)
        self.assertEqual(models[0]["downloads"], 1250000)
        self.assertEqual(models[0]["url"], "https://huggingface.co/meta-llama/Llama-4-13B-Instruct")
        self.assertEqual(models[1]["downloads"], 880000)  # downloadsAllTime fallback
        self.assertEqual(models[2]["pipeline_tag"], "text-to-image")

    def test_skips_entries_without_id(self):
        models = fetch_trends.parse_models([{"likes": 3}, {"id": "a/b", "likes": 1}])
        self.assertEqual([m["id"] for m in models], ["a/b"])

    def test_lenient_numbers(self):
        models = fetch_trends.parse_models([{"id": "x", "likes": "12", "downloads": None, "tags": []}])
        self.assertEqual(models[0]["likes"], 12)
        self.assertEqual(models[0]["downloads"], 0)


class ParseDatasetsTest(unittest.TestCase):
    def test_urls_and_fields(self):
        datasets = fetch_trends.parse_datasets(load_fixture("hf_datasets.json"))
        self.assertEqual(len(datasets), 2)
        self.assertEqual(datasets[0]["url"], "https://huggingface.co/datasets/openai/gsm-pro")
        self.assertEqual(datasets[1]["downloads"], 123000)


class ParseSpacesTest(unittest.TestCase):
    def test_urls_and_sdk(self):
        spaces = fetch_trends.parse_spaces(load_fixture("hf_spaces.json"))
        self.assertEqual(spaces[0]["sdk"], "gradio")
        self.assertEqual(spaces[1]["url"], "https://huggingface.co/spaces/videogen-lab/instant-cut")


class ParsePapersTest(unittest.TestCase):
    def test_nested_paper_fields(self):
        papers = fetch_trends.parse_papers(load_fixture("hf_papers.json"))
        self.assertEqual(len(papers), 2)
        self.assertEqual(papers[0]["id"], "2611.01234")
        self.assertEqual(papers[0]["upvotes"], 42)
        self.assertEqual(papers[0]["url"], "https://huggingface.co/papers/2611.01234")
        self.assertEqual(papers[0]["authors"], ["Ada Lovelace", "Grace Hopper"])
        # upvotes nested inside paper only
        self.assertEqual(papers[1]["upvotes"], 17)

    def test_paper_upvote_sorting_helper(self):
        papers = fetch_trends.parse_papers(
            [
                {"paper": {"id": "2", "title": "B", "upvotes": 1}},
                {"paper": {"id": "1", "title": "A", "upvotes": 9}},
            ]
        )
        papers.sort(key=lambda p: p["upvotes"], reverse=True)
        self.assertEqual(papers[0]["id"], "1")


if __name__ == "__main__":
    unittest.main()
