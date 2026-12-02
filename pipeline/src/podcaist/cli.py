"""Command line orchestration for the podcaist pipeline.

Commands:
  generate   [--date YYYY-MM-DD] [--dry-run]   run the full daily pipeline
  rss                                          regenerate feeds from repo state
  demo-audio [--script F] [--voice-a/--voice-b]  synthesize a script for voice auditioning
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from . import config, cover_art, fetch_trends, generate_digest, podcast_rss, site_posts, synthesize_audio
from .config import Settings


def _emit_github_output(**values: Any) -> None:
    out = os.environ.get("GITHUB_OUTPUT")
    if not out:
        return
    with open(out, "a", encoding="utf-8") as f:
        for key, value in values.items():
            f.write(f"{key}={value}\n")


def _parse_date(value: str | None) -> date:
    if not value:
        return datetime.now(timezone.utc).date()
    return date.fromisoformat(value)


def _load_previous_trends(settings: Settings, day: date) -> dict[str, Any] | None:
    """Load the most recent committed trends archive before ``day`` (risers)."""
    import re

    best: tuple[str, str] | None = None
    for f in settings.paths.data.glob("trends-*.json"):
        m = re.fullmatch(r"trends-(\d{4}-\d{2}-\d{2})\.json", f.name)
        if m and m.group(1) < day.isoformat():
            if best is None or m.group(1) > best[0]:
                best = (m.group(1), str(f))
    if not best:
        return None
    try:
        return json.loads(Path(best[1]).read_text(encoding="utf-8"))
    except Exception:
        return None


def _fallback_trends(day: date) -> dict[str, Any]:
    """Offline dry-run source: committed test fixtures, else synthetic data."""
    fixtures = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
    names = {
        "models": "hf_models.json",
        "datasets": "hf_datasets.json",
        "spaces": "hf_spaces.json",
        "papers": "hf_papers.json",
    }
    parsers = {
        "models": fetch_trends.parse_models,
        "datasets": fetch_trends.parse_datasets,
        "spaces": fetch_trends.parse_spaces,
        "papers": fetch_trends.parse_papers,
    }
    trends: dict[str, Any] = {
        "date": day.isoformat(),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    for key, filename in names.items():
        fixture = fixtures / filename
        if fixture.exists():
            raw = json.loads(fixture.read_text(encoding="utf-8"))
            items = parsers[key](raw)
        else:
            items = []
        trends[key] = items
    if not any((trends["models"], trends["datasets"], trends["spaces"], trends["papers"])):
        trends["models"] = fetch_trends.parse_models(
            [{"id": "example/tiny-model", "likes": 12, "downloads": 340, "trendingScore": 9, "tags": []}]
        )
        trends["papers"] = fetch_trends.parse_papers(
            [{"paper": {"id": "2611.00001", "title": "A Stub Paper", "upvotes": 5, "authors": [], "summary": "Stub."}}]
        )
    return trends


def cmd_generate(settings: Settings, args: argparse.Namespace) -> int:
    day = _parse_date(args.date)
    date_str = day.isoformat()

    if site_posts.find_post(settings, date_str):
        print(f"post for {date_str} already exists - nothing to do")
        _emit_github_output(episode="")
        return 0

    if args.dry_run:
        try:
            trends = fetch_trends.fetch_trends(settings, day=day)
        except Exception as e:  # offline: fall back to fixtures
            print(f"dry-run: HF fetch failed ({type(e).__name__}); using fixture/synthetic data")
            trends = _fallback_trends(day)
    else:
        trends = fetch_trends.fetch_trends(settings, day=day)

    print(f"trends fetched: {len(trends['models'])} models, {len(trends['datasets'])} datasets, "
          f"{len(trends['spaces'])} spaces, {len(trends['papers'])} papers")

    cards: dict[str, str] = {}
    if not args.dry_run and settings.gemini_key:
        from . import investigate

        try:
            cards, _skipped = investigate.fetch_cards(settings, trends)
        except Exception as e:
            print(f"warning: investigation fetch failed ({type(e).__name__}: {e}); continuing without source pages")
    trends["cards"] = cards

    previous = _load_previous_trends(settings, day)
    pack = generate_digest.generate_pack(settings, trends, stub=args.dry_run, previous=previous, cards=cards)
    provider = generate_digest.resolve_provider(settings) if not args.dry_run else "templated"
    print(f"digest: {provider}")

    settings.paths.ensure()
    (settings.paths.data / f"trends-{date_str}.json").write_text(
        json.dumps(trends, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (settings.paths.data / f"pack-{date_str}.json").write_text(
        json.dumps(
            {
                "date": date_str,
                "title": pack["title"],
                "description": pack["description"],
                "post_url_slug": None,  # filled below
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    audio_path = settings.paths.audio / f"{date_str}.mp3"
    episode_ok = settings.podcast_enabled
    if settings.podcast_enabled:
        try:
            audio_meta = synthesize_audio.synthesize_episode(
                settings,
                date_str=date_str,
                script=pack["script"],
                out_path=audio_path,
                title=pack["title"],
                stub=args.dry_run,
            )
            print(f"audio: {audio_path.name} ({audio_meta['bytes'] / 1e6:.1f} MB, {audio_meta['duration']:.0f}s)")

            art_path = settings.paths.public / "episodes" / f"{date_str}.png"
            cover_art.render_episode_cover(date_str, art_path)
            print(f"episode art: {art_path.relative_to(settings.paths.root)}")
        except Exception as e:  # noqa: BLE001 - TTS failure degrades, not dies
            episode_ok = False
            print(f"warning: episode synthesis failed ({type(e).__name__}: {e}); publishing the post without the episode")
            audio_path.unlink(missing_ok=True)
            (settings.paths.public / "episodes" / f"{date_str}.png").unlink(missing_ok=True)

    post_path = site_posts.write_post(settings, date_str, pack, with_audio=episode_ok)

    pack_file = settings.paths.data / f"pack-{date_str}.json"
    pack_data = json.loads(pack_file.read_text(encoding="utf-8"))
    pack_data["post_url_slug"] = post_path.stem
    pack_file.write_text(json.dumps(pack_data, indent=2, ensure_ascii=False), encoding="utf-8")

    podcast, blog, n = podcast_rss.write_feeds(settings)
    feeds = blog.name if podcast is None else f"{podcast.name}, {blog.name}"
    print(f"feeds: {feeds} ({n} posts)")
    print(f"post: {post_path.relative_to(settings.paths.root)}")

    _emit_github_output(episode=date_str, slug=post_path.stem, title=pack["title"])
    return 0


def cmd_rss(settings: Settings, args: argparse.Namespace) -> int:
    podcast, blog, n = podcast_rss.write_feeds(settings)
    feeds = blog.name if podcast is None else f"{podcast.name}, {blog.name}"
    print(f"feeds regenerated: {feeds} ({n} posts)")
    return 0


def cmd_demo_audio(settings: Settings, args: argparse.Namespace) -> int:
    from . import demo_audio

    if args.script and args.script != "-":
        script_path = Path(args.script)
        if not script_path.exists():
            print(f"script not found: {script_path}", file=sys.stderr)
            return 1
        text = script_path.read_text(encoding="utf-8")
    elif args.script == "-":
        text = sys.stdin.read()
    else:
        script_path = settings.paths.root / "pipeline" / "demo_script.txt"
        if not script_path.exists():
            print(f"default script not found: {script_path}", file=sys.stderr)
            return 1
        text = script_path.read_text(encoding="utf-8")

    try:
        script = demo_audio.parse_script(text, {"a": settings.host_a, "b": settings.host_b})
    except demo_audio.DemoScriptError as e:
        print(f"script error: {e}", file=sys.stderr)
        return 1

    out_path = Path(args.out) if args.out else settings.paths.root / "pipeline" / "tmp" / "demo.mp3"
    meta = demo_audio.render_demo(
        settings,
        script,
        out_path,
        voice_a=args.voice_a,
        voice_b=args.voice_b,
        stub=args.stub,
    )
    print(f"script: {len(script)} turns | voices: {meta['voice_a']} + {meta['voice_b']}")
    print(f"audio: {out_path} ({meta['bytes'] / 1e6:.2f} MB, {meta['duration']:.0f}s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="podcaist", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_gen = sub.add_parser("generate", help="run the full daily pipeline")
    p_gen.add_argument("--date", help="override date (YYYY-MM-DD)")
    p_gen.add_argument("--dry-run", action="store_true", help="stub LLM/TTS, offline safe")

    p_rss = sub.add_parser("rss", help="regenerate blog.xml (and podcast.xml if enabled)")
    p_rss.add_argument("--date", help="ignored, for symmetry")

    p_demo = sub.add_parser("demo-audio", help="synthesize a dialogue script (voice audition)")
    p_demo.add_argument("--script", help="script file ('-' for stdin; default: pipeline/demo_script.txt)")
    p_demo.add_argument("--out", help="output mp3 path (default: pipeline/tmp/demo.mp3)")
    p_demo.add_argument("--voice-a", help="override host A Gemini voice name (e.g. Kore)")
    p_demo.add_argument("--voice-b", help="override host B Gemini voice name (e.g. Puck)")
    p_demo.add_argument("--stub", action="store_true", help="silence instead of TTS (offline safe)")

    args = parser.parse_args(argv)
    settings = config.load()

    handlers = {
        "generate": cmd_generate,
        "rss": cmd_rss,
        "demo-audio": cmd_demo_audio,
    }
    try:
        return handlers[args.command](settings, args)
    except config.ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
