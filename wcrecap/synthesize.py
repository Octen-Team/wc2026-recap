"""Stages 3 & 4 — single-shot synthesis in K3's 1M context, then vision-audited
image selection.

Synthesis: spine + full corpus + editorial plan go into ONE prompt. No RAG, no
compression. K3 writes the full magazine (JSON: sections with markdown bodies,
per-claim source attributions, and a `conflicts` list where sources disagreed
with the spine — e.g. Cape Verde vs Uruguay score discrepancy).

Images: per section, query octen /image-search (topic=general), then K3 *looks*
at the candidates (native vision) and picks/captions only photos whose visual
content matches the claim: right jersey, right match context, real photo vs
graphic. Optionally does a second hop image-by-image search from the best pick.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from .clients import KimiClient, OctenClient, approx_tokens, strip_md_links

SYNTH_SYSTEM = """你是《2026 美加墨世界杯全回顾》的主编，用中文写作，风格是体育特稿：
克制、具体、有画面感，拒绝空话。

硬性规则：
1. 所有比分、进球者、日期、场馆必须与 <spine> 完全一致。若某来源与 spine 冲突，
   以 spine 为准，并把冲突记录到 conflicts 数组（注明来源 URL、来源的说法、正确事实）。
2. 每个关键事实句尾用 [n] 标注来源编号（对应给出的 source 列表）。
3. 每个 section 输出 800-1500 字 markdown，含一个"高光时刻"引用块。
4. 只输出 JSON：{"sections":[{"id","title","body_md","pull_quote","image_brief"}],
   "conflicts":[...], "stats_callouts":[{"label","value","context"}]}
   其中 image_brief 是给图片检索的一句英文描述（具体到人物/事件/场景）。
不要输出 markdown 代码块围栏。"""


SYNTH_SYSTEM_EN = """You are the editor-in-chief of "2026 FIFA World Cup — The Complete
Recap", writing natively in English in the register of a premium sports feature
(The Athletic / The Players' Tribune): restrained, concrete, cinematic. No filler.

Hard rules:
1. Every score, scorer, date and venue MUST agree with <spine>. When a source conflicts
   with the spine, the spine wins — record it in the `conflicts` array (source URL, the
   source's claim, the correct fact), all in English.
2. End every key factual sentence with a [n] marker matching the given source list.
3. Each section: 500-900 words of markdown, including one "highlight moment" blockquote.
4. Output ONLY JSON: {"sections":[{"id","title","body_md","pull_quote","image_brief"}],
   "conflicts":[...], "stats_callouts":[{"label","value","context"}]}
   image_brief: one concrete English line for image retrieval (person/event/scene).
No markdown code fences."""


def synthesize(kimi: KimiClient, out_dir: Path, plan_path: Path, lang: str = "zh") -> dict:
    suffix = "_en" if lang == "en" else ""
    system = SYNTH_SYSTEM_EN if lang == "en" else SYNTH_SYSTEM
    spine = json.loads((out_dir / "spine.json").read_text())
    corpus = json.loads((out_dir / "corpus.json").read_text())
    plan = yaml.safe_load(plan_path.read_text())

    parts = [f"<spine>\n{json.dumps(spine, ensure_ascii=False)}\n</spine>",
             f"<editorial_plan>\n{yaml.safe_dump(plan, allow_unicode=True)}\n</editorial_plan>"]
    src_index, n = [], 0
    for sid, pages in corpus.items():
        for p in pages:
            n += 1
            src_index.append(f"[{n}] {p['url']}")
            parts.append(f"<source id='{n}' section='{sid}' url='{p['url']}' "
                         f"title='{(p.get('title') or '')[:120]}'>\n{strip_md_links(p['text'])}\n</source>")
    parts.append("<source_list>\n" + "\n".join(src_index) + "\n</source_list>")

    prompt = "\n\n".join(parts)
    total = approx_tokens(prompt)
    print(f"synthesis prompt ≈ {total:,} tok across {n} sources  <-- the dashboard headline number")

    raw = kimi.chat(
        [{"role": "system", "content": system},
         {"role": "user", "content": prompt}],
        max_tokens=96000, response_json=True,
    )
    try:
        report = json.loads(raw)
    except json.JSONDecodeError:
        report = {"_parse_error": True, "_raw": raw[:2000], "sections": []}
    report["_meta"] = {"prompt_tokens_approx": total, "n_sources": n}
    (out_dir / f"report{suffix}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"report -> {out_dir/f'report{suffix}.json'}  ({len(report.get('sections', []))} sections, "
          f"{len(report.get('conflicts', []))} conflicts flagged)")
    return report


AUDIT_PROMPT = """请逐张审查以下候选图片是否匹配这段图注需求：
"{brief}"

对每张图判断：(a) 画面主体是否正确（人物/球队/球衣颜色与号码/场景）；
(b) 是否为真实比赛照片而非图表、截图、拼图或错误赛事；(c) 清晰度是否可用。
只输出 JSON: {{"picks":[{{"index":候选序号,"caption":"中文图注","confidence":0-1,
"visual_evidence":"你在画面里看到的判断依据"}}], "rejects":[{{"index":序号,"reason":"..."}}]}}
最多选 2 张，全部不合格就 picks 留空。"""


# hard freshness wall: media published before the tournament kicked off
# (2026-06-11) cannot be "this World Cup" footage
EVENT_START = "2026-06-11T00:00:00Z"


def _fresh(item: dict) -> bool:
    """True unless the item carries a publish date older than the event."""
    ts = str(item.get("time_published") or "")
    return not ts or ts >= EVENT_START


def _ensure_hires(octen: OctenClient, picks: list, out_dir: Path, min_w: int = 700) -> None:
    """Every pick must have an original that actually downloads as a real image
    ≥ min_w wide. If not, second-hop image_ref search finds a larger copy of
    the SAME photo (no re-audit needed) and swaps the URL in place."""
    import hashlib
    from .clients import fetch_image
    assets = out_dir / "assets"
    assets.mkdir(exist_ok=True)
    cache = lambda u: assets / (hashlib.sha1(u.encode()).hexdigest()[:16] + ".jpg")
    for p in picks:
        if p.get("image_url") and fetch_image(p["image_url"], cache(p["image_url"]), min_w=min_w):
            continue
        ref = p.get("thumbnail") or p.get("image_url")
        try:
            alts = octen.image_search("", topic="general", count=6, image_ref=ref)
        except Exception:
            alts = []
        for a in sorted(alts, key=lambda a: -(a.get("width") or 0)):
            au = a.get("url")
            if not au or (a.get("width") or 0) < min_w:
                continue
            if fetch_image(au, cache(au), min_w=min_w):
                print(f"  [hires] upgraded {p.get('width')}px -> {a.get('width')}px via image_ref")
                p["image_url"], p["width"], p["height"] = au, a.get("width"), a.get("height")
                break


AUDIT_PROMPT_EN = """Review each candidate image against this caption brief:
"{brief}"

For each image judge: (a) correct subject (people / team / kit colour & number / scene);
(b) a real match photograph — not a chart, screenshot, collage or the wrong tournament;
(c) usable sharpness. Output ONLY JSON:
{{"picks":[{{"index":<candidate #>,"caption":"English photo caption","confidence":0-1,
"visual_evidence":"what you can actually see that proves the match"}}],
"rejects":[{{"index":<#>,"reason":"..."}}]}}
Pick at most 2; leave picks empty if none qualify."""


def select_images(octen: OctenClient, kimi: KimiClient, out_dir: Path,
                  per_section_candidates: int = 5, lang: str = "zh") -> dict:
    suffix = "_en" if lang == "en" else ""
    audit_prompt = AUDIT_PROMPT_EN if lang == "en" else AUDIT_PROMPT
    report = json.loads((out_dir / f"report{suffix}.json").read_text())
    picked: dict[str, list[dict]] = {}

    def _one(sec: dict) -> tuple[str, str, list[dict]]:
        brief = sec.get("image_brief") or sec.get("title", "")
        cands = octen.image_search(brief, topic="general", count=per_section_candidates)
        cands = [c for c in cands if _fresh(c)]  # drop pre-tournament photos outright
        # high-res first: K3 audits the same set, but picks favor printable images
        cands.sort(key=lambda c: (c.get("width") or 0) * (c.get("height") or 0), reverse=True)
        if not cands:
            return sec["id"], f"[{sec['id']}] 0 candidates", []

        content = [KimiClient.text_part(audit_prompt.format(brief=brief))]
        for i, c in enumerate(cands):
            content.append(KimiClient.text_part(f"候选 {i}: 来源 {c.get('source_page','?')} "
                                                f"标题 {c.get('title','')}"))
            content.append(KimiClient.image_part(c.get("thumbnail") or c.get("url")))

        try:
            raw = kimi.chat([{"role": "user", "content": content}],
                            max_tokens=8000, response_json=True)
            audit = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            audit = {"picks": []}
        except Exception as e:  # one bad section must not kill the stage
            audit = {"picks": []}
            return sec["id"], f"!! [{sec['id']}] vision audit failed: {e}", []

        sec_picks = []
        for p in audit.get("picks", []):
            idx = p.get("index")
            if not isinstance(idx, int) or not (0 <= idx < len(cands)):
                continue
            c = cands[idx]
            sec_picks.append({
                # 渲染层：原图优先（更清晰），thumbnail 兜底；均回链来源页
                "published": c.get("time_published"),
                "image_url": c.get("url"),
                "width": c.get("width"), "height": c.get("height"),
                "thumbnail": c.get("thumbnail") or c.get("url"),
                "source_page": c.get("source_page") or c.get("url"),
                "caption": p.get("caption", ""),
                "visual_evidence": p.get("visual_evidence", ""),  # dashboard 展示"模型看到了什么"
                "confidence": p.get("confidence"),
            })
        if not octen.dry_run:
            _ensure_hires(octen, sec_picks, out_dir)
        return sec["id"], f"[{sec['id']}] {len(cands)} candidates -> {len(sec_picks)} picked", sec_picks

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=5) as ex:  # sections audit in parallel
        for sid, msg, sec_picks in ex.map(_one, report.get("sections", [])):
            picked[sid] = sec_picks
            print(msg)

    (out_dir / f"images{suffix}.json").write_text(json.dumps(picked, ensure_ascii=False, indent=2))
    return picked


VIDEO_AUDIT = """You curated YouTube clips for a POST-tournament 2026 World Cup recap
(tournament ran 2026-06-11 to 2026-07-19). Against <facts> (knockout results + awards),
flag any clip that is NOT actual footage/coverage of THIS tournament:
(a) contradicts the 2026 results; (b) older World Cups (2014/2018/2022);
(c) video-game simulations; (d) pre-tournament previews/draw/squad announcements;
(e) CLUB football content (transfers, Champions League, league goals, Ballon d'Or,
career compilations) — a clip merely featuring the right player is NOT enough;
(f) published date (if given) before 2026-06-11.
Output ONLY JSON: {"drop":["<url>", ...]} — empty list if all clips are fine."""


def _audit_videos(kimi: KimiClient, picked: dict, out_dir: Path) -> None:
    """One K3 text pass: drop stale/wrong-era clips. Better a missing clip
    than a 2014 highlight in a 2026 recap."""
    spine = json.loads((out_dir / "spine.json").read_text())
    facts = {"knockout": (spine.get("matches") or [])[-16:], "awards": spine.get("awards")}
    listing = [{"url": v.get("source_page"), "title": v.get("title"),
                "author": v.get("author"), "duration_s": v.get("duration"),
                "published": v.get("published")}
               for vl in picked.values() for v in vl]
    try:
        raw = kimi.chat([{"role": "user", "content": VIDEO_AUDIT + "\n<facts>\n"
                          + json.dumps(facts, ensure_ascii=False) + "\n</facts>\n<clips>\n"
                          + json.dumps(listing, ensure_ascii=False) + "\n</clips>"}],
                        max_tokens=8000, response_json=True)
        drop = set(json.loads(raw).get("drop") or [])
    except Exception as e:
        print(f"  !! video audit skipped: {e}")
        return
    if drop:
        for sid in picked:
            kept = [v for v in picked[sid] if v.get("source_page") not in drop]
            if len(kept) < len(picked[sid]):
                print(f"  [audit] [{sid}] dropped {len(picked[sid]) - len(kept)} stale clip(s)")
            picked[sid] = kept


def select_videos(octen: OctenClient, out_dir: Path, per_section: int = 2,
                  lang: str = "zh", kimi: KimiClient | None = None) -> dict:
    suffix = "_en" if lang == "en" else ""
    """Stage 4b — per-section highlight clips via octen /video-search (beta).
    Rank order is trusted (no K3 audit needed): queries are event-anchored
    English briefs written by K3 during synth."""
    report = json.loads((out_dir / f"report{suffix}.json").read_text())
    picked: dict[str, list[dict]] = {}
    for sec in report.get("sections", []):
        brief = sec.get("image_brief") or sec.get("title", "")
        try:
            vids = octen.video_search(f"{brief} highlights", count=6,
                                      start_time=EVENT_START)
        except Exception as e:
            print(f"  !! [{sec['id']}] video search failed: {e}")
            vids = []
        # belt over the API-side wall: drop anything with a pre-event date
        good = [v for v in vids if v.get("cover_url") and _fresh(v)]
        picked[sec["id"]] = [{
            "title": v.get("title"), "cover": v.get("cover_url"),
            "source_page": v.get("source_page") or v.get("url"),
            "duration": v.get("duration_seconds"), "author": v.get("authors"),
            "published": v.get("time_published"),
        } for v in good[:per_section]]
        print(f"[{sec['id']}] {len(vids)} videos -> {len(picked[sec['id']])} picked")
    if kimi is not None and not kimi.dry_run and any(picked.values()):
        _audit_videos(kimi, picked, out_dir)
    (out_dir / "videos.json").write_text(json.dumps(picked, ensure_ascii=False, indent=2))
    return picked


TRANSLATE_SYSTEM = """你是体育特稿的中译英译者（风格对标 The Athletic / The Players' Tribune）。
把 JSON 里的中文内容翻译成地道英文，规则：
1. 保持 JSON 结构与所有 key 不变，只翻译值；数字、日期、URL、[n] 引用标记原样保留。
2. report.sections[].body_md 是 markdown：保留格式与 [n] 上标；title/pull_quote 要有杂志味。
3. conflicts / stats_callouts 的 label、value、context、source_claim、correct_fact 全部翻译，
   value 里的队名/人名用英文通行写法。
4. images 里的 caption / visual_evidence 翻成英文图注风格。
只输出 JSON 对象 {"report": {...}, "images": {...}}，不要解释。"""


def translate_report(kimi: KimiClient, out_dir: Path) -> None:
    """Stage i18n — K3 translates the magazine + captions to English."""
    report = json.loads((out_dir / "report.json").read_text())
    images = json.loads((out_dir / "images.json").read_text()) if (out_dir / "images.json").exists() else {}
    user = json.dumps({"report": report, "images": images}, ensure_ascii=False)
    print(f"  translate prompt ≈ {approx_tokens(user):,} tok")
    raw = kimi.chat([{"role": "system", "content": TRANSLATE_SYSTEM},
                     {"role": "user", "content": user}],
                    max_tokens=96000, response_json=True)
    data = json.loads(raw)
    rep = data.get("report") or {}
    rep["_meta"] = report.get("_meta", {})
    (out_dir / "report_en.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2))
    (out_dir / "images_en.json").write_text(
        json.dumps(data.get("images") or images, ensure_ascii=False, indent=2))
    print(f"translated -> report_en.json ({len(rep.get('sections', []))} sections), images_en.json")
