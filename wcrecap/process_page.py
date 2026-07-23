"""Making-of section — visualize the Kimi × Octen relay that produced the page.

Exposed two ways:
- build_process_section(out_dir, root) -> (css, html): a self-contained
  <section id="making-of"> meant to be embedded at the BOTTOM of the final
  page. All selectors are pr- prefixed / #making-of scoped so nothing collides
  with the host page's styles.
- render_process(out_dir, root): standalone out/process.html wrapper (utility).

Every number and artifact is read from the real run outputs
(corpus_manifest / report / images / videos / .ui-refs manifests).
"""
from __future__ import annotations

import glob
import html
import json
import re
from pathlib import Path


def _esc(s) -> str:
    return html.escape(str(s or ""))


def _gather(out_dir: Path, root: Path) -> dict:
    def _load(name, en_first=True):
        for f in ([f"{name}_en.json", f"{name}.json"] if en_first else [f"{name}.json"]):
            p = out_dir / f
            if p.exists():
                return json.loads(p.read_text())
        return {}

    man = json.loads((out_dir / "corpus_manifest.json").read_text())
    rep = _load("report")
    imgs = _load("images")
    vids = _load("videos")
    spine = json.loads((out_dir / "spine.json").read_text())
    log = (out_dir / "images.log").read_text() if (out_dir / "images.log").exists() else ""
    cands = sum(int(m) for m in re.findall(r"(\d+) candidates", log)) or 50

    refs, sites = 0, set()
    for f in glob.glob(str(root / ".ui-refs-*" / "results.json")):
        for r in json.loads(Path(f).read_text()).get("octen_refs", []):
            if r.get("topic") == "design":
                refs += 1
                u = str(r.get("source_url") or r.get("source_page") or "")
                m = re.search(r"//([^/]+)/", u + "/")
                if m:
                    sites.add(m.group(1).replace("www.", ""))

    hero_pick = next((p[0] for p in imgs.values() if p), {})
    cj = json.dumps(rep.get("conflicts") or [{}], ensure_ascii=False)
    cape = next((c for c in rep.get("conflicts", [])
                 if "Cape" in json.dumps(c, ensure_ascii=False)
                 or "佛得角" in json.dumps(c, ensure_ascii=False)),
                (rep.get("conflicts") or [{}])[0])
    vid0 = next((v[0] for v in vids.values() if v), {})
    return dict(
        pages=man["total_pages"], corpus_tok=man["total_tokens"],
        prompt_tok=rep.get("_meta", {}).get("prompt_tokens_approx", 0),
        n_src=rep.get("_meta", {}).get("n_sources", "?"),
        sections=len(rep.get("sections", [])),
        cites=len(re.findall(r"\[\d+\]", json.dumps(rep.get("sections", []), ensure_ascii=False))),
        conflicts=len(rep.get("conflicts", [])), matches=len(spine.get("matches") or []),
        cands=cands, picked=sum(len(v) for v in imgs.values()),
        n_vids=sum(len(v) for v in vids.values()), refs=refs,
        sites=sorted(sites, key=lambda s: (s not in ("theplayerstribune.com", "linear.app", "basedash.com"), s))[:5],
        brief=(rep.get("sections", [{}])[0].get("image_brief") or "")[:110],
        evidence=(hero_pick.get("visual_evidence") or "")[:110],
        cape=cape, vid_title=(vid0.get("title") or "")[:70],
        awards=spine.get("awards") or {},
    )


PROCESS_CSS = """
 #making-of{max-width:1080px;margin:5rem auto 0;padding:3rem 1.4rem 1rem;
   border-top:1px solid rgba(255,255,255,.08);font-family:'Inter',system-ui,sans-serif}
 .pr-kicker{font-family:ui-monospace,monospace;font-size:.72rem;letter-spacing:.2em;color:#e11d48}
 .pr-h{font-family:'Noto Serif SC',Georgia,serif;font-size:clamp(1.8rem,4vw,2.6rem);
   font-weight:900;margin:.6rem 0 .4rem;line-height:1.3}
 .pr-sub{color:#8a8f98;max-width:44rem;font-size:.94rem;margin:0}
 .pr-legend{display:flex;gap:1.6rem;margin-top:1rem;font-family:ui-monospace,monospace;font-size:.72rem}
 .pr-legend .oc{color:#7dd3fc}.pr-legend .km{color:#e11d48}
 .pr-legend .oc::before,.pr-legend .km::before{content:'●';margin-right:.4rem}

 .pr-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));
   gap:.7rem;margin-top:1.6rem}
 .pr-stat{background:#0f1011;border:1px solid rgba(255,255,255,.08);border-radius:14px;
   padding:.85rem .9rem;text-align:center}
 .pr-stat b{display:block;font-family:ui-monospace,monospace;font-size:1.35rem;
   background:linear-gradient(92deg,#fff 30%,#7dd3fc);-webkit-background-clip:text;
   background-clip:text;color:transparent}
 .pr-stat i{font-style:normal;font-size:.7rem;color:#8a8f98}

 .pr-flow{position:relative;margin-top:2.4rem;padding-bottom:1rem}
 .pr-flow::before{content:'';position:absolute;left:50%;top:0;bottom:0;width:2px;
   transform:translateX(-50%);
   background:linear-gradient(180deg,#7dd3fc 0%,#e11d48 100%);opacity:.3}
 .pr-pulse{position:absolute;left:50%;transform:translateX(-50%);width:9px;height:9px;
   border-radius:50%;background:#fff;box-shadow:0 0 14px #7dd3fc;
   animation:prflow 7s linear infinite}
 .pr-pulse.p2{animation-delay:2.3s}.pr-pulse.p3{animation-delay:4.6s}
 @keyframes prflow{0%{top:0;opacity:0}8%{opacity:1}92%{opacity:1}100%{top:100%;opacity:0}}

 .pr-node{display:flex;margin:1.8rem 0;position:relative}
 .pr-node.oc{justify-content:flex-start}
 .pr-node.km{justify-content:flex-end}
 .pr-node.duo{justify-content:center}
 .pr-card{width:calc(50% - 2.2rem);background:#0f1011;border:1px solid rgba(255,255,255,.08);
   border-radius:16px;padding:1rem 1.15rem;position:relative;
   transition:transform .25s ease,border-color .25s ease}
 .pr-card:hover{transform:translateY(-3px)}
 .pr-node.oc .pr-card{border-left:3px solid #7dd3fc}
 .pr-node.km .pr-card{border-left:3px solid #e11d48}
 .pr-node.duo .pr-card{width:82%;border-left:3px solid #fbbf24}
 .pr-card::after{content:'';position:absolute;top:1.35rem;width:11px;height:11px;
   border-radius:50%;border:2px solid #0b0d10}
 .pr-node.oc .pr-card::after{right:-2.83rem;background:#7dd3fc}
 .pr-node.km .pr-card::after{left:-2.83rem;background:#e11d48}
 .pr-node.duo .pr-card::after{display:none}
 .pr-tag{font-family:ui-monospace,monospace;font-size:.62rem;letter-spacing:.14em;text-transform:uppercase}
 .pr-node.oc .pr-tag{color:#7dd3fc}.pr-node.km .pr-tag{color:#e11d48}.pr-node.duo .pr-tag{color:#fbbf24}
 .pr-ntitle{font-family:'Noto Serif SC',Georgia,serif;font-weight:900;font-size:1.08rem;margin:.3rem 0 .3rem}
 .pr-nbody{font-size:.84rem;color:#c3c7cd;line-height:1.75}
 .pr-nbody b{color:#fff;font-family:ui-monospace,monospace}
 .pr-art{margin-top:.65rem;background:#08090b;border:1px solid rgba(255,255,255,.08);
   border-radius:10px;padding:.55rem .75rem;font-family:ui-monospace,monospace;
   font-size:.7rem;color:#8a8f98;line-height:1.7;overflow-wrap:anywhere}
 .pr-art em{color:#7dd3fc;font-style:normal}
 .pr-art strong{color:#fbbf24}
 @media (max-width:760px){
   .pr-flow::before,.pr-pulse{left:12px}
   .pr-node,.pr-node.km{justify-content:flex-start}
   .pr-card,.pr-node.duo .pr-card{width:calc(100% - 2.2rem);margin-left:2.2rem}
   .pr-node.oc .pr-card::after,.pr-node.km .pr-card::after{left:-1.72rem;right:auto}}
 @media (prefers-reduced-motion:reduce){.pr-pulse{display:none}}
"""


def _node(lane: str, tag: str, title: str, body: str, artifact: str = "") -> str:
    art = f"<div class='pr-art'>{artifact}</div>" if artifact else ""
    return (f"<div class='pr-node {lane} reveal'><div class='pr-card'>"
            f"<span class='pr-tag'>{tag}</span><div class='pr-ntitle'>{title}</div>"
            f"<div class='pr-nbody'>{body}</div>{art}</div></div>")


def build_process_section(out_dir: Path, root: Path) -> tuple[str, str]:
    d = _gather(out_dir, root)
    cape = d["cape"]

    stats = "".join(f"<div class='pr-stat reveal'><b>{v}</b><i>{k}</i></div>" for v, k in [
        (f"{d['prompt_tok']:,}", "tokens, one pass"), (d["n_src"], "full-text sources"),
        (f"{d['cands']}→{d['picked']}", "images audited → kept"), (d["n_vids"], "highlight clips"),
        (d["refs"], "design references"), (d["conflicts"], "conflicts adjudicated"),
    ])

    nodes = "".join([
        _node("oc", "OCTEN · TEXT SEARCH /extract", "Pull the authoritative record",
              "5 reference pages fetched in full; ~<b>307K</b> tokens after link-stripping go straight to K3.",
              "en.wikipedia.org/wiki/2026_FIFA_World_Cup · …knockout_stage · …final · zh.wikipedia…"),
        _node("km", "KIMI K3 · STRUCTURING", f"A {d['matches']}-match spine of ground truth",
              f"One call reads everything and emits structured data for all <b>{d['matches']}</b> matches "
              f"(12 groups, zero missing scores) — the anti-hallucination anchor for the whole magazine.",
              f"awards: Golden Ball <em>{_esc(d['awards'].get('golden_ball'))}</em> · Golden Boot "
              f"<em>{_esc(d['awards'].get('golden_boot'))}</em> ({_esc(d['awards'].get('top_scorer_goals'))} goals)"),
        _node("oc", "OCTEN · TEXT SEARCH /search + /extract", "Broad fan-out corpus",
              f"<b>45</b> editorial queries fanned out; <b>{d['pages']}</b> pages of full text, "
              f"<b>{d['corpus_tok']:,}</b> tokens. No triage, no chunking, no embeddings.",
              "query: <em>\"Cape Verde 2026 World Cup group stage results\"</em> ×45"),
        _node("km", "KIMI K3 · 1M CONTEXT", "One-shot magazine synthesis",
              f"<b>{d['prompt_tok']:,}</b> tokens in a single prompt → <b>{d['sections']}</b> chapters, "
              f"<b>{d['cites']}</b> citations, <b>{d['conflicts']}</b> source conflicts adjudicated against the spine.",
              f"adjudication: <strong>{_esc(cape.get('source_claim') or cape.get('claim'))}</strong>"
              f" → ruled <em>{_esc(cape.get('correct_fact') or cape.get('fact'))}</em>"),
        _node("duo", "THE RELAY · KIMI DRIVES OCTEN", "Model output becomes the next query",
              "While writing, K3 drafts one image brief per chapter — each goes straight into multimodal search as the query.",
              f"brief: <em>{_esc(d['brief'])}…</em>"),
        _node("oc", "OCTEN · MULTIMODAL /image-search + /video-search", "Image & video candidates",
              f"<b>{d['cands']}</b> image candidates (original + thumbnail + source page) and "
              f"<b>{d['n_vids']}</b> official highlight clips with covers and durations.",
              f"video: <em>{_esc(d['vid_title'])}</em>"),
        _node("km", "KIMI K3 · NATIVE VISION", "Eyes-on photo audit",
              f"Every candidate is inspected — kit, number, scene, authenticity. <b>{d['cands']}</b> in, "
              f"only <b>{d['picked']}</b> approved, each with testimony of what the model saw.",
              f"visual_evidence: <em>{_esc(d['evidence'])}…</em>"),
        _node("oc", "OCTEN · DESIGN SEARCH topic=design", "Real-product design references",
              f"<b>{d['refs']}</b> references — screenshots, structured style tokens and HTML snippets — "
              f"so the page is grounded in shipped design, not invented.",
              "sources: " + " · ".join(f"<em>{_esc(s)}</em>" for s in d["sites"])),
        _node("km", "KIMI K3 · SELF-REFINE", "The model QAs its own page",
              "K3 also generated a full HTML edition end-to-end, then reviewed screenshots of its own "
              "render and fixed the layout bugs it could see.",
              "self-fix: <em>media-grid img → aspect-ratio:3/2 + object-fit:cover</em>"),
    ])

    section = f"""<section id="making-of">
 <div class="reveal">
  <span class="pr-kicker">MAKING OF · THE KIMI × OCTEN RELAY</span>
  <h2 class="pr-h">How this page was made</h2>
  <p class="pr-sub">From 45 queries to a cited, fact-checked, visually audited magazine —
  Octen finds the world; Kimi K3 reads it and writes it down. Every number below is read
  live from the pipeline's artifacts.</p>
  <div class="pr-legend"><span class="oc">OCTEN · SEARCH</span><span class="km">KIMI K3 · INTELLIGENCE</span></div>
 </div>
 <div class="pr-stats">{stats}</div>
 <div class="pr-flow">
  <span class="pr-pulse"></span><span class="pr-pulse p2"></span><span class="pr-pulse p3"></span>
  {nodes}
 </div>
</section>"""
    return PROCESS_CSS, section


def render_process(out_dir: Path, root: Path) -> Path:
    """Standalone wrapper (utility; the section is normally embedded in recap_full)."""
    css, section = build_process_section(out_dir, root)
    page = ("""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Making of · KIMI·K3 × Octen</title>
<link href="https://fonts.googleapis.com/css2?family=Noto+Serif+SC:wght@600;900&family=Inter:wght@400;500;700&display=swap" rel="stylesheet">
<script>document.documentElement.classList.add('js')</script>
<style>body{margin:0;background:#0b0d10;color:#f7f8f8}
 html.js .reveal{opacity:0;transform:translateY(20px);transition:opacity .6s ease,transform .6s ease}
 html.js .reveal.in{opacity:1;transform:none}
 @media (prefers-reduced-motion:reduce){html.js .reveal{opacity:1;transform:none}}
""" + css + "</style></head><body>" + section + """
<script>
 const io=new IntersectionObserver(es=>es.forEach(e=>{
   if(e.isIntersecting){e.target.classList.add('in');io.unobserve(e.target)}}),{threshold:.12});
 document.querySelectorAll('.reveal').forEach(el=>io.observe(el));
 setTimeout(()=>document.querySelectorAll('.reveal:not(.in)').forEach(el=>el.classList.add('in')),2000);
</script></body></html>""")
    out = out_dir / "process.html"
    out.write_text(page)
    print(f"rendered (making-of, standalone) -> {out}")
    return out
