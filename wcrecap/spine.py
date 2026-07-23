"""Stage 1 — build the fixture spine (ground truth for 104 matches).

The spine is the anti-hallucination anchor: canonical scores, scorers, dates,
venues extracted from reference pages (Wikipedia tournament page + per-stage
pages). K3 is later instructed that every score/fact in the narrative MUST
agree with the spine; conflicting web sources get adjudicated against it and
flagged in footnotes (e.g. the Cape Verde vs Uruguay 0-0 / 2-2 discrepancy
found in Chinese-language coverage).
"""
from __future__ import annotations

import json
from pathlib import Path

from .clients import KimiClient, OctenClient, approx_tokens, strip_md_links

SPINE_SOURCES = [
    "https://en.wikipedia.org/wiki/2026_FIFA_World_Cup",
    "https://en.wikipedia.org/wiki/2026_FIFA_World_Cup_group_stage",
    "https://en.wikipedia.org/wiki/2026_FIFA_World_Cup_knockout_stage",
    "https://en.wikipedia.org/wiki/2026_FIFA_World_Cup_final",
    "https://zh.wikipedia.org/wiki/2026年國際足協世界盃",
]

SPINE_PROMPT = """你是数据整理器。下面是 2026 世界杯的权威页面全文。
请输出一个 JSON 对象，包含：
- "groups": {{组名: [{{team, w, d, l, gf, ga, pts, rank}}]}}（A-L 十二组）
- "matches": [{{stage, date, home, away, score, scorers, venue, notes}}]（全部104场；
  淘汰赛注明 aet/pens；notes 记录特殊事实如"常规时间0射正"）
- "awards": {{golden_ball, golden_boot, golden_glove, young_player, top_scorer_goals}}
只输出 JSON，不要任何解释或 markdown 代码块。以页面事实为准，缺失字段用 null。
"""


def build_spine(octen: OctenClient, kimi: KimiClient, out_dir: Path) -> dict:
    docs = []
    for url in SPINE_SOURCES:
        page = octen.extract(url)
        text = strip_md_links(page.get("text") or "")
        docs.append(f"<source url='{url}'>\n{text}\n</source>")
        from urllib.parse import quote
        print(f"  spine <- {quote(url, safe=':/')}  (~{approx_tokens(text):,} tok)")

    corpus = "\n\n".join(docs)
    print(f"  spine corpus ≈ {approx_tokens(corpus):,} tok")
    raw = kimi.chat(
        [{"role": "system", "content": SPINE_PROMPT},
         {"role": "user", "content": corpus}],
        max_tokens=64000, response_json=True,
    )
    try:
        spine = json.loads(raw)
    except json.JSONDecodeError:
        spine = {"_parse_error": True, "_raw": raw[:2000]}

    out = out_dir / "spine.json"
    out.write_text(json.dumps(spine, ensure_ascii=False, indent=2))
    print(f"  spine -> {out}")
    return spine
