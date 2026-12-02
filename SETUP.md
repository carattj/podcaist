# SETUP - launching podcaist

The project is pre-configured for execution. You provide exactly two
things, then push. Time: ~5 minutes.

## 1. Your site URL (2 min)

Edit `site/site.config.json` - the only field you must change:

```jsonc
"siteUrl": "https://YOUR-USERNAME.github.io/podcaist"   // <- your username, no trailing slash
```

Everything else in the file is already set: podcast on, hosts Kore + Puck
(Gemini TTS voices), feed metadata, titles.

## 2. Your Gemini API key (2 min)

1. Create a free key at https://aistudio.google.com/apikey (Google AI
   Studio keys come with a free tier; the daily digest is one small call).
2. Repo → Settings → Secrets and variables → Actions → New repository secret:
   - Name: `GEMINI_API_KEY`, value: your key.

Without the key the pipeline still runs (templated writing); with it,
Gemini writes the daily digest and dialogue.

**Smoke test (recommended before the cron fires):** Actions tab →
**demo-audio** → Run workflow - it makes the exact Gemini TTS call the
daily pipeline makes and uploads the mp3. If the model id
(`tts.gemini_model`) or voice names (`hosts.*.voice`) are rejected, fix
them in `site.config.json` - they are pure config.

## 3. Push and enable Pages (1 min + 1 click)

```bash
git remote add origin git@github.com:YOUR-USERNAME/podcaist.git   # skip if already set
git push -u origin main
```

Repo → Settings → Pages → Source: **GitHub Actions**. Keep the repo public
(free Actions + Pages); `main` must stay the default branch (GitHub only
runs scheduled workflows there).

Then trigger the first run: Actions tab → **daily** → **Run workflow** →
`main`. In ~3-5 minutes your site has: the day's post, a playable Kore &
Puck episode, dated cover art, `podcast.xml` and `blog.xml`.

## 4. Verify the weekday cron

From then on, every Mon-Fri ~07:30 UTC the workflow runs itself: fetch HF
trends → Gemini digest → episode → post → deploy. If anything fails,
GitHub emails you automatically. Same-day re-runs are safe (idempotent).
Resilience: a failing Gemini digest call falls back to the templated text,
and a failing TTS call publishes the post without the episode (with a
warning) - a day is never lost to a hiccup.

## Optional, any time

- **Audition other Gemini voices**: Actions → **demo-audio** → Run workflow
  with `voice_a`/`voice_b` inputs; put winners in `site.config.json`
  (`hosts.*.voice`) and adjust `tts.gemini_model` if needed.
- **Custom domain**: Settings → Pages → Custom domain; four `A` records
  (`185.199.108-111.153`) for an apex domain or one `CNAME` to
  `YOUR-USERNAME.github.io` for a subdomain, then update `siteUrl`.
- **Cadence**: edit the cron in `.github/workflows/daily.yml`
  (e.g. `30 7 * * *` for 7 days/week).
- **Digest model**: set `PODCAIST_GEMINI_MODEL` (default `gemini-3.8-flash`);
  on 503/429 overload it retries with `PODCAIST_GEMINI_FALLBACK`
  (default `gemini-3.5-flash-lite`). Both also settable in `site.config.json`
  under `"digest"`.
- **Podcast RSS**: `podcast.xml` is served by your site for any RSS reader;
  submitting to directories (Spotify/Apple) is possible later - the feed is
  already valid for it - but nothing in this project submits anywhere.
