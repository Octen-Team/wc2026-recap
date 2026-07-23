"""Stage 5c — end-to-end model-generated frontend: K3 writes the whole page.
Stage 5d (refine3) — K3 *looks at* screenshots of its own render and fixes
layout bugs it can see (self-refine loop with visual feedback).

Demo narrative: "from retrieval to frontend, everything is model-generated."
K3 receives the magazine JSON (report), the match spine, the vision-audited
image picks and video picks, plus design tokens distilled from octen-design
references — and returns ONE self-contained HTML file.

Trade-off vs render_v2.py (deterministic template): styling drifts run to run
and malformed output is possible, so we validate before writing and keep
recap_v2.html as the stable fallback for live demos.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .clients import KimiClient, approx_tokens

K3_RENDER_SYSTEM = """你是顶级前端设计师 + 体育特稿美编。把给你的 JSON 数据渲染成一个
完整、可直接打开的单文件 HTML 杂志页（中文，lang="zh"）。

设计基准（提炼自真实产品的设计参考，请遵循其气质但自行发挥布局创意）：
- The Players' Tribune：暗色照片主导的体育特稿，全出血英雄图，大号衬线标题压图，
  留白充足（底色 #0b0d10 一族，正文衬线 Noto Serif SC，UI 无衬线 Inter）
- Linear / Basedash：近黑数据卡（#0f1011），16px 圆角，1px 细边框 rgba(255,255,255,.08)，
  大等宽数字 + 13px 灰标签（#8a8f98），点缀色可用绯红 #e11d48 与天青 #7dd3fc

硬性要求：
1. 单文件：所有 CSS/JS 内联；外部资源只允许 Google Fonts 和数据里给的图片/视频封面 URL。
2. 必须包含（形式自定，鼓励比参考更有创意）：
   a. 小组赛比分滚动条（groups 阶段比赛，可加国旗 emoji）
   b. 英雄区：用 hero_image 大图 + 主标题《2026 美加墨世界杯全回顾》
   c. 数据仪表：必须拆成两个视觉独立的区块，各带 mono 小节标签——
      ENGINE ROOM（只放 _meta 的 token 数、来源数、冲突更正数三张管线卡）与
      MATCH FACTS（只放 stats_callouts 赛事数据，统一"大数值→短标签→一行 context"
      卡片栅格，等高对齐，最多 6 张）；两类数据严禁混排
   d. 淘汰赛对阵树：从 matches 里 Quarterfinal/Semifinal/Final/Third place 各场
      比分推断胜者并高亮（注意平局看括号里点球；加时/点球做成小徽章），冠军要有醒目呈现
   e. 每个 section：标题、pull_quote 引用块、body_md 正文（把 markdown 转成 HTML，
      [n] 引用渲染成上标）、该 section 的配图（img 用 image_url，onerror 回退 thumbnail，
      图注 + visual_evidence 一并展示）和视频卡（cover 封面 + ▶ 徽标 + 时长，链到 source_page）
   f. 来源冲突对账区（conflicts 数组完整呈现）
   g. 页脚注明：内容与本页面均由 Kimi K3 生成 · 检索 Octen · 单次 1M 上下文直灌
   h. 页头左上角品牌固定为 "KIMI·K3 × Octen"（中文版后缀"搜索"，英文版后缀 "Search"，
      × 用点缀色）——突出页面由 K3 + Octen 组合能力驱动
3. 动效自选但要克制可用：滚动显现、数字滚动、悬停反馈皆可；必须尊重
   prefers-reduced-motion；无 JS 时内容必须完整可见。
4. 移动端响应式。
5. 输出规则：只输出 HTML 本身，从 <!doctype html> 开始到 </html> 结束，
   不要任何解释、不要 markdown 代码围栏。"""


REFINE_SYSTEM = """你是前端排版医生。用户报告你上一轮生成的杂志页"图和视频的排版还有很多错位"。
给你两样东西：(1) 页面完整 HTML 源码；(2) 页面真实渲染截图（从上到下顺序切段）。

任务：亲眼检查截图，找出并修复所有排版问题，重点：
- 图片纵横比与容器不符导致的拉伸/裁切错误、figure 与图注错位或溢出
- 视频卡封面变形、卡片栅格断行错位、卡片高度不齐
- 元素重叠、间距失衡、文字与媒体挤压、水平溢出出现横向滚动条
- 对阵树/数据卡在窄列的换行错位
约束：保持文字内容、配色气质、板块结构不变——只动排版相关的 HTML 结构与 CSS；
媒体统一用 aspect-ratio + object-fit 约束比例；保持单文件、无外部 JS 库、
prefers-reduced-motion 与无 JS 可见性不回退。
输出规则：只输出修复后的完整 HTML，从 <!doctype html> 到 </html>，不要解释。"""


def refine_k3(kimi: KimiClient, out_dir: Path) -> Path:
    """Feed K3 its own rendered page (screenshots) + source; write fixed HTML."""
    import base64

    src = (out_dir / "recap_k3.html").read_text()
    shots = sorted((out_dir / "shots_k3").glob("seg*.jpg"))
    if not shots:
        raise RuntimeError("no screenshots in out/shots_k3/ — capture the render first")

    feedback = ""
    fb = out_dir / "refine_feedback.txt"
    if fb.exists():
        feedback = f"\n\n用户的具体反馈（最高优先级，逐条落实）：\n{fb.read_text()}"

    content = [KimiClient.text_part(
        f"<html_source>\n{src}\n</html_source>\n以下是这份 HTML 的真实渲染截图，"
        f"共 {len(shots)} 段，从页面顶部到底部依次排列：{feedback}")]
    for p in shots:
        b64 = base64.b64encode(p.read_bytes()).decode()
        content.append(KimiClient.image_part(f"data:image/jpeg;base64,{b64}"))

    print(f"  refine prompt ≈ {approx_tokens(src):,} tok html + {len(shots)} screenshots")
    raw = kimi.chat([{"role": "system", "content": REFINE_SYSTEM},
                     {"role": "user", "content": content}], max_tokens=96000)
    page = _fence_strip(raw)
    if not (page.lower().startswith("<!doctype") and "</html>" in page.lower()):
        (out_dir / "recap_k3.refine.raw.txt").write_text(raw)
        raise RuntimeError("K3 refine returned malformed HTML; raw saved")
    (out_dir / "recap_k3.v1.html").write_text(src)  # keep the pre-refine version
    out = out_dir / "recap_k3.html"
    out.write_text(page)
    print(f"refined (K3 self-fix) -> {out}  ({len(page):,} chars, v1 backed up)")
    return out


def _fence_strip(raw: str) -> str:
    m = re.search(r"<!doctype html.*</html>", raw, re.I | re.S)
    if m:
        return m.group(0)
    raw = re.sub(r"^```(?:html)?\s*|\s*```$", "", raw.strip())
    return raw


def render_k3(kimi: KimiClient, out_dir: Path, lang: str = "zh") -> Path:
    suffix = "_en" if lang == "en" else ""
    report = json.loads((out_dir / f"report{suffix}.json").read_text())
    spine = json.loads((out_dir / "spine.json").read_text())
    img_file = out_dir / f"images{suffix}.json"
    if not img_file.exists():
        img_file = out_dir / "images.json"
    images = json.loads(img_file.read_text()) if img_file.exists() else {}
    videos = json.loads((out_dir / "videos.json").read_text()) if (out_dir / "videos.json").exists() else {}

    hero = next((p[0] for p in images.values() if p), {})
    payload = {
        "report": report,
        "matches": spine.get("matches"),
        "awards": spine.get("awards"),
        "images_by_section": images,
        "videos_by_section": videos,
        "hero_image": {"image_url": hero.get("image_url"),
                       "thumbnail": hero.get("thumbnail")},
    }
    lang_note = ("" if lang == "zh" else
                 "\n本页为英文版：html lang=\"en\"，全部 UI 文案与正文用给定的英文数据，"
                 "主标题用 \"2026 FIFA World Cup — The Complete Recap\"。")
    user = f"<data>\n{json.dumps(payload, ensure_ascii=False)}\n</data>{lang_note}\n请输出完整 HTML。"
    print(f"  k3-render prompt ≈ {approx_tokens(user):,} tok")

    raw = kimi.chat(
        [{"role": "system", "content": K3_RENDER_SYSTEM},
         {"role": "user", "content": user}],
        max_tokens=96000,
    )
    page = _fence_strip(raw)
    ok = page.lower().startswith("<!doctype") and "</html>" in page.lower()
    if not ok:
        (out_dir / f"recap_k3{suffix}.raw.txt").write_text(raw)
        raise RuntimeError(f"K3 returned malformed HTML ({len(raw)} chars); "
                           f"raw saved to recap_k3{suffix}.raw.txt")
    out = out_dir / f"recap_k3{suffix}.html"
    out.write_text(page)
    print(f"rendered (K3-generated) -> {out}  ({len(page):,} chars)")
    return out
