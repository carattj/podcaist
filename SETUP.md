# SETUP - launching podcaist

This is the golden path for `main`: **a daily post on your GitHub Pages
website**. No paid API, no LLM key, no messaging accounts, no secrets.
Estimated time: ~10 minutes. The podcast-mode upgrade is step 6.

## 1. Edit site/site.config.json (2 min)

- `siteUrl`: your future GitHub Pages URL,
  e.g. `https://YOUR-USERNAME.github.io/podcaist` (no trailing slash).
- `author`, `title`, `tagline`, `description`: taste.
- Leave `"podcast": {"enabled": false}` as it is - that is the switch for
  step 6.

## 2. Push the repo to GitHub (3 min)

```bash
git remote add origin git@github.com:YOUR-USERNAME/podcaist.git   # skip if already set
git push -u origin main
```

If the remote already holds an earlier history (you pushed before the local
history was rewritten), force-push instead:

```bash
git push --force -u origin main
```

Keep the repo **public**: free Actions minutes, free GitHub Pages. `main` must
stay the default branch - GitHub only runs scheduled workflows on the default
branch.

## 3. No secrets needed

The daily run is keyless and account-free: the post is written
deterministically from the HF API data. If a run ever fails, GitHub emails
you automatically - that is your only "notification", and it is built in.

**Optional, free:** add a `GEMINI_API_KEY` secret (create one at
https://aistudio.google.com/apikey - AI Studio keys come with a free tier)
and the daily digest is written by Gemini instead of the templated text:
same posts, livelier writing, zero cost. `ANTHROPIC_API_KEY` works the same
way (Gemini wins if both are set).

## 4. Enable GitHub Pages (1 min)

Repo → Settings → Pages → Source: **GitHub Actions**.

Trigger the first run: Actions tab → **daily** → **Run workflow** → branch
`main`. Verify the site, the post and `blog.xml` at your URL.

How triggers work: the cron (Mon-Fri ~07:30 UTC) and "Run workflow" both run
the full chain - generate post → commit → deploy. A plain push to `main` only
builds and deploys existing content (no new post). Re-runs on the same day
are safe: generation is idempotent.

## 5. Verify a real weekday run

Next Mon-Fri ~07:30 UTC the workflow runs by itself. Check the Actions
summary: post generated → site deployed. Your website has a new post - that
is the whole pipeline.

## 6. Upgrading to podcast mode (any time, no code changes)

Posts-only is the default. To have a daily two-host podcast episode on your
site (audio player on the post page, dated episode art, `podcast.xml` served
by your site):

1. **Pick the voices** first: Actions tab → **demo-audio** → Run workflow -
   `edge` engine renders three voice pairs, `gemini` engine renders the
   site's Gemini voices (set `GEMINI_API_KEY` first), both into one
   downloadable artifact to compare back-to-back (or `uv run podcaist
   demo-audio --engine ...` locally from a connected machine). Put the
   winners in `site/site.config.json` - `hosts` voices for edge, or set
   `"tts": {"engine": "gemini", "gemini_voice_a": ..., "gemini_voice_b": ...}`
   for Gemini TTS (one multi-speaker call renders the whole conversation).
2. In `site/site.config.json`, set `"podcast": {"enabled": true}` (title,
   category and owner email under `podcast` feed the site's own RSS file).
3. Optional: add the `GEMINI_API_KEY` secret to have Gemini write the
   digest and dialogue instead of the templated one (free tier; see step 3).
4. Push. The next weekday run produces a post with playable episode audio,
   per-episode dated cover art and `podcast.xml` (for any RSS reader).
   Directory-style distribution (Spotify, Apple Podcasts, ...) is possible
   later if you ever want it - the feed is already valid for it - but nothing
   in this project submits anywhere.

## Optional (any mode)

- **Custom domain**: Settings → Pages → Custom domain; four `A` records
  (`185.199.108-111.153`) for an apex domain or one `CNAME` to
  `YOUR-USERNAME.github.io` for a subdomain, then update `siteUrl` in
  `site/site.config.json` (feeds and links all derive from it).
- **Cadence**: edit the cron in `.github/workflows/daily.yml`
  (e.g. `30 7 * * *` for 7 days/week).
- **LLM model** (podcast or Claude mode): set `PODCAIST_CLAUDE_MODEL` to
  switch the digest writer.
