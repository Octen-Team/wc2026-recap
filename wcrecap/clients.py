"""API clients for the WC2026 recap pipeline.

- OctenClient: search / extract / image-search (new /image-search contract,
  inputs[] payload, dual-topic capable; here we use topic=general for editorial
  photos and topic=design only when building the demo frontend itself).
- KimiClient: OpenAI-compatible chat client for kimi-k3 via OpenRouter
  (moonshotai/kimi-k3, 1M ctx, vision; direct Moonshot usable via KIMI_BASE_URL).

All clients honor dry_run: they return canned shapes without network calls so
the full pipeline is testable without keys.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field

import requests

OCTEN_SEARCH_URL = os.environ.get("OCTEN_SEARCH_URL", "https://api.octen.ai/search")
OCTEN_EXTRACT_URL = os.environ.get("OCTEN_EXTRACT_URL", "https://api.octen.ai/extract")
# NOTE: working path is /image-search (NOT /v1/image-search, which 404s).
OCTEN_IMAGE_URL = os.environ.get("OCTEN_IMAGE_URL", "https://api.octen.ai/image-search")
OCTEN_VIDEO_URL = os.environ.get("OCTEN_VIDEO_URL", "https://api.octen.ai/video-search")
KIMI_BASE_URL = os.environ.get("KIMI_BASE_URL", "https://openrouter.ai/api/v1")
KIMI_MODEL = os.environ.get("KIMI_MODEL", "moonshotai/kimi-k3")


def _retry(fn, tries=3, backoff=2.0):
    last = None
    for i in range(tries):
        try:
            return fn()
        except requests.HTTPError as e:
            last = e
            code = e.response.status_code if e.response is not None else 0
            if code in (429, 500, 502, 503):
                time.sleep(backoff * (2**i))
                continue
            raise
        except requests.RequestException as e:
            last = e
            time.sleep(backoff * (2**i))
    raise last


@dataclass
class OctenClient:
    api_key: str = field(default_factory=lambda: os.environ.get("OCTEN_API_KEY", ""))
    dry_run: bool = False

    def _post(self, url: str, payload: dict) -> dict:
        def go():
            r = requests.post(
                url,
                headers={"x-api-key": self.api_key, "Content-Type": "application/json"},
                data=json.dumps(payload),
                timeout=60,
            )
            r.raise_for_status()
            return r.json()

        return _retry(go)

    # ---- web search (fan-out). Results at data.results[], snippet in `highlight`.
    def search(self, query: str, count: int = 10) -> list[dict]:
        if self.dry_run:
            return [
                {"url": f"https://example.com/{abs(hash(query)) % 1000}/{i}",
                 "title": f"[dry] {query} #{i}", "highlight": "…"}
                for i in range(min(count, 3))
            ]
        data = self._post(OCTEN_SEARCH_URL, {"query": query, "count": count})
        return (data.get("data") or {}).get("results") or []

    # ---- full-text extract. Real contract: data.results[] with per-result
    #      status success|failed; body lives in `full_content` (markdown).
    #      Normalized here to {url, title, text} so pipeline code stays simple.
    def extract(self, url: str) -> dict:
        if self.dry_run:
            return {"url": url, "title": "[dry] page", "text": f"dry-run body for {url} " * 40}
        data = self._post(OCTEN_EXTRACT_URL, {"urls": [url]})
        results = (data.get("data") or {}).get("results") or []
        page = results[0] if results else {}
        if page.get("status") == "failed":
            return {"url": url, "title": page.get("title"), "text": ""}
        return {"url": url, "title": page.get("title"), "text": page.get("full_content") or ""}

    # ---- image search (contract: inputs[], topic, count). Real results carry
    #      url (direct image), thumbnail (cdn.octen.ai proxy), source_page,
    #      title, description, width/height, time_published.
    def image_search(self, query: str, topic: str = "general", count: int = 5,
                     image_ref: str | None = None) -> list[dict]:
        if self.dry_run:
            return [{"url": f"https://img.example.com/{i}.jpg",
                     "thumbnail": f"https://img.example.com/t{i}.jpg",
                     "title": f"[dry] {query} #{i}",
                     "source_page": f"https://example.com/article/{i}",
                     "topic": topic} for i in range(min(count, 3))]
        inputs: list[dict] = []
        if query:
            inputs.append({"type": "text", "data": query[:500]})
        if image_ref:  # second-hop image-by-image search after K3 picks a photo
            inputs.append({"type": "image", "url": image_ref})
        data = self._post(OCTEN_IMAGE_URL, {"inputs": inputs, "topic": topic, "count": count})
        results = (data.get("data") or {}).get("results") or data.get("results") or []
        for r in results:
            r["topic"] = topic
        return results


    # ---- video search (beta; text input only). Results carry title, url,
    #      source_page, cover_url, duration_seconds, authors, match_segment.
    def video_search(self, query: str, count: int = 5,
                     start_time: str | None = None) -> list[dict]:
        if self.dry_run:
            return [{"title": f"[dry] {query} #{i}", "url": f"https://v.example.com/{i}",
                     "source_page": f"https://example.com/watch/{i}",
                     "cover_url": f"https://img.example.com/v{i}.jpg",
                     "duration_seconds": 60 + i} for i in range(min(count, 2))]
        payload: dict = {"inputs": [{"type": "text", "data": query[:500]}], "count": count}
        if start_time:  # hard recency wall at the API layer
            payload["start_time"] = start_time
        data = self._post(OCTEN_VIDEO_URL, payload)
        return (data.get("data") or {}).get("results") or []


@dataclass
class KimiClient:
    api_key: str = field(default_factory=lambda: os.environ.get("OPENROUTER_API_KEY")
                         or os.environ.get("MOONSHOT_API_KEY", ""))
    model: str = KIMI_MODEL
    dry_run: bool = False

    def chat(self, messages: list[dict], max_tokens: int = 32000,
             response_json: bool = False) -> str:
        if self.dry_run:
            if response_json:
                return json.dumps({"dry_run": True})
            return "[dry-run] K3 synthesis placeholder.\n"
        payload: dict = {"model": self.model, "messages": messages, "max_tokens": max_tokens}
        if response_json:
            payload["response_format"] = {"type": "json_object"}

        def go():
            r = requests.post(
                f"{KIMI_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}",
                         "Content-Type": "application/json"},
                data=json.dumps(payload),
                timeout=1800,  # 1M-ctx prefill + always-on thinking can take minutes
            )
            if not r.ok:
                print(f"  !! kimi http {r.status_code}: {r.text[:500]}")
            r.raise_for_status()
            return r.json()

        data = _retry(go, tries=2)
        choice = (data.get("choices") or [{}])[0]
        content = (choice.get("message") or {}).get("content")
        if content is None:  # e.g. reasoning ate max_tokens, or upstream filter
            print(f"  !! kimi returned empty content (finish_reason={choice.get('finish_reason')})")
            return ""
        return content

    @staticmethod
    def image_part(url: str) -> dict:
        return {"type": "image_url", "image_url": {"url": url}}

    @staticmethod
    def text_part(text: str) -> dict:
        return {"type": "text", "text": text}


def fetch_image(url: str, dest, min_w: int = 320, max_w: int = 1600):
    """Download url to dest and validate it is a real image at least min_w
    wide (hotlink blocks often return HTML/placeholder bodies with HTTP 200).
    Downscales anything wider than max_w. Returns (w, h) or None; dest is
    removed on any failure so a corrupt file can never be reused."""
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200 or len(r.content) < 4000:
            return None
        dest.write_bytes(r.content)
        from PIL import Image
        im = Image.open(dest)
        im.load()
        if im.width < min_w:
            dest.unlink(missing_ok=True)
            return None
        if im.width > max_w:
            im = im.resize((max_w, int(im.height * max_w / im.width)))
            im.convert("RGB").save(dest, "JPEG", quality=86)
            return max_w, im.height
        return im.size
    except Exception:
        try:
            dest.unlink(missing_ok=True)
        except OSError:
            pass
        return None


def strip_md_links(text: str) -> str:
    """Drop markdown image/link URLs before prompt assembly. URLs carry no
    facts but are token-dense (wiki pages shrink ~33%+); anchor text stays."""
    import re
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    return re.sub(r"\n{3,}", "\n\n", text)


def approx_tokens(text: str) -> int:
    """Cheap bilingual token estimate: CJK chars ~1 tok, else chars/4."""
    cjk = sum(1 for c in text if "\u4e00" <= c <= "\u9fff")
    other = len(text) - cjk
    return cjk + other // 4
