# podcaist

A fully autonomous weekday podcast about what is trending on Hugging Face:
models, datasets, Spaces and Daily Papers - published **only on your own
GitHub Pages website** as a daily post with a two-host Gemini TTS episode
(Kore and Puck), dated cover art and RSS feeds.

**Ready for execution:** the only two things you provide are your Pages URL
(`siteUrl` in `site/site.config.json`) and a free `GEMINI_API_KEY`
([aistudio.google.com/apikey](https://aistudio.google.com/apikey)) - Gemini
writes the daily digest and dialogue. No key? The run degrades gracefully to
a deterministic templated digest; nothing else in the pipeline changes.

```
cron (Mon-Fri 07:30 UTC)            GitHub Actions
  └─ pipeline/ (Python)
       fetch HF trends ─► fetch top READMEs ─► Gemini digest ─►
       post + episode + feeds ─► commit
  └─ site/ (Astro) build ─► GitHub Pages
```

## Modes

| `GEMINI_API_KEY` | Result |
| --- | --- |
| set | **Default:** Gemini-written post + Kore/Puck episode every weekday |
| unset | Deterministic templated post + loud TTS error (no episode) |
| Gemini digest fails | Warning + templated fallback - the day still publishes |
| Gemini TTS fails | Warning + post publishes without the episode |

The TTS model and voice names live in `site.config.json` (`tts.gemini_model`
and `hosts.*.voice`). The digest chain is `gemini-3.8-flash` with an automatic
`gemini-3.5-flash-lite` fallback on 503/429 overload (`digest.*` in
`site.config.json`, env-overridable).

The digest is a two-step investigation: the pipeline fetches the READMEs of
the day's top models, datasets and Spaces (`investigate.py`), then feeds them
plus the paper abstracts to the digest model as source material - so the
episode talks about what the repos actually say, not just trend stats.

## Repository layout

| Path | Purpose |
| --- | --- |
| `pipeline/src/podcaist/` | Python pipeline (fetch, digest, TTS, covers, feeds, demo, CLI) |
| `pipeline/data/` | Committed daily archives: `trends-*.json`, `pack-*.json` |
| `site/` | Astro blog (posts in `src/content/posts/`, audio in `public/audio/`) |
| `site/public/episodes/`, `site/public/audio/` | Episode art/audio (podcast mode) |
| `site/site.config.json` | Single source of identity: site URL, title, hosts, podcast flag |
| `.github/workflows/daily.yml` | Cron + dispatch + push: generate → deploy |
| `.github/workflows/demo-audio.yml` | Manual voice-audition runs (artifact download) |
| `scripts/make_cover.py` | Regenerates the show cover art (stdlib only) |

## CLI

```bash
uv sync                          # install (pipeline)
uv run podcaist generate         # full daily run (fetch → digest → feeds)
uv run podcaist generate --dry-run   # offline stub run (fixture data)
uv run podcaist rss              # rebuild blog.xml (and podcast.xml if enabled)
uv run podcaist demo-audio       # voice audition: script → mp3 (no site, no cron)
```

## Local development

```bash
# pipeline tests (no install needed)
cd pipeline && PYTHONPATH=src python -m unittest discover -s tests
# or, with the dev group installed:
cd pipeline && uv run pytest

# site
cd site && npm install && npm run dev   # → http://localhost:4321/podcaist
```

Note: `site/package-lock.json` must only contain `registry.npmjs.org` URLs.
On a machine whose npm registry is a private mirror, `npm install` rewrites
the lockfile's `resolved` URLs to that mirror - do not commit that state
(the deploy workflow has a guard that fails fast with an explanatory error).

## Testing the voices (demo-audio)

Audition the two-host TTS pipeline without enabling the podcast and without
touching the site:

```bash
uv run podcaist demo-audio                                  # bundled sample, configured voices
uv run podcaist demo-audio --script myscript.txt            # your own script
uv run podcaist demo-audio --voice-a Kore --voice-b Puck    # try other Gemini voices
```

Script format - each line is `A: ...` or `B: ...` (host names also work;
unprefixed lines continue the previous turn, so wrapped chatbot output pastes
cleanly; a JSON array of `{"speaker", "line"}` objects is also accepted). To
have any chatbot produce it, ask:

> Write a short two-host podcast dialogue about TOPIC, 10-16 lines, 1-2
> sentences per line, alternating hosts. Format every line exactly as
> "A: ..." or "B: ...". No stage directions, no emojis, no sound effects.

Or use the **demo-audio** workflow (Actions tab → demo-audio → Run workflow):
paste a script (or leave empty for the bundled one), optionally override the
voice names, and it renders a Gemini multi-speaker episode into a
downloadable artifact. Note: TTS needs internet access to Google, so run
this from a connected machine or the GitHub runner; the `--stub` flag only
checks the plumbing offline.

## Environment variables

| Variable | Used by | Required |
| --- | --- | --- |
| `GEMINI_API_KEY` | Gemini digest (falls back to templated without it) | **yes - the only key** |
| `PODCAIST_GEMINI_MODEL` | digest model | no (default `gemini-3.8-flash`) |
| `PODCAIST_GEMINI_FALLBACK` | digest fallback on 503/429 | no (default `gemini-3.5-flash-lite`) |
| `PODCAIST_ROOT` | local test rigs | no |

## Design notes

- **No SDK dependencies, zero runtime dependencies** - the pipeline talks
  plain JSON/HTTP (stdlib `urllib`) and shells out to system ffmpeg.
- **Deterministic artifacts** - front matter and feeds are composed in Python,
  never by the LLM; the LLM (when configured) provides content only, validated
  against a schema. The templated digest adds a "Risers vs yesterday" section
  computed from the committed archives.
- **Site-only publishing** - everything the pipeline produces (posts, feeds,
  audio, episode art) is served by your own GitHub Pages site; no external
  platform integration exists in the codebase.
- **Fail loudly** - generation failures fail the job; GitHub emails you.
- **Idempotent** - re-running `generate` for the same date is a no-op.
- **Archive** - every run commits a snapshot of HF trends, building a unique
  time-series dataset of what trended when.

See `SETUP.md` for the launch checklist and the podcast-mode upgrade path.
