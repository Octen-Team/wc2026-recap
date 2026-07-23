"""Stage 5 — render the magazine HTML + demo dashboard.

The dashboard header is the wow-line: prompt tokens, source count, conflicts
adjudicated, and per-image "visual evidence" from K3's vision audit.
NOTE: the frontend styling here is a functional placeholder — final demo UI
should be built with the octen-design skill (topic=design refs) per repo docs.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path


def build_source_index(out_dir: Path) -> dict:
    """Rebuild the [n] -> source url map exactly as synthesize numbered it
    (same iteration order over corpus.json)."""
    corpus = json.loads((out_dir / "corpus.json").read_text())
    idx, n = {}, 0
    for pages in corpus.values():
        for p in pages:
            n += 1
            idx[n] = {"url": p["url"], "title": p.get("title") or ""}
    return idx


def _md(text: str, cites: dict | None = None) -> str:
    t = html.escape(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"^### (.+)$", r"<h3>\1</h3>", t, flags=re.M)

    def _cite(m):
        n = int(m.group(1))
        src = (cites or {}).get(n)
        if not src:  # out-of-range marker: keep plain, never a dead link
            return f"<sup class='cite'>[{n}]</sup>"
        return (f"<sup class='cite'><a href='{html.escape(src['url'])}' target='_blank' "
                f"title='{html.escape(src['title'][:110])}'>[{n}]</a></sup>")

    t = re.sub(r"\[(\d+)\]", _cite, t)
    return "".join(f"<p>{p}</p>" for p in t.split("\n\n") if p.strip())


def render(out_dir: Path, lang: str = "zh", text_only: bool = False) -> Path:
    suffix = "_en" if lang == "en" else ""
    report = json.loads((out_dir / f"report{suffix}.json").read_text())
    img_file = out_dir / f"images{suffix}.json"
    if not img_file.exists():
        img_file = out_dir / "images.json"
    images = ({} if text_only else
              (json.loads(img_file.read_text()) if img_file.exists() else {}))
    meta = report.get("_meta", {})
    conflicts = report.get("conflicts", [])
    cites = build_source_index(out_dir)
    if lang == "en":
        title = "2026 FIFA World Cup — The Complete Recap"
        dash_src = f"📚 {meta.get('n_sources','?')} full-text sources"
        dash_ctx = f"🧠 context ≈ {meta.get('prompt_tokens_approx',0):,} tokens · zero compression"
        dash_adj = f"⚖️ {len(conflicts)} source conflicts adjudicated"
        dash_who = "Model: Kimi K3 (1M ctx) · Search: Octen /search /extract only"
        conflicts_h2 = "Source Conflict Adjudications"
        src_word = "source"
        brand = "KIMI·K3 × Octen <span style='color:#888'>Text Search</span>"
    else:
        title = "2026 美加墨世界杯全回顾"
        dash_src = f"📚 {meta.get('n_sources','?')} 个来源全文"
        dash_ctx = f"🧠 上下文 ≈ {meta.get('prompt_tokens_approx',0):,} tokens · 0 次压缩"
        dash_adj = f"⚖️ {len(conflicts)} 处来源冲突已裁决"
        dash_who = "模型：Kimi K3 (1M ctx) · 检索：仅 Octen /search /extract 文本搜索"
        conflicts_h2 = "来源冲突裁决记录"
        src_word = "来源"
        brand = "KIMI·K3 × Octen <span style='color:#888'>文本搜索</span>"

    secs_html = []
    for sec in report.get("sections", []):
        imgs = "".join(
            f"<figure><img src='{html.escape(p['thumbnail'])}' loading='lazy'>"
            f"<figcaption>{html.escape(p['caption'])} "
            f"<a href='{html.escape(str(p['source_page']))}'>{src_word}</a><br>"
            f"<span class='evidence'>👁 {html.escape(p.get('visual_evidence',''))}</span>"
            f"</figcaption></figure>"
            for p in images.get(sec["id"], [])
        )
        quote = sec.get("pull_quote")
        secs_html.append(
            f"<section id='{sec['id']}'><h2>{html.escape(sec['title'])}</h2>"
            + (f"<blockquote>{html.escape(quote)}</blockquote>" if quote else "")
            + imgs + _md(sec.get("body_md", ""), cites) + "</section>"
        )

    conflicts_html = "".join(
        f"<li><b>事实对账：</b>{html.escape(json.dumps(c, ensure_ascii=False))}</li>"
        for c in conflicts
    )
    dash = (f"<div class='dash'><span>{dash_src}</span><span>{dash_ctx}</span>"
            f"<span>{dash_adj}</span><span>{dash_who}</span></div>")

    page = f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
 body{{font-family:'Noto Serif SC',Georgia,serif;max-width:840px;margin:0 auto;
      padding:2rem 1.2rem;line-height:1.9;color:#1a1a1a}}
 .dash{{display:flex;flex-wrap:wrap;gap:.6rem 1.4rem;font-family:ui-monospace,monospace;
       font-size:.8rem;background:#0b1220;color:#7dd3fc;padding:.9rem 1.1rem;
       border-radius:10px;margin:1rem 0 2rem}}
 h1{{font-size:2.2rem;line-height:1.3}} h2{{margin-top:3rem;border-bottom:2px solid #e11d48;
    padding-bottom:.3rem}} blockquote{{border-left:4px solid #e11d48;margin:1rem 0;
    padding:.4rem 1rem;font-style:italic;background:#fafafa}}
 figure{{margin:1rem 0}} img{{max-width:100%;border-radius:8px}}
 figcaption{{font-size:.8rem;color:#555}} .evidence{{color:#0369a1}}
 .cite{{color:#e11d48;font-size:.7em}} .cite a{{color:inherit;text-decoration:none}}
 .cite a:hover{{text-decoration:underline}} .conflicts{{background:#fff7ed;border-radius:8px;
    padding:1rem 1.4rem;font-size:.85rem}}
</style></head><body>
<div style="font-family:ui-monospace,monospace;font-size:.78rem;font-weight:700;
  margin-bottom:1.6rem;letter-spacing:.05em">{brand}</div>
<h1>{title}</h1>{dash}
{''.join(secs_html)}
</body></html>"""

    out = out_dir / "recap_text.html"  # canonical name regardless of lang
    out.write_text(page)
    print(f"rendered -> {out}")
    return out
