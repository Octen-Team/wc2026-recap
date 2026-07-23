"""CLI: python -m wcrecap.cli <stage> [--dry-run]

Stages: spine | collect | synth | images | render | all
Env:    OCTEN_API_KEY, OPENROUTER_API_KEY (KIMI_MODEL / *_URL overridable)
"""
from __future__ import annotations

import argparse
from pathlib import Path

from .clients import KimiClient, OctenClient
from .collect import collect
from .process_page import render_process
from .render import render
from .render_k3 import refine_k3, render_k3
from .render_v2 import render_v2
from .spine import build_spine
from .synthesize import select_images, select_videos, synthesize, translate_report

ROOT = Path(__file__).resolve().parent.parent
PLAN = ROOT / "plan" / "sections.yaml"
OUT = ROOT / "out"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["spine", "collect", "synth", "images", "videos",
                                      "translate", "render", "render2", "render3",
                                      "refine3", "process", "report", "all"])
    ap.add_argument("--dry-run", action="store_true", help="no network / no keys needed")
    ap.add_argument("--budget", type=int, help="override token budget")
    ap.add_argument("--lang", choices=["en", "zh"], default="en",
                    help="output language (default: en)")
    args = ap.parse_args()

    OUT.mkdir(exist_ok=True)
    if not args.dry_run and args.stage not in ("render", "render2", "process", "report"):
        import os
        missing = []
        if not os.environ.get("OCTEN_API_KEY"):
            missing.append(("OCTEN_API_KEY", "https://octen.ai (search/extract/image/video)"))
        if not (os.environ.get("OPENROUTER_API_KEY") or os.environ.get("MOONSHOT_API_KEY")):
            missing.append(("OPENROUTER_API_KEY", "https://openrouter.ai (kimi-k3, 1M ctx)"))
        if missing:
            lines = [f"  {k}   <- get one at {where}" for k, where in missing]
            fix = "\n".join(f'  export {k}="<your-key>"' for k, _ in missing)
            raise SystemExit("Missing API keys:\n" + "\n".join(lines)
                             + "\n\nConfigure, then retry:\n" + fix
                             + "\n\nOr smoke-test the pipeline without keys:\n"
                             + "  python3 -m wcrecap.cli all --dry-run")
    if args.stage == "all" and not args.dry_run:
        print("== full pipeline: ~35 min wall clock (dominated by two 1M-ctx K3 "
              "generations), roughly $8-10 in K3 tokens + Octen credits ==\n"
              "== outputs: out/recap_text.html + out/recap_full.html ==")
    octen = OctenClient(dry_run=args.dry_run)
    kimi = KimiClient(dry_run=args.dry_run)

    if args.stage == "report":
        # regenerate the two final HTML reports from existing artifacts only
        suffix = "_en" if args.lang == "en" else ""
        needed = OUT / f"report{suffix}.json"
        if not needed.exists():
            raise SystemExit(
                f"No artifacts found ({needed} missing).\n"
                f"Run the full pipeline first:\n"
                f"  python3 -m wcrecap.cli all --lang {args.lang}")
        print("== report-only: regenerating out/recap_text.html + out/recap_full.html "
              "from existing artifacts (no API calls) ==")
        render(OUT, lang=args.lang, text_only=True)
        render_v2(OUT, lang=args.lang)
        return

    if args.stage == "all":
        # spine ∥ collect (independent), then synth, then images ∥ videos, then renders.
        # critical path = the two 1M-ctx K3 generations; everything else overlaps.
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as ex:
            print("\n=== stage: spine ∥ collect ===")
            f1 = ex.submit(build_spine, octen, kimi, OUT)
            f2 = ex.submit(collect, octen, PLAN, OUT)
            f1.result(), f2.result()
        print("\n=== stage: synth ===")
        synthesize(kimi, OUT, PLAN, lang=args.lang)
        with ThreadPoolExecutor(max_workers=2) as ex:
            print("\n=== stage: images ∥ videos ===")
            f1 = ex.submit(select_images, octen, kimi, OUT, 5, args.lang)
            f2 = ex.submit(select_videos, octen, OUT, 2, args.lang, kimi)
            f1.result(), f2.result()
        print("\n=== stage: render + render2 ===")
        render(OUT, lang=args.lang, text_only=True)
        render_v2(OUT, lang=args.lang)
        return

    stages = [args.stage]
    for st in stages:
        print(f"\n=== stage: {st} {'(dry-run)' if args.dry_run else ''} ===")
        if st == "spine":
            build_spine(octen, kimi, OUT)
        elif st == "collect":
            collect(octen, PLAN, OUT)
        elif st == "synth":
            synthesize(kimi, OUT, PLAN, lang=args.lang)
        elif st == "images":
            select_images(octen, kimi, OUT, lang=args.lang)
        elif st == "videos":
            select_videos(octen, OUT, lang=args.lang, kimi=kimi)
        elif st == "translate":
            translate_report(kimi, OUT)
        elif st == "render":
            # the text-search-only control page: never any figures/videos
            render(OUT, lang=args.lang, text_only=True)
        elif st == "render2":
            render_v2(OUT, lang=args.lang)
        elif st == "render3":
            render_k3(kimi, OUT, lang=args.lang)
        elif st == "refine3":
            refine_k3(kimi, OUT)
        elif st == "process":
            render_process(OUT, ROOT)


if __name__ == "__main__":
    main()
