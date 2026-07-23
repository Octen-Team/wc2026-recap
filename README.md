# WC2026 Recap — Million-Token Deep Search Demo

When the model is strong enough (Kimi K3: 1M context, native vision), **broad
search + full-text ingestion beats narrow search + compression/reranking**.
This framework demonstrates that by generating a complete magazine recap of the
2026 FIFA World Cup (all 104 matches) — retrieval by **Octen**, intelligence by
**Kimi K3**.

Every run produces two pages; the comparison is the argument:

| Output | What it is |
|---|---|
| `out/recap_text.html` | Text-search-only edition — Octen `/search` + `/extract` only, no media (the control) |
| `out/recap_full.html` | Full-stack edition — text + multimodal + design search; a single self-contained HTML (~8–10 MB) with a "Making of" visualization at the bottom; share as one file, opens offline |

## Example output

A real run is committed under `examples/` — open either file in a browser (works
offline, no server):

- `examples/recap_full.html` — full multimodal + design edition
- `examples/recap_text.html` — text-only control (the comparison is the argument)

> Media note: photos in `recap_full.html` were retrieved from third-party news
> sources and inlined for the demo; each is captioned with its source. They remain
> the property of their respective owners and are included here for illustration
> only. The MIT license covers this project's **code**, not the embedded media.

## Quick start

```bash
pip install -r requirements.txt

export OCTEN_API_KEY=...      # https://octen.ai  (search / extract / image / video)
export OPENROUTER_API_KEY=... # https://openrouter.ai  (kimi-k3, 1M ctx, $3/$15 per Mtok)
```

Generate from scratch (~30 min — dominated by two 1M-context K3 generations;
roughly $8–10 in K3 tokens + Octen credits):

```bash
python -m wcrecap.cli all
```

Re-render the reports from existing artifacts (seconds, no API keys, no cost):

```bash
python -m wcrecap.cli report
```

Smoke-test the whole pipeline without keys or network:

```bash
python -m wcrecap.cli all --dry-run
```

If keys are missing, the CLI prints where to get them and the exact `export`
commands to run.

## What a run does

```
spine ∥ collect                     (parallel)
  spine    Octen /extract on reference pages -> K3 structures all 104 matches
           into ground truth (groups, knockouts, awards) — the anti-hallucination anchor
  collect  ~45 editorial queries fan out (8 threads) -> /search + /extract full text
           no triage, no chunking, no embeddings; packed to a ~700K-token budget
synth      ONE K3 call: spine + full corpus (~340K tokens) -> magazine JSON with
           [n] citations; source conflicts adjudicated against the spine
images ∥ videos                     (parallel)
  images   K3-written briefs drive /image-search -> K3 native vision inspects every
           candidate (kit, number, scene, authenticity) -> captions + visual evidence
  videos   /video-search highlight clips -> K3 metadata audit
render     recap_text.html + recap_full.html
```

## Built-in quality gates

Applied automatically on every run — no post-processing needed:

- **Freshness wall** — media published before kickoff (2026-06-11) is excluded at
  the API layer (`start_time`), filtered again by publish date, and K3-audited
  (old World Cups, club content, game simulations, previews all rejected).
- **Sharpness guarantee** — originals must download as real images ≥700px wide
  (PIL-validated; hotlink HTML fakes rejected). Failing picks are upgraded via
  image-by-image search for a larger copy of the same photo.
- **Self-contained output** — all media is downloaded, validated and base64-inlined,
  so `recap_full.html` survives hotlink blocks, expiring CDN tokens and offline use.
- **Clickable citations** — every `[n]` links to its source article; numbering is
  rebuilt exactly from the corpus, out-of-range markers never become dead links.

## Stage reference

```
python -m wcrecap.cli <stage> [--dry-run] [--lang zh]   # English by default
```

| Stage | Purpose |
|---|---|
| `all` | full pipeline -> both reports (overwrites `out/` artifacts) |
| `report` | re-render both reports from existing artifacts (no API calls) |
| `spine` / `collect` / `synth` / `images` / `videos` | run one pipeline stage |
| `render` / `render2` | render the text / full edition only |
| `render3` / `refine3` | K3 writes the whole page itself / fixes it from screenshots of its own render (demo material) |
| `process` | standalone "Making of" page (also embedded in `recap_full.html`) |
| `translate` | translate an existing report (default pipeline generates English natively) |

Notes: `out/assets/` is a build cache — distribution needs only the HTML file.
`all` overwrites previous artifacts in `out/`; copy anything you want to keep.
