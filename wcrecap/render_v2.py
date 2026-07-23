"""Stage 5b — design-grounded renderer (the "after" of the before/after demo).

Design system distilled from octen-design references (see .ui-refs-*/results.json):
- The Players' Tribune home: dark photo-led editorial, full-bleed hero with big
  serif display over the image, spacious section grids (#1a1a1a, serif 50px).
- Linear features card / Basedash insights: near-black stat cards (#0f1011),
  16px radius, hairline borders, big numerals + muted 13px labels (#8a8f98).
- Fotmob-style horizontal match-card rail -> knockout "road to the final".
Motion layer: broadcast score ticker, ken-burns hero, count-up stat numerals,
scroll-reveal sections, video cards with play badge. No external JS deps.
Outputs out/recap_v2.html; out/recap.html (render.py) stays as plain baseline.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

import hashlib

from .clients import fetch_image
from .process_page import build_process_section
from .render import _md, build_source_index

FLAGS = {
    "Spain": "🇪🇸", "Argentina": "🇦🇷", "France": "🇫🇷", "England": "🏴󠁧󠁢󠁥󠁮󠁧󠁿",
    "Morocco": "🇲🇦", "Norway": "🇳🇴", "Belgium": "🇧🇪", "Switzerland": "🇨🇭",
    "Portugal": "🇵🇹", "Brazil": "🇧🇷", "Germany": "🇩🇪", "Netherlands": "🇳🇱",
    "Italy": "🇮🇹", "Croatia": "🇭🇷", "Uruguay": "🇺🇾", "Colombia": "🇨🇴",
    "Mexico": "🇲🇽", "Canada": "🇨🇦", "United States": "🇺🇸", "USA": "🇺🇸",
    "Japan": "🇯🇵", "South Korea": "🇰🇷", "Senegal": "🇸🇳", "Nigeria": "🇳🇬",
    "Ecuador": "🇪🇨", "Cape Verde": "🇨🇻", "Curaçao": "🇨🇼", "Curacao": "🇨🇼",
    "Saudi Arabia": "🇸🇦", "Australia": "🇦🇺", "Denmark": "🇩🇰", "Austria": "🇦🇹",
}


def _esc(s) -> str:
    return html.escape(str(s or ""))


def _flag(team) -> str:
    return FLAGS.get(str(team or "").strip(), "")


def _fmt_dur(sec) -> str:
    try:
        s = int(sec)
        return f"{s // 60}:{s % 60:02d}"
    except (TypeError, ValueError):
        return ""


def _ticker(spine: dict) -> str:
    rows = [m for m in (spine.get("matches") or []) if "group" in str(m.get("stage", "")).lower()]
    if not rows:
        return ""
    items = "".join(
        f"<span class='tick'>{_flag(m.get('home'))} {_esc(m.get('home'))}"
        f" <b>{_esc(m.get('score'))}</b> {_esc(m.get('away'))} {_flag(m.get('away'))}</span>"
        for m in rows
    )
    # duplicated for a seamless CSS marquee loop
    return (f"<div class='ticker'><div class='ticker-track'>{items}{items}</div></div>")


UI = {
    "zh": dict(
        chip="特稿 · 104 场全回顾", title="2026 美加墨世界杯全回顾",
        pipe="ENGINE ROOM · 检索引擎", facts="MATCH FACTS · 赛事之最",
        road="通往决赛之路", champ="WORLD CHAMPIONS",
        conflicts="来源冲突裁决记录", source="来源 ↗",
        ctx_label="上下文", ctx_ctx="tokens · 单次直灌 · 0 次压缩",
        src_label="语料", src_ctx="个来源全文 · broad fan-out",
        adj_label="对账", adj_ctx="处来源冲突已按 spine 裁决",
        aet="加时", pens="点球",
        brand="KIMI·K3 <b>×</b> Octen <span>搜索</span>",
    ),
    "en": dict(
        chip="FEATURE · ALL 104 MATCHES", title="2026 FIFA World Cup — The Complete Recap",
        pipe="ENGINE ROOM · RETRIEVAL", facts="MATCH FACTS",
        road="Road to the Final", champ="WORLD CHAMPIONS",
        conflicts="Source Conflict Adjudications", source="Source ↗",
        ctx_label="Context", ctx_ctx="tokens · one pass · zero compression",
        src_label="Corpus", src_ctx="full-text sources · broad fan-out",
        adj_label="Adjudicated", adj_ctx="source conflicts resolved against the spine",
        aet="AET", pens="Pens",
        brand="KIMI·K3 <b>×</b> Octen <span>Search</span>",
    ),
}


def _stat_card(label, value, ctx) -> str:
    v = str(value)
    digits = v.replace(",", "")
    cls = "stat-value" + ("" if len(v) <= 9 else " long")
    # default text = real value (no-JS fallback); JS restarts it from 0
    val = (f"<span class='{cls}' data-count='{digits}'>{_esc(v)}</span>" if digits.isdigit()
           else f"<span class='{cls}'>{_esc(v)}</span>")
    return (f"<div class='stat reveal'><span class='stat-label'>{_esc(label)}</span>"
            f"{val}<span class='stat-ctx'>{_esc(ctx)}</span></div>")


def _pipeline_cards(meta: dict, conflicts: list, T: dict) -> str:
    """Engine-room band: pipeline metrics ONLY (kept apart from match facts)."""
    label = f"<div class='band-label'>{T['pipe']}</div>"
    return label + "".join((
        _stat_card(T["ctx_label"], f"{meta.get('prompt_tokens_approx', 0):,}", T["ctx_ctx"]),
        _stat_card(T["src_label"], str(meta.get("n_sources", "?")), T["src_ctx"]),
        _stat_card(T["adj_label"], str(len(conflicts)), T["adj_ctx"]),
    ))


def _fact_cards(callouts: list, T: dict) -> str:
    """Match-facts band: tournament data ONLY, uniform card grid (max 6)."""
    if not callouts:
        return ""
    cards = "".join(_stat_card(c.get("label", ""), c.get("value", ""), c.get("context", ""))
                    for c in callouts[:6])
    return (f"<section class='facts-wrap reveal'><h2 class='rail-title'>{T['facts']}</h2>"
            f"<div class='stats facts'>{cards}</div></section>")


def _parse_score(s):
    """'2-1', '1-2 (a.e.t.)', '2-2 (5-4 pens)' -> (home, away, suffix)."""
    m = re.match(r"\s*(\d+)\s*[–\-−:]\s*(\d+)\s*(.*)", str(s or ""))
    if not m:
        return None, None, str(s or "")
    return int(m.group(1)), int(m.group(2)), m.group(3).strip("() ")


def _winner(m) -> str | None:
    h, a, suffix = _parse_score(m.get("score"))
    if h is None:
        return None
    if h != a:
        return m.get("home") if h > a else m.get("away")
    pm = re.search(r"(\d+)\s*[–\-−]\s*(\d+)\s*pen", suffix, re.I)
    if pm:
        return m.get("home") if int(pm.group(1)) > int(pm.group(2)) else m.get("away")
    return None


def _bmatch(m, cls="", T=UI["zh"]) -> str:
    h, a, suffix = _parse_score(m.get("score"))
    win = _winner(m)
    suffix = suffix.replace("a.e.t.", T["aet"]).replace("aet", T["aet"])
    suffix = re.sub(r"pens?", T["pens"], suffix, flags=re.I)
    rows = ""
    for team, goals in ((m.get("home"), h), (m.get("away"), a)):
        wcls = " win" if team and team == win else ""
        rows += (f"<div class='brow{wcls}'><span>{_flag(team)} {_esc(team)}</span>"
                 f"<b>{goals if goals is not None else '–'}</b></div>")
    return (f"<div class='bmatch {cls}'><span class='bstage'>{_esc(m.get('stage'))}"
            f" · {_esc(m.get('date'))}</span>{rows}"
            + (f"<span class='bsuffix'>{_esc(suffix)}</span>" if suffix else "") + "</div>")


def _bracket(spine: dict, T=UI["zh"]) -> str:
    """Symmetric knockout bracket: QF flanks, SF inner, final + champion center."""
    matches = spine.get("matches") or []
    stage_of = lambda m: str(m.get("stage", "")).strip().lower()
    qfs = [m for m in matches if "quarter" in stage_of(m) or "1/4" in stage_of(m)]
    sfs = [m for m in matches if "semi" in stage_of(m) or "半决" in stage_of(m)]
    # exact match: 'Quarterfinal'/'Semifinal' both contain the substring 'final'
    finals = [m for m in matches if stage_of(m) in ("final", "决赛", "the final")]
    thirds = [m for m in matches if "third" in stage_of(m) or "季军" in stage_of(m)]
    if not (len(qfs) == 4 and len(sfs) == 2 and finals):
        return ""
    final = finals[0]
    third = thirds[0] if thirds else None

    def feeders(sf):
        teams = {sf.get("home"), sf.get("away")}
        got = [q for q in qfs if _winner(q) in teams]
        return got if len(got) == 2 else None

    left_q, right_q = feeders(sfs[0]), feeders(sfs[1])
    if not (left_q and right_q):  # score-inference failed -> positional pairing
        left_q, right_q = qfs[:2], qfs[2:]

    champ = _winner(final) or ""
    center = (f"<div class='champ'><span class='cup'>🏆</span>"
              f"<span class='clabel'>{T['champ']}</span>"
              f"<span class='cname'>{_flag(champ)} {_esc(champ)}</span></div>"
              + _bmatch(final, "bfinal", T)
              + (_bmatch(third, "bthird", T) if third else ""))
    col = lambda ms, cls="": f"<div class='bcol {cls}'>{''.join(_bmatch(m, T=T) for m in ms)}</div>"
    return (f"<section class='brk-wrap reveal'><h2 class='rail-title'>{T['road']}</h2>"
            f"<div class='brk'>{col(left_q)}{col([sfs[0]])}"
            f"<div class='bcol bcenter'>{center}</div>"
            f"{col([sfs[1]])}{col(right_q)}</div></section>")


def _localize_images(images: dict, out_dir: Path) -> None:
    """Download every pick into out/assets/ (PIL-validated) and record
    `local` + `local_w`. A pick whose original AND thumbnail both fail
    validation ends up with no `local` and is dropped at figure time —
    better a missing photo than a blurry or broken one."""
    assets = out_dir / "assets"
    assets.mkdir(exist_ok=True)
    for picks in images.values():
        for p in picks:
            for url in (p.get("image_url"), p.get("thumbnail")):
                if not url:
                    continue
                name = hashlib.sha1(url.encode()).hexdigest()[:16] + ".jpg"
                f = assets / name
                size = None
                if f.exists():
                    try:
                        from PIL import Image
                        im = Image.open(f)
                        im.load()
                        size = im.size
                    except Exception:
                        f.unlink(missing_ok=True)
                if size is None:
                    size = fetch_image(url, f)
                if size:
                    p["local"], p["local_w"] = f"assets/{name}", size[0]
                    break


def _dedupe_and_localize_videos(videos: dict, out_dir: Path) -> None:
    """Drop the same clip matched by two briefs; pull covers local."""
    assets = out_dir / "assets"
    assets.mkdir(exist_ok=True)
    seen: set = set()
    for sid, vlist in videos.items():
        kept = []
        for v in vlist:
            key = v.get("source_page") or v.get("cover")
            if key in seen:
                continue
            seen.add(key)
            cover = str(v.get("cover") or "")
            urls = ([cover.replace("hqdefault", "maxresdefault"), cover]
                    if "hqdefault" in cover else [cover])
            for url in urls:
                if not url:
                    continue
                name = hashlib.sha1(url.encode()).hexdigest()[:16] + ".jpg"
                f = assets / name
                if f.exists() or fetch_image(url, f):
                    v["local"] = f"assets/{name}"
                    break
            kept.append(v)
        videos[sid] = kept


def _figures(picks: list, T=UI["zh"]) -> str:
    # quality floor: no local validated copy ≥480px wide -> skip the figure
    picks = [p for p in picks if p.get("local") and (p.get("local_w") or 0) >= 480]
    return "".join(
        f"<figure class='reveal'><img src='{_esc(p.get('local') or p.get('image_url') or p['thumbnail'])}' "
        f"onerror=\"this.onerror=null;this.src='{_esc(p.get('image_url') or p['thumbnail'])}'\" loading='lazy'>"
        f"<figcaption><span class='cap'>{_esc(p.get('caption'))}</span> "
        f"<a class='src' href='{_esc(p.get('source_page'))}' target='_blank'>{T['source']}</a>"
        f"<span class='evidence'>👁 {_esc(p.get('visual_evidence'))}</span></figcaption></figure>"
        for p in picks
    )


def _videos(picks: list) -> str:
    if not picks:
        return ""
    def _cover_css(v):
        c = str(v.get("cover") or "")
        if v.get("local"):  # localized cover, remote as stacked fallback
            return f"background-image:url('{_esc(v['local'])}'),url('{_esc(c)}')"
        if "ytimg.com" in c and "hqdefault" in c:
            hi = c.replace("hqdefault", "maxresdefault")
            return f"background-image:url('{_esc(hi)}'),url('{_esc(c)}')"
        return f"background-image:url('{_esc(c)}')"

    cards = "".join(
        f"<a class='vid reveal' href='{_esc(v.get('source_page'))}' target='_blank'>"
        f"<span class='vid-cover' style=\"{_cover_css(v)}\">"
        f"<span class='vid-play'>▶</span>"
        + (f"<span class='vid-dur'>{_fmt_dur(v.get('duration'))}</span>" if v.get("duration") else "")
        + f"</span><span class='vid-title'>{_esc(v.get('title'))}</span>"
        + (f"<span class='vid-author'>{_esc(v.get('author'))}</span>" if v.get("author") else "")
        + "</a>"
        for v in picks
    )
    return f"<div class='vids'>{cards}</div>"


def _conflict_cards(conflicts: list) -> str:
    items = []
    for c in conflicts:
        if isinstance(c, dict):
            rows = "".join(f"<div class='kv'><dt>{_esc(k)}</dt><dd>{_esc(v)}</dd></div>"
                           for k, v in c.items())
            items.append(f"<div class='conflict reveal'><span class='stamp'>⚖ 对账</span><dl>{rows}</dl></div>")
        else:
            items.append(f"<div class='conflict reveal'>{_esc(c)}</div>")
    return "".join(items)


CSS = """
 :root{--bg:#0b0d10;--card:#0f1011;--line:rgba(255,255,255,.08);--fg:#f7f8f8;
   --muted:#8a8f98;--accent:#e11d48;--cyan:#7dd3fc;--amber:#fbbf24;
   --serif:'Noto Serif SC',Georgia,serif;--sans:'Inter',system-ui,sans-serif;
   --mono:ui-monospace,'SF Mono',monospace}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--fg);font-family:var(--serif);line-height:1.95}
 a{color:var(--cyan);text-decoration:none}
 ::selection{background:var(--accent);color:#fff}

 #bar{position:fixed;top:0;left:0;height:3px;width:0;z-index:99;
   background:linear-gradient(90deg,var(--accent),var(--cyan))}

 .brandbar{display:flex;align-items:center;padding:.55rem 1.2rem;background:#08090b;
   border-bottom:1px solid var(--line);font-family:var(--mono);font-size:.78rem;
   font-weight:700;color:#fff;letter-spacing:.06em}
 .brandbar b{color:var(--accent);margin:0 .35rem}
 .brandbar span{color:var(--muted);font-weight:500;margin-left:.4rem}
 .ticker{overflow:hidden;border-bottom:1px solid var(--line);background:#08090b;
   font-family:var(--mono);font-size:.72rem;color:var(--muted);white-space:nowrap}
 .ticker-track{display:inline-block;padding:.45rem 0;animation:marquee 150s linear infinite}
 .ticker:hover .ticker-track{animation-play-state:paused}
 .tick{margin:0 1.6rem}
 .tick b{color:var(--cyan);font-weight:700}
 @keyframes marquee{from{transform:translateX(0)}to{transform:translateX(-50%)}}

 .hero{position:relative;min-height:78vh;display:flex;align-items:flex-end;overflow:hidden}
 .hero-bg{position:absolute;inset:0;background-size:cover;background-position:center 22%;
   background-color:#101216;animation:kenburns 22s ease-out both}
 .hero-bg.nopic{background-image:
   radial-gradient(60% 70% at 75% 20%,rgba(225,29,72,.28),transparent 60%),
   radial-gradient(50% 60% at 15% 80%,rgba(125,211,252,.14),transparent 60%)}
 @keyframes kenburns{from{transform:scale(1.12)}to{transform:scale(1)}}
 .hero::after{content:'';position:absolute;inset:0;
   background:linear-gradient(180deg,rgba(11,13,16,.2) 0%,rgba(11,13,16,.62) 58%,var(--bg) 100%)}
 .hero-inner{position:relative;z-index:1;max-width:1080px;margin:0 auto;width:100%;
   padding:6rem 1.4rem 3.4rem;animation:rise .9s ease-out both .15s}
 @keyframes rise{from{opacity:0;transform:translateY(26px)}to{opacity:1;transform:none}}
 .chip{font-family:var(--mono);font-size:.72rem;letter-spacing:.14em;color:#fff;
   background:var(--accent);padding:.34rem .7rem;border-radius:4px;
   box-shadow:0 0 18px rgba(225,29,72,.55)}
 h1{font-size:clamp(2.7rem,7vw,5rem);font-weight:900;line-height:1.16;
   margin:1.1rem 0 .6rem;text-wrap:balance;letter-spacing:-.01em}
 .standfirst{font-family:var(--sans);color:#c6cad0;max-width:46rem;
   font-size:1.04rem;line-height:1.8}

 .stats{max-width:1080px;margin:-1.4rem auto 0;padding:0 1.4rem;position:relative;z-index:2;
   display:grid;grid-template-columns:repeat(auto-fit,minmax(195px,1fr));gap:.8rem}
 .band-label{grid-column:1/-1;font-family:var(--mono);font-size:.68rem;
   letter-spacing:.18em;color:var(--muted);text-transform:uppercase;margin-bottom:-.1rem}
 .facts-wrap{max-width:1080px;margin:2.6rem auto 0;padding:0 1.4rem}
 .facts-wrap .stats{margin:0;padding:0;max-width:none;
   grid-template-columns:repeat(3,minmax(0,1fr));grid-auto-rows:1fr}
 @media (max-width:760px){.facts-wrap .stats{grid-template-columns:1fr 1fr}}
 .stat{background:var(--card);border:1px solid var(--line);border-radius:16px;
   padding:1.05rem 1.15rem;display:flex;flex-direction:column;gap:.3rem;
   font-family:var(--sans);transition:transform .25s ease,border-color .25s ease,box-shadow .25s ease}
 .stat:hover{transform:translateY(-4px);border-color:rgba(125,211,252,.4);
   box-shadow:0 8px 30px rgba(125,211,252,.08)}
 .stat-label{font-size:.72rem;letter-spacing:.12em;color:var(--muted);text-transform:uppercase}
 .stat-value{font-family:var(--mono);font-size:1.9rem;font-weight:700;
   background:linear-gradient(92deg,#fff 30%,var(--cyan));-webkit-background-clip:text;
   background-clip:text;color:transparent}
 .stat-value.long{font-size:1.15rem;line-height:1.5}
 .stat-ctx{font-size:.78rem;color:var(--muted)}

 .brk-wrap{max-width:1160px;margin:3.6rem auto 0;padding:0 1.4rem}
 .rail-title{font-size:1rem;font-family:var(--sans);font-weight:700;
   letter-spacing:.1em;color:var(--muted);text-transform:uppercase;margin:0 0 1.1rem}
 .brk{display:grid;grid-template-columns:1.04fr 1fr 1.18fr 1fr 1.04fr;gap:.7rem;
   align-items:center}
 .bcol{display:flex;flex-direction:column;gap:.7rem;justify-content:center}
 .bmatch{background:var(--card);border:1px solid var(--line);border-radius:14px;
   padding:.7rem .8rem;font-family:var(--sans);
   transition:transform .25s ease,border-color .25s ease}
 .bmatch:hover{transform:translateY(-3px);border-color:rgba(225,29,72,.45)}
 .bstage{font-family:var(--mono);font-size:.6rem;color:var(--muted);
   letter-spacing:.1em;text-transform:uppercase}
 .brow{display:flex;justify-content:space-between;align-items:baseline;gap:.5rem;
   font-size:.84rem;margin-top:.4rem;color:#9aa0a8}
 .brow b{font-family:var(--mono);font-weight:700;color:#6b7078}
 .brow.win{color:#fff;font-weight:700}
 .brow.win b{color:var(--cyan)}
 .bsuffix{display:inline-block;margin-top:.4rem;font-family:var(--mono);font-size:.62rem;
   color:var(--amber);border:1px solid rgba(251,191,36,.4);padding:.06rem .38rem;border-radius:4px}
 .bcenter{gap:.8rem}
 .bfinal{border-color:rgba(225,29,72,.6);box-shadow:0 0 28px rgba(225,29,72,.14)}
 .bfinal .bstage{color:var(--accent)}
 .bthird{opacity:.78}
 .champ{background:linear-gradient(135deg,rgba(225,29,72,.2),rgba(125,211,252,.08));
   border:1px solid rgba(225,29,72,.55);border-radius:14px;padding:.9rem;
   text-align:center;font-family:var(--sans);display:flex;flex-direction:column;gap:.25rem;
   box-shadow:0 0 34px rgba(225,29,72,.18)}
 .champ .cup{font-size:1.7rem;filter:drop-shadow(0 0 12px rgba(251,191,36,.7))}
 .champ .clabel{font-family:var(--mono);font-size:.62rem;color:var(--muted);letter-spacing:.2em}
 .champ .cname{font-size:1.2rem;font-weight:800;color:#fff}
 @media (max-width:900px){.brk{grid-template-columns:1fr 1fr}
   .bcenter{grid-column:1/-1;order:-1}}

 main{max-width:780px;margin:0 auto;padding:1rem 1.4rem 4rem}
 .story{margin-top:4.6rem}
 .kicker{font-family:var(--mono);color:var(--accent);font-size:.85rem;letter-spacing:.2em}
 h2{font-size:clamp(1.7rem,3.4vw,2.4rem);font-weight:900;line-height:1.3;margin:.4rem 0 1.2rem}
 blockquote{border-left:3px solid var(--accent);margin:1.8rem 0;padding:.2rem 0 .2rem 1.3rem;
   font-size:1.35rem;font-weight:600;line-height:1.7;color:#e6e8ea;font-style:italic}
 p{margin:1.1rem 0;color:#d5d8dc}
 strong{color:#fff}
 h3{font-size:1.15rem;margin-top:2rem}
 .cite{color:var(--accent);font-size:.68em;font-family:var(--mono)}
 .cite a{color:inherit;text-decoration:none}
 .cite a:hover{text-decoration:underline}
 figure{margin:1.8rem 0;background:var(--card);border:1px solid var(--line);
   border-radius:16px;overflow:hidden}
 img{width:100%;display:block;transition:transform .4s ease}
 figure:hover img{transform:scale(1.025)}
 figcaption{padding:.85rem 1.05rem;font-family:var(--sans);font-size:.8rem;color:var(--muted);
   display:flex;flex-direction:column;gap:.35rem}
 .cap{color:#c9ccd1}
 .evidence{font-family:var(--mono);font-size:.72rem;color:var(--cyan)}

 .vids{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:.9rem;
   margin:1.6rem 0;font-family:var(--sans)}
 .vid{background:var(--card);border:1px solid var(--line);border-radius:16px;overflow:hidden;
   display:flex;flex-direction:column;transition:transform .25s ease,border-color .25s ease}
 .vid:hover{transform:translateY(-4px);border-color:rgba(225,29,72,.5)}
 .vid-cover{position:relative;aspect-ratio:16/9;background-size:cover;background-position:center;
   display:flex;align-items:center;justify-content:center}
 .vid-play{width:52px;height:52px;border-radius:50%;background:rgba(225,29,72,.92);color:#fff;
   display:flex;align-items:center;justify-content:center;font-size:1.05rem;padding-left:4px;
   box-shadow:0 0 26px rgba(225,29,72,.65);transition:transform .25s ease}
 .vid:hover .vid-play{transform:scale(1.12)}
 .vid-dur{position:absolute;right:.55rem;bottom:.55rem;font-family:var(--mono);font-size:.68rem;
   background:rgba(0,0,0,.75);color:#fff;padding:.14rem .4rem;border-radius:4px}
 .vid-title{padding:.7rem .85rem .2rem;font-size:.82rem;font-weight:600;color:#e6e8ea;line-height:1.45}
 .vid-author{padding:0 .85rem .75rem;font-size:.72rem;color:var(--muted)}

 .conflicts{max-width:780px;margin:4rem auto 0;padding:0 1.4rem;font-family:var(--sans)}
 .conflict{position:relative;background:rgba(251,191,36,.05);border:1px solid rgba(251,191,36,.25);
   border-radius:16px;padding:1rem 1.2rem;margin:.8rem 0;font-size:.85rem}
 .stamp{position:absolute;top:.7rem;right:.9rem;font-family:var(--mono);font-size:.66rem;
   color:var(--amber);border:1px solid rgba(251,191,36,.5);border-radius:4px;
   padding:.1rem .4rem;transform:rotate(3deg)}
 .kv{display:flex;gap:.8rem;margin:.25rem 0}
 dt{color:var(--amber);min-width:6.5rem;font-family:var(--mono);font-size:.74rem}
 dd{margin:0;color:#d5d8dc}
 dl{margin:0}

 /* progressive enhancement: hidden state only when JS marked <html class=js> */
 html.js .reveal{opacity:0;transform:translateY(22px);transition:opacity .7s ease,transform .7s ease}
 html.js .reveal.in{opacity:1;transform:none}
 @media (prefers-reduced-motion:reduce){
   html.js .reveal{opacity:1;transform:none}
   .ticker-track,.hero-bg,.hero-inner{animation:none}}

 footer{border-top:1px solid var(--line);margin-top:5rem;padding:2rem 1.4rem 3rem;
   font-family:var(--mono);font-size:.75rem;color:var(--muted);text-align:center;line-height:2}
"""

JS = """
 const bar=document.getElementById('bar');
 addEventListener('scroll',()=>{const h=document.documentElement;
   bar.style.width=(h.scrollTop/(h.scrollHeight-h.clientHeight)*100)+'%'},{passive:true});

 const io=new IntersectionObserver(es=>es.forEach(e=>{
   if(!e.isIntersecting)return;
   e.target.classList.add('in');
   const n=e.target.querySelector('[data-count]');
   if(n&&!n.dataset.done){n.dataset.done=1;n.textContent='0';
     const t=+n.dataset.count,t0=performance.now();
     const step=now=>{const p=Math.min((now-t0)/1300,1),v=Math.round(t*(1-Math.pow(1-p,3)));
       n.textContent=v.toLocaleString('en-US');if(p<1)requestAnimationFrame(step)};
     requestAnimationFrame(step);}
   io.unobserve(e.target);}),{threshold:.15});
 document.querySelectorAll('.reveal').forEach(el=>io.observe(el));
 setTimeout(()=>document.querySelectorAll('.reveal:not(.in)')
   .forEach(el=>el.classList.add('in')),2000);  // safety: never leave content hidden
"""


def render_v2(out_dir: Path, lang: str = "zh") -> Path:
    T = UI[lang]
    suffix = "_en" if lang == "en" else ""
    report = json.loads((out_dir / f"report{suffix}.json").read_text())
    img_file = out_dir / f"images{suffix}.json"
    if not img_file.exists():
        img_file = out_dir / "images.json"
    images = json.loads(img_file.read_text()) if img_file.exists() else {}
    videos = json.loads((out_dir / "videos.json").read_text()) if (out_dir / "videos.json").exists() else {}
    spine = json.loads((out_dir / "spine.json").read_text()) if (out_dir / "spine.json").exists() else {}
    meta = report.get("_meta", {})
    conflicts = report.get("conflicts", [])
    sections = report.get("sections", [])

    _localize_images(images, out_dir)
    _dedupe_and_localize_videos(videos, out_dir)
    cites = build_source_index(out_dir)
    # hero = the LARGEST validated local image anywhere (full-bleed can't
    # tolerate upscaled thumbnails); require ≥700px or fall back to gradient
    hero_cands = [p for pl in images.values() for p in pl
                  if p.get("local") and (p.get("local_w") or 0) >= 700]
    if hero_cands:
        hero_pick = max(hero_cands, key=lambda p: p["local_w"])
        second = hero_pick.get("image_url") or hero_pick["thumbnail"]
        hero_bg = (f"<div class='hero-bg' style=\"background-image:"
                   f"url('{_esc(hero_pick['local'])}'),url('{_esc(second)}')\"></div>")
    else:
        hero_bg = "<div class='hero-bg nopic'></div>"

    secs_html = []
    for i, sec in enumerate(sections, 1):
        quote = sec.get("pull_quote")
        secs_html.append(
            f"<section class='story reveal' id='{_esc(sec.get('id'))}'>"
            f"<span class='kicker'>{i:02d}</span>"
            f"<h2>{_esc(sec.get('title'))}</h2>"
            + (f"<blockquote>{_esc(quote)}</blockquote>" if quote else "")
            + _figures(images.get(sec.get("id"), []), T)
            + _videos(videos.get(sec.get("id"), []))
            + _md(sec.get("body_md", ""), cites) + "</section>"
        )

    try:  # making-of visualization, embedded as its own zone at the very bottom
        proc_css, proc_section = build_process_section(out_dir, out_dir.parent)
    except Exception as e:
        print(f"  (making-of section skipped: {e})")
        proc_css, proc_section = "", ""

    n_vids = sum(len(v) for v in videos.values())
    if lang == "en":
        standfirst = (f"One call, {meta.get('n_sources','?')} full-text sources — inside "
                      f"Kimi K3's 1M-token context there is no reranking and no chunking, "
                      f"just broad-search corpus poured in raw, anchored to a 104-match "
                      f"spine of ground truth.")
        footer_note = "Content & data by Kimi K3 (1M ctx · OpenRouter) · Retrieval by Octen"
    else:
        standfirst = (f"一次调用读完 {meta.get('n_sources','?')} 个来源的全文——Kimi K3 的\n"
                      f"  1M 上下文里没有检索排序、没有切块压缩，只有 broad search 直灌的原始语料，\n"
                      f"  和一根 104 场比赛的事实脊柱。")
        footer_note = "模型 Kimi K3 (1M ctx · OpenRouter) · 检索 Octen"
    page = (f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{T['title']}</title>
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Noto+Serif+SC:wght@600;900&family=Inter:wght@400;500;700&display=swap" rel="stylesheet">
<script>document.documentElement.classList.add('js')</script>
<style>""" + CSS + proc_css + f"""</style></head><body>
<div id="bar"></div>
<div class="brandbar">{T['brand']}</div>
""" + _ticker(spine) + f"""
<header class="hero">{hero_bg}
 <div class="hero-inner">
  <span class="chip">{T['chip']}</span>
  <h1>{T['title']}</h1>
  <p class="standfirst">{standfirst}</p>
 </div>
</header>
<div class="stats">{_pipeline_cards(meta, conflicts, T)}</div>
{_fact_cards(report.get('stats_callouts') or [], T)}
{_bracket(spine, T)}
<main>{''.join(secs_html)}</main>
{proc_section}
<footer>{footer_note} /search /extract /image-search /video-search
 · {n_vids} highlight clips · design refs: octen-design (topic=design)</footer>
<script>""" + JS + """</script>
</body></html>""")

    # inline every local asset as a data URI: the file is fully self-contained
    # and can be shared as a single HTML (assets/ stays only as a build cache)
    import base64
    for f in sorted((out_dir / "assets").glob("*.jpg")):
        ref = f"assets/{f.name}"
        if ref in page:
            page = page.replace(
                ref, "data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode())

    out = out_dir / "recap_full.html"  # canonical name regardless of lang
    out.write_text(page)
    print(f"rendered (full stack, {lang}, self-contained) -> {out}  "
          f"({len(page)/1e6:.1f} MB)")
    return out
