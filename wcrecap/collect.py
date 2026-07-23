"""Stage 2 — broad fan-out collection. Deliberately NO triage / rerank / chunking.

The demo thesis: with a strong 1M-ctx model, broad search + full-text dump
beats narrow search + compression. We fan out every query in plan/sections.yaml,
extract full pages, dedupe by URL, and pack up to the token budget. The only
filtering is a light boilerplate strip and per-section page caps.
"""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from .clients import OctenClient, approx_tokens

BOILERPLATE_PAT = re.compile(
    r"(cookie|subscribe|newsletter|sign in|follow us|all rights reserved"
    r"|免责声明|关注我们|扫码|下载客户端|返回顶部)",
    re.I,
)


def _strip_boilerplate(text: str) -> str:
    lines = [l for l in text.splitlines()
             if len(l.strip()) > 1 and not BOILERPLATE_PAT.search(l)]
    return "\n".join(lines)


def _expand_queries(section: dict) -> list[str]:
    qs = list(section.get("search_queries") or [])
    tpl = section.get("per_group_template")
    if tpl:
        for g in "ABCDEFGHIJKL":
            qs.append(tpl["search"].format(G=g))
        qs += section.get("extra_queries") or []
    return qs


def collect(octen: OctenClient, plan_path: Path, out_dir: Path,
            results_per_query: int = 8) -> dict:
    plan = yaml.safe_load(plan_path.read_text())
    budget = int(plan["meta"].get("token_budget_total", 700_000))
    per_cap = int(plan["meta"].get("per_section_extract_cap", 12))

    corpus: dict[str, list[dict]] = {}
    seen_urls: set[str] = set()
    used_tokens = 0

    for section in plan["sections"]:
        sid = section["id"]
        corpus[sid] = []
        queries = _expand_queries(section)
        print(f"[{sid}] {len(queries)} queries")

        # fan the searches out in parallel (order-preserving), dedupe after
        with ThreadPoolExecutor(max_workers=8) as ex:
            batches = list(ex.map(lambda q: octen.search(q, count=results_per_query), queries))
        hits: list[dict] = []
        for batch in batches:
            for r in batch:
                url = r.get("url")
                if url and url not in seen_urls:
                    seen_urls.add(url)
                    hits.append(r)

        # extract candidates in parallel; budget/caps applied in rank order after
        cand = hits[: per_cap * 2]
        with ThreadPoolExecutor(max_workers=8) as ex:
            pages = list(ex.map(lambda r: octen.extract(r["url"]), cand))
        for r, page in zip(cand, pages):
            if len(corpus[sid]) >= per_cap or used_tokens >= budget:
                break
            text = _strip_boilerplate(page.get("text") or "")
            tok = approx_tokens(text)
            if tok < 100:
                continue
            corpus[sid].append({"url": r["url"], "title": page.get("title") or r.get("title"),
                                "tokens": tok, "text": text})
            used_tokens += tok

        print(f"  -> {len(corpus[sid])} pages, running total ≈ {used_tokens:,} tok")
        if used_tokens >= budget:
            print("  !! token budget reached, stopping collection")
            break

    manifest = {"total_tokens": used_tokens, "total_pages": sum(len(v) for v in corpus.values()),
                "budget": budget, "sections": {k: len(v) for k, v in corpus.items()}}
    (out_dir / "corpus.json").write_text(json.dumps(corpus, ensure_ascii=False))
    (out_dir / "corpus_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print(f"corpus: {manifest['total_pages']} pages ≈ {used_tokens:,} tok -> corpus.json")
    return manifest
