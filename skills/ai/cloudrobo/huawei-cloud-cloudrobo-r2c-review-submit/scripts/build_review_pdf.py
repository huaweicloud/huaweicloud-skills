#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""R2C 厂商评审 PDF 模板渲染器：只读结构化 JSON，版式、字体、转义、链接、分页全部由本文件负责。

用法（任意 cwd，用同一个已装依赖的解释器）：
    python3 <skill>/scripts/build_review_pdf.py --data review.json --out review.pdf

依赖：Python>=3.9 + reportlab + Pillow（环境已装或 pip install reportlab pillow）。
可选 R2C_PYLIBS=/路径 指向含 reportlab/Pillow 的目录（仅当当前解释器缺依赖时补充 sys.path）。
字体：优先 R2C_REVIEW_FONT（分文件时可配 R2C_REVIEW_FONT_BOLD）指向的 TrueType TTC/TTF；
否则按平台候选（macOS Songti.ttc、Linux TrueType NotoSerifSC/NotoSansSC 或 LXGWWenKai 双字重对、
Windows MSYH Regular+Bold 对）自动定位简体常规+粗体双字重；均无则报错并停止，不降级版式。
缺字体、缺字形、超页、超宽、非法链接都会明确报错（退出码 2）并停止写文件。
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

SCHEMA = "r2c-review-pdf/v2"
LEGACY_SCHEMA = "r2c-review-pdf/v1"
MIN_PAGES = 3
MAX_PAGES = 4


class TemplateError(Exception):
    """可操作的模板错误：打印中文说明，退出码 2，不写出 PDF。"""


# ---------------------------------------------------------------------------
# 依赖与字体定位
# ---------------------------------------------------------------------------

def _bootstrap_pylibs() -> Path | None:
    """将调用方配置的依赖目录加入当前进程的模块搜索路径。"""
    candidates: list[Path] = []
    env = os.environ.get("R2C_PYLIBS")
    if env:
        candidates.append(Path(env).expanduser())
    for p in candidates:
        if (p / "reportlab").is_dir():
            sys.path.insert(0, str(p))
            return p
    return None


PYLIBS = _bootstrap_pylibs()

try:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        BaseDocTemplate,
        Flowable,
        Frame,
        PageBreak,
        PageTemplate,
        Paragraph,
        Spacer,
        Table,
        TableStyle,
    )
except ImportError as exc:  # pragma: no cover - 环境错误路径
    raise SystemExit(
        "错误：缺少 reportlab/Pillow，无法渲染。\n"
        "请在当前解释器安装：pip install reportlab pillow；\n"
        "或设 R2C_PYLIBS=/含 reportlab 与 Pillow 的目录 后重试；\n"
        "或改用已装这些依赖的解释器（构建与校验建议用同一个解释器）。\n"
        f"原始错误：{exc}"
    )

PAGE_W, PAGE_H = A4
MARGIN = 18 * mm
BOTTOM_MARGIN = 16 * mm
FOOTER_Y = 12 * mm
FRAME_W = PAGE_W - 2 * MARGIN
FRAME_H = PAGE_H - MARGIN - BOTTOM_MARGIN
FRAME_PAD = 6
INNER_W = FRAME_W - 2 * FRAME_PAD
INNER_H = FRAME_H - 2 * FRAME_PAD

BLUE = HexColor("#1F6FA8")
TEXT = HexColor("#333333")
MUTED = HexColor("#6B6B6B")
CODE = HexColor("#1F3B4D")
FILL_BG = HexColor("#F2F6FA")
FILL_BORDER = HexColor("#D0DDE8")

TONES = {
    "provided": (HexColor("#E8F1F8"), HexColor("#4A90B8"), False),
    "delivered": (HexColor("#E8F5E9"), HexColor("#66BB6A"), False),
    "pending": (HexColor("#FFF3E0"), HexColor("#E8A33D"), False),
    "missing": (HexColor("#F7F7F7"), HexColor("#9E9E9E"), True),
}
DEFAULT_FONT = "/System/Library/Fonts/Supplemental/Songti.ttc"
FONT_REGULAR = "Songti"
FONT_BOLD = "Songti-Bold"

_styles: dict[str, ParagraphStyle] = {}
_face_chars: set[int] = set()


def _infer_bold_sibling(reg_path: Path) -> Path:
    """若显式传入 *-Regular.ttf 等单字重文件，自动匹配同目录 Bold/Medium 伙伴；否则用同一文件。"""
    stem = reg_path.stem
    suffix = reg_path.suffix
    for tag in ("-Regular", "_Regular", "Regular"):
        if stem.endswith(tag):
            prefix = stem[: -len(tag)]
            for weight in ("-Bold", "-SemiBold", "-DemiBold", "-Medium", "Bold", "Medium"):
                cand = reg_path.with_name(f"{prefix}{weight}{suffix}")
                if cand.is_file():
                    return cand
    return reg_path


def _font_candidates() -> tuple[list[tuple[Path, Path]], bool]:
    """返回 ((regular_path, bold_path) 候选列表, 是否为显式环境变量指定)。"""
    env_reg = os.environ.get("R2C_REVIEW_FONT", "").strip()
    env_bold = os.environ.get("R2C_REVIEW_FONT_BOLD", "").strip()
    if env_bold and not env_reg:
        raise TemplateError("设置了 R2C_REVIEW_FONT_BOLD 时，须同时设置 R2C_REVIEW_FONT 指向常规字重文件。")
    if env_reg:
        # 显式覆盖时严格使用指定文件：路径写错或轮廓不符直接报错，不静默退回默认字体导致版式漂移。
        if not env_bold and os.pathsep in env_reg and not Path(env_reg).expanduser().exists():
            parts = [p.strip() for p in env_reg.split(os.pathsep) if p.strip()]
            if len(parts) == 2:
                return [(Path(parts[0]).expanduser(), Path(parts[1]).expanduser())], True
        reg_p = Path(env_reg).expanduser()
        bold_p = Path(env_bold).expanduser() if env_bold else _infer_bold_sibling(reg_p)
        return [(reg_p, bold_p)], True

    by_platform: dict[str, list[tuple[str, str]]] = {
        "darwin": [
            (DEFAULT_FONT, DEFAULT_FONT),
            ("/Library/Fonts/Songti.ttc", "/Library/Fonts/Songti.ttc"),
        ],
        "linux": [
            ("/usr/share/fonts/truetype/songti/Songti.ttc", "/usr/share/fonts/truetype/songti/Songti.ttc"),
            ("/usr/local/share/fonts/Songti.ttc", "/usr/local/share/fonts/Songti.ttc"),
            ("/usr/share/fonts/truetype/noto/NotoSerifSC-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSerifSC-Bold.ttf"),
            ("/usr/share/fonts/truetype/noto/NotoSerifCJKsc-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSerifCJKsc-Bold.ttf"),
            ("/usr/share/fonts/truetype/lxgw-wenkai/LXGWWenKai-Regular.ttf", "/usr/share/fonts/truetype/lxgw-wenkai/LXGWWenKai-Bold.ttf"),
            ("/usr/share/fonts/truetype/lxgw-wenkai/LXGWWenKai-Regular.ttf", "/usr/share/fonts/truetype/lxgw-wenkai/LXGWWenKai-Medium.ttf"),
            ("/usr/share/fonts/lxgw-wenkai/LXGWWenKai-Regular.ttf", "/usr/share/fonts/lxgw-wenkai/LXGWWenKai-Bold.ttf"),
            ("/usr/share/fonts/lxgw-wenkai/LXGWWenKai-Regular.ttf", "/usr/share/fonts/lxgw-wenkai/LXGWWenKai-Medium.ttf"),
            ("/usr/share/fonts/truetype/noto/NotoSansSC-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSansSC-Bold.ttf"),
            ("/usr/share/fonts/truetype/noto/NotoSansCJKsc-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSansCJKsc-Bold.ttf"),
            ("/usr/share/fonts/truetype/msttcorefonts/msyh.ttc", "/usr/share/fonts/truetype/msttcorefonts/msyhbd.ttc"),
        ],
        "win32": [
            ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyhbd.ttc"),
            ("C:/Windows/Fonts/simsun.ttc", "C:/Windows/Fonts/simsun.ttc"),
        ],
    }
    raw_pairs = by_platform.get("linux" if sys.platform.startswith("linux") else sys.platform, [])
    return [(Path(r), Path(b)) for r, b in raw_pairs], False


def _pick_face(path: Path, want_bold: bool) -> tuple[int, str, int]:
    """在 TTC/TTF 中挑选简体 Regular 或 Bold/Medium；返回 (index, name, glyph_count)。"""
    matches: list[tuple[int, str, int, int]] = []
    readable = False
    indices = range(0, 33) if path.suffix.lower() == ".ttc" else [0]
    for idx in indices:
        try:
            f = TTFont("probe", str(path), subfontIndex=idx)
        except Exception:
            continue
        readable = True
        name = f.face.name.decode("utf-8", "replace") if isinstance(f.face.name, bytes) else str(f.face.name)
        n = len(f.face.charToGlyph)
        if "TC" in name or any(bad in name for bad in ("Light", "Black", "Heavy")):
            continue
        if want_bold:
            if "Bold" in name:
                matches.append((idx, name, n, 0))
            elif any(w in name for w in ("Semi", "Demi", "Medium")):
                matches.append((idx, name, n, 1))
        else:
            if not any(w in name for w in ("Bold", "Semi", "Demi", "Medium")):
                rank = 0 if "Regular" in name else 1
                matches.append((idx, name, n, rank))
    if not readable:
        raise TemplateError(
            f"字体文件无法读取：{path}\n"
            "请使用 TrueType 轮廓的 TTC/TTF；CFF 轮廓（如 NotoSansCJK-*.ttc）不受 ReportLab TTFont 支持。\n"
            "可用 R2C_REVIEW_FONT（及可选 R2C_REVIEW_FONT_BOLD）指定 TrueType 中文字体。"
        )
    if not matches:
        if want_bold:
            raise TemplateError(
                f"字体 {path} 没有独立的 Bold/Medium 字面（如 wqy-microhei.ttc / uming.ttc 仅含单字重）。\n"
                "模板要求常规+粗体双字重；Linux 可安装 fonts-lxgw-wenkai 或 TrueType 版 NotoSerifSC/NotoSansSC，"
                "或设置 R2C_REVIEW_FONT 与 R2C_REVIEW_FONT_BOLD 指向成对的 TrueType 字体文件。"
            )
        raise TemplateError(f"字体 {path} 未找到可用的常规字重字面（拒绝 Light/Black/Heavy/TC）。")
    # 简体优先、字重优先级优先，其次字面顺序
    matches.sort(key=lambda t: (0 if "SC" in t[1] else 1, t[3], t[0]))
    return matches[0][:3]


def register_fonts() -> None:
    candidates, explicit = _font_candidates()
    existing = [(r, b) for r, b in candidates if r.is_file() and b.is_file()]
    if not existing:
        checked = ", ".join(
            str(r) if r == b else f"{r} + {b}" for r, b in candidates
        ) or "无"
        raise TemplateError(
            "缺少中文字体，未生成 PDF。\n"
            f"已检查路径（按平台候选与显式配置）：{checked}\n"
            "请安装满足双字重约束的 TrueType 中文字体（例如 Debian/Ubuntu 执行 apt-get install -y fonts-lxgw-wenkai），"
            "或设置 R2C_REVIEW_FONT（单文件 TTC，或配合 R2C_REVIEW_FONT_BOLD 指定分文件 TTF/TTC）。\n"
            "注意：NotoSansCJK-*.ttc 为 CFF 轮廓、wqy-microhei.ttc 无独立粗体字面，均不满足模板双字重 TrueType 要求；"
            "模板不下载字体、不安装依赖、不用未嵌入的 Helvetica 渲染中文。"
        )

    last_err: TemplateError | None = None
    chosen: tuple[Path, int, str, Path, int, str] | None = None
    for reg_path, bold_path in existing:
        try:
            reg_idx, reg_name, _ = _pick_face(reg_path, want_bold=False)
            bold_idx, bold_name, _ = _pick_face(bold_path, want_bold=True)
            if (reg_path.resolve(), reg_idx) == (bold_path.resolve(), bold_idx) or reg_name == bold_name:
                raise TemplateError(
                    f"字体 {reg_path} 与 {bold_path} 没有独立的粗体字面（Regular 与 Bold 指向同一字面 {reg_name}）。\n"
                    "请提供含双字重的 TrueType TTC，或同时设置 R2C_REVIEW_FONT 与 R2C_REVIEW_FONT_BOLD。"
                )
            chosen = (reg_path, reg_idx, reg_name, bold_path, bold_idx, bold_name)
            break
        except TemplateError as exc:
            last_err = exc
            if explicit:
                raise
        except Exception as exc:
            last_err = TemplateError(f"字体注册失败：{reg_path} / {bold_path}\n{exc}")
            if explicit:
                raise last_err from exc

    if chosen is None:
        assert last_err is not None
        raise last_err

    reg_path, reg_idx, _, bold_path, bold_idx, _ = chosen
    pdfmetrics.registerFont(TTFont(FONT_REGULAR, str(reg_path), subfontIndex=reg_idx))
    pdfmetrics.registerFont(TTFont(FONT_BOLD, str(bold_path), subfontIndex=bold_idx))
    pdfmetrics.registerFontFamily(
        FONT_REGULAR, normal=FONT_REGULAR, bold=FONT_BOLD, italic=FONT_REGULAR, boldItalic=FONT_BOLD
    )
    _face_chars.clear()
    for name in (FONT_REGULAR, FONT_BOLD):
        _face_chars.update(pdfmetrics.getFont(name).face.charToGlyph.keys())

    def _build_styles() -> None:
        _styles.clear()
        _styles.update(
            {
                "h1": ParagraphStyle(
                    "h1", fontName=FONT_BOLD, fontSize=21, leading=30, textColor=BLUE,
                    spaceBefore=0, spaceAfter=8, splitLongWords=1,
                ),
                "h2": ParagraphStyle(
                    "h2", fontName=FONT_BOLD, fontSize=13.5, leading=20, textColor=BLUE,
                    spaceBefore=10, spaceAfter=5, splitLongWords=1,
                ),
                "h3": ParagraphStyle(
                    "h3", fontName=FONT_BOLD, fontSize=11.5, leading=17, textColor=BLUE,
                    spaceBefore=8, spaceAfter=3, splitLongWords=1,
                ),
                "body": ParagraphStyle(
                    "body", fontName=FONT_REGULAR, fontSize=10, leading=17.5, textColor=TEXT,
                    spaceAfter=5, splitLongWords=1,
                ),
                "item": ParagraphStyle(
                    "item", fontName=FONT_REGULAR, fontSize=10, leading=17.5, textColor=TEXT,
                    leftIndent=14, firstLineIndent=-14, spaceAfter=5, splitLongWords=1,
                ),
                "fill": ParagraphStyle(
                    "fill", fontName=FONT_REGULAR, fontSize=9.2, leading=15.5, textColor=TEXT,
                    splitLongWords=1,
                ),
                "card": ParagraphStyle(
                    "card", fontName=FONT_REGULAR, fontSize=9.2, leading=15.5, textColor=TEXT,
                    splitLongWords=1,
                ),
                "mono": ParagraphStyle(
                    "mono", fontName=FONT_REGULAR, fontSize=8.6, leading=12.5,
                    textColor=HexColor("#4A4A4A"), splitLongWords=1,
                ),
                "table": ParagraphStyle(
                    "table", fontName=FONT_REGULAR, fontSize=9.2, leading=14, textColor=TEXT,
                    splitLongWords=1,
                ),
                "foot": ParagraphStyle(
                    "foot", fontName=FONT_REGULAR, fontSize=7.5, leading=10, textColor=MUTED,
                ),
            }
        )

    _build_styles()


# ---------------------------------------------------------------------------
# 文本转义与受限标记
# ---------------------------------------------------------------------------

_ANCHOR_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")


def _esc(text: str) -> str:
    return html.escape(text, quote=False)


def _check_href(href: str) -> None:
    if not href:
        raise TemplateError("链接地址为空：格式应为 [[显示文字|#锚点]] 或 [[显示文字|https://...]]")
    if href.startswith("#"):
        target = href[1:]
        if not _ANCHOR_RE.match(target):
            raise TemplateError(f"内部链接锚点不合法：{href}（只允许字母开头的字母、数字、下划线、连字符）")
        return
    parts = urlsplit(href)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise TemplateError(
            f"链接地址不合法：{href}\n只允许内部 #锚点 或 http(s) 绝对地址；禁止 javascript:、file:、相对路径。"
        )
    if any(ch in href for ch in ' \t\r\n<>"'):
        raise TemplateError(f"链接地址含空白或引号，无法安全写入 PDF：{href}")


def render_inline(text: str, links: list[str] | None = None) -> str:
    """把纯文本转成 ReportLab Paragraph 片段。

    只识别四种标记，其余字符一律转义：
      **粗体**、`代码/路径`、[[显示文字|#锚点]]、[[显示文字|https://...]]
    反斜杠可转义下一个字符；换行转为 <br/>。
    """
    out: list[str] = []
    i = 0
    bold = False
    code = False
    n = len(text)
    tiny = '<font size="0.1"> </font>'
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            out.append(_esc(text[i + 1]))
            i += 2
            continue
        if text.startswith("**", i):
            out.append("</b>" if bold else "<b>")
            bold = not bold
            i += 2
            continue
        if ch == "`":
            if code:
                out.append("</nobr></font>" + tiny)
            else:
                out.append(tiny + '<font color="#1F3B4D"><nobr>')
            code = not code
            i += 1
            continue
        if text.startswith("[[", i):
            j = text.find("]]", i + 2)
            if j < 0:
                raise TemplateError(f"链接标记未闭合：{text[i:i + 40]}… 应写成 [[显示文字|#锚点]]")
            inner = text[i + 2:j]
            if "|" not in inner:
                raise TemplateError(f"链接标记缺少“|”：[[{inner}]] 应写成 [[显示文字|#锚点]] 或 [[显示文字|https://...]]")
            label, href = inner.rsplit("|", 1)
            label = label.strip()
            href = href.strip()
            if not label:
                raise TemplateError(f"链接显示文字为空：[[{inner}]]")
            _check_href(href)
            if links is not None:
                links.append(href)
            attr = html.escape(href, quote=True)
            out.append(
                '<link href="%s" color="#0B6FA8"><u>%s</u></link>'
                % (attr, _esc(label).replace(" ", "&nbsp;"))
            )
            i = j + 2
            continue
        if ch == "\n":
            out.append("<br/>")
            i += 1
            continue
        out.append(_esc(ch))
        i += 1
    if bold:
        raise TemplateError(f"粗体标记 ** 未闭合：{text[:60]}…")
    if code:
        raise TemplateError(f"代码标记 ` 未闭合：{text[:60]}…")
    return "".join(out)


def check_glyphs(text: str, where: str) -> None:
    bad = []
    for ch in text:
        if ch in "\n\t\r":
            continue
        if ord(ch) < 32:
            raise TemplateError(f"{where} 含控制字符 U+{ord(ch):04X}，请删除。")
        if ch == "\ufffd":
            raise TemplateError(f"{where} 含替换字符 U+FFFD，说明源文本已损坏，请重写该字段。")
        if ord(ch) not in _face_chars:
            bad.append(ch)
    if bad:
        sample = "".join(dict.fromkeys(bad))[:12]
        raise TemplateError(
            f"{where} 含当前字体没有的字形：{sample}\n"
            "请换用覆盖这些字符的宋体，或改写为常见字符；模板不会静默替换成方框。"
        )


# ---------------------------------------------------------------------------
# 版式组件
# ---------------------------------------------------------------------------

def _space(flowable: Flowable, before: float = 0, after: float = 0) -> Flowable:
    flowable._spaceBefore = before
    flowable._spaceAfter = after
    return flowable


def _para(text: str, style: str, anchor: str | None = None) -> Paragraph:
    body = render_inline(text)
    if anchor:
        body = '<a name="%s"/>' % anchor + body
    return Paragraph(body, _styles[style])


def _wrap_label(text: str, font: str, size: float, maxw: float, max_lines: int, where: str) -> list[str]:
    if not text:
        return []
    break_after = set(" /_-—，。、；：·）】」》")
    lines: list[str] = []
    cur = ""
    for ch in text:
        if ch == "\n":
            if cur:
                lines.append(cur)
            cur = ""
            continue
        test = cur + ch
        if pdfmetrics.stringWidth(test, font, size) <= maxw or not cur:
            cur = test
            continue
        cut = 0
        for k, c in enumerate(cur):
            if c in break_after:
                cut = k + 1
        if cut:
            lines.append(cur[:cut].rstrip())
            cur = cur[cut:].lstrip() + ch
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    lines = [ln for ln in lines if ln]
    if len(lines) > max_lines:
        raise TemplateError(
            f"{where} 文字过长：需要 {len(lines)} 行，超过 {max_lines} 行。请缩写该字段，不要依赖自动缩小字号。"
        )
    for ln in lines:
        if pdfmetrics.stringWidth(ln, font, size) > maxw + 0.5:
            raise TemplateError(f"{where} 单行仍超宽（{ln[:30]}…），请缩短或改写。")
    return lines


class Cards(Flowable):
    def __init__(self, items: list[dict], columns: int):
        super().__init__()
        self.items = items
        self.columns = columns
        self._spaceBefore = 2
        self._spaceAfter = 6
        self._table: Table | None = None

    def wrap(self, aw, ah):
        self.width = aw
        cells = []
        for it in self.items:
            body = "<b>%s</b><br/>%s" % (render_inline(it["title"]), render_inline(it["text"]))
            cells.append(Paragraph(body, _styles["card"]))
        colw = aw / float(self.columns)
        t = Table([cells], colWidths=[colw] * len(cells), hAlign="LEFT", splitByRow=0)
        style = [
            ("BACKGROUND", (0, 0), (-1, -1), FILL_BG),
            ("BOX", (0, 0), (-1, -1), 0.6, FILL_BORDER),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]
        for c in range(1, len(cells)):
            style.append(("LINEBEFORE", (c, 0), (c, -1), 0.4, FILL_BORDER))
        t.setStyle(TableStyle(style))
        tw, th = t.wrap(aw, ah)
        if tw > aw + 0.5:
            raise TemplateError(f"双栏卡片总宽 {tw:.1f}pt 超过版心 {aw:.1f}pt。")
        self.height = th
        self._table = t
        return aw, th

    def draw(self):
        if self._table is not None:
            self._table.drawOn(self.canv, 0, 0)


class Tree(Flowable):
    def __init__(self, rows: list[dict]):
        super().__init__()
        self.rows = rows
        self._spaceBefore = 2
        self._spaceAfter = 6
        self._table: Table | None = None

    def wrap(self, aw, ah):
        self.width = aw
        line_col = 0.0
        rows = []
        for r in self.rows:
            line = r["line"]
            lead = len(line) - len(line.lstrip(" 　"))
            body = line.lstrip(" 　")
            indent = lead * 8.6
            w = indent + pdfmetrics.stringWidth(body, FONT_REGULAR, 8.6)
            rows.append((r, body, indent, w))
            line_col = max(line_col, w + 10)
        cap = aw * 0.66
        if line_col > cap:
            # 找出具体哪一行，便于 agent 改写
            for idx, (r, body, indent, w) in enumerate(rows, 1):
                if w + 10 > cap:
                    raise TemplateError(
                        f"目录树第 {idx} 行过宽（{w:.1f}pt > {cap - 10:.1f}pt）：{r['line']}\n"
                        "请缩短该行或拆成两行；模板不缩小字号。"
                    )
        cols = [line_col, aw - line_col]
        data = []
        for r, body, indent, _ in rows:
            st = ParagraphStyle("tree-indent", parent=_styles["mono"], leftIndent=indent, firstLineIndent=0)
            note_style = _styles["mono"]
            if r.get("status") == "missing":
                st.textColor = HexColor("#A12622")
                note_style = ParagraphStyle("tree-missing-note", parent=note_style, textColor=st.textColor)
            left = Paragraph(_esc(body), st)
            note = Paragraph(render_inline(r.get("note", "")), note_style) if r.get("note") else ""
            data.append([left, note])
        t = Table(data, colWidths=cols, hAlign="LEFT", splitByRow=0)
        t.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (0, -1), 8),
                    ("RIGHTPADDING", (1, 0), (1, -1), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ]
            )
        )
        tw, th = t.wrap(aw, ah)
        if tw > aw + 0.5:
            raise TemplateError(f"目录树宽度 {tw:.1f}pt 超过版心 {aw:.1f}pt。")
        self.height = th
        self._table = t
        return aw, th

    def draw(self):
        if self._table is not None:
            self._table.drawOn(self.canv, 0, 0)


class Fill(Flowable):
    def __init__(self, lines: list[str]):
        super().__init__()
        self.lines = lines
        self._spaceBefore = 4
        self._spaceAfter = 6
        self._table: Table | None = None

    def wrap(self, aw, ah):
        self.width = aw
        inner = [Paragraph(render_inline(t), _styles["fill"]) for t in self.lines]
        t = Table([[inner]], colWidths=[aw], hAlign="LEFT", splitByRow=0)
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), FILL_BG),
                    ("BOX", (0, 0), (-1, -1), 0.6, FILL_BORDER),
                    ("LEFTPADDING", (0, 0), (-1, -1), 9),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        tw, th = t.wrap(aw, ah)
        self.height = th
        self._table = t
        return aw, th

    def draw(self):
        if self._table is not None:
            self._table.drawOn(self.canv, 0, 0)


def _arrow_head(canv, x: float, y: float, dx: float, dy: float, size: float = 5.5) -> None:
    import math

    ang = math.atan2(dy, dx)
    p = canv.beginPath()
    p.moveTo(x, y)
    p.lineTo(x - size * math.cos(ang - 0.42), y - size * math.sin(ang - 0.42))
    p.lineTo(x - size * math.cos(ang + 0.42), y - size * math.sin(ang + 0.42))
    p.close()
    canv.drawPath(p, stroke=0, fill=1)


class Diagram(Flowable):
    """分层框图：节点分栏、颜色、字号、箭头、标签避让均由这里决定，JSON 只给拓扑和文字。"""

    GAP_X = 28
    GAP_Y = 14
    W_HALF = 190
    W_WIDE = 380
    W_COMPACT = 120

    def __init__(self, spec: dict):
        super().__init__()
        self.spec = spec
        self._spaceBefore = 4
        self._spaceAfter = 2
        self._boxes: dict[str, tuple[float, float, float, float]] = {}
        self._layer_nodes: list[list[dict]] = []
        self._label_rects: list[tuple[float, float, float, float]] = []

    def _node_w(self, node: dict, layer_len: int) -> float:
        size = node.get("size", "wide" if layer_len == 1 else "half")
        if size == "half":
            if layer_len == 1:
                return self.W_HALF
            n = self.W_HALF
            if n * 2 + self.GAP_X > self.width:
                n = (self.width - self.GAP_X) / 2.0
            return n
        if size == "compact":
            return min(self.W_COMPACT, self.width)
        return min(self.W_WIDE, self.width)

    def wrap(self, aw, ah):
        self.width = aw
        self._boxes = {}
        self._layer_nodes = []
        self._label_rects = []
        heights: list[float] = []
        widths: list[list[float]] = []
        for layer in self.spec["layers"]:
            nodes = layer["nodes"]
            hs = []
            ws = []
            for node in nodes:
                nw = self._node_w(node, len(nodes))
                max_text = nw - 14
                title_lines = _wrap_label(node["title"], FONT_BOLD, 8.8, max_text, 2, f"图中节点「{node['id']}」标题")
                body_lines: list[str] = []
                for ln in node.get("lines", []):
                    body_lines.extend(_wrap_label(ln, FONT_REGULAR, 8.2, max_text, 2, f"图中节点「{node['id']}」正文"))
                node["_title_lines"] = title_lines
                node["_body_lines"] = body_lines
                h = 10 + len(title_lines) * 12 + 3 + len(body_lines) * 11.5 + 6
                hs.append(max(44.0, h))
                ws.append(nw)
            widths.append(ws)
            heights.append(max(hs))
        total = sum(heights) + self.GAP_Y * (len(heights) - 1)
        if total > ah and ah < 1e8:
            raise TemplateError(
                f"架构图高 {total:.1f}pt，超过本页可用高度 {ah:.1f}pt。请减少图中节点或缩短文字。"
            )
        self.height = total
        # 计算每层节点框（flowable 坐标，原点左下）
        top = total
        for li, layer in enumerate(self.spec["layers"]):
            lh = heights[li]
            nodes = layer["nodes"]
            ws = widths[li]
            group_w = sum(ws) + self.GAP_X * (len(nodes) - 1)
            if group_w > self.width + 0.5:
                raise TemplateError(
                    f"架构图第 {li + 1} 层总宽 {group_w:.1f}pt 超过版心 {self.width:.1f}pt；请改为每层 1–2 个节点或缩小 size。"
                )
            align = nodes[0].get("align", "center") if len(nodes) == 1 else "center"
            if align == "start":
                x = 0
            elif align == "end":
                x = self.width - group_w - 4
            else:
                x = (self.width - group_w) / 2.0
            placed = []
            for node, nw in zip(nodes, ws):
                y0 = top - lh
                box = (x, y0, x + nw, y0 + lh)
                self._boxes[node["id"]] = box
                placed.append(node)
                x += nw + self.GAP_X
            self._layer_nodes.append(placed)
            top -= lh + self.GAP_Y
        return aw, self.height

    def _box_center(self, bid: str) -> tuple[float, float, float, float]:
        return self._boxes[bid]

    def _draw_label(self, canv, x: float, y: float, text: str) -> None:
        w = pdfmetrics.stringWidth(text, FONT_REGULAR, 7.8)
        candidates = [(x, y), (x, y - 11), (x, y + 11), (x - w - 12, y), (x - w - 12, y - 11)]
        chosen = None
        for cx, cy in candidates:
            if cx < 2 or cx + w > self.width - 2 or cy < 2:
                continue
            rect = (cx - 2, cy - 2, cx + w + 2, cy + 9)
            hit_label = any(
                rect[0] < r[2] and rect[2] > r[0] and rect[1] < r[3] and rect[3] > r[1]
                for r in self._label_rects
            )
            hit_box = any(
                rect[0] < b[2] + 1 and rect[2] > b[0] - 1 and rect[1] < b[3] + 1 and rect[3] > b[1] - 1
                for b in self._boxes.values()
            )
            if not hit_label and not hit_box:
                chosen = (cx, cy, rect)
                break
        if chosen is None:
            chosen = (x, y, (x - 2, y - 2, x + w + 2, y + 9))
        cx, cy, rect = chosen
        self._label_rects.append(rect)
        canv.setFillColor(HexColor("#FFFFFF"))
        canv.rect(rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1], stroke=0, fill=1)
        canv.setFillColor(HexColor("#4A4A4A"))
        canv.setFont(FONT_REGULAR, 7.8)
        canv.drawString(cx, cy, text)

    def draw(self):
        canv = self.canv
        canv.saveState()
        # 节点
        for layer in self.spec["layers"]:
            for node in layer["nodes"]:
                x0, y0, x1, y1 = self._boxes[node["id"]]
                tone = node.get("tone", "provided")
                if tone not in TONES:
                    raise TemplateError(f"未知图节点颜色 tone={tone}，只允许 {sorted(TONES)}")
                fill, stroke, dash = TONES[tone]
                canv.saveState()
                if dash:
                    canv.setDash(3, 2)
                canv.setFillColor(fill)
                canv.setStrokeColor(stroke)
                canv.setLineWidth(1)
                canv.roundRect(x0, y0, x1 - x0, y1 - y0, 7, stroke=1, fill=1)
                canv.restoreState()
                canv.setFillColor(HexColor("#2F2F2F"))
                title_lines = node["_title_lines"]
                body_lines = node["_body_lines"]
                block_h = len(title_lines) * 12 + (3 if title_lines and body_lines else 0) + len(body_lines) * 11.5
                cy = y1 - (y1 - y0 - block_h) / 2.0
                for ln in title_lines:
                    canv.setFont(FONT_BOLD, 8.8)
                    canv.drawCentredString((x0 + x1) / 2.0, cy - 8.8, ln)
                    cy -= 12
                if title_lines and body_lines:
                    cy -= 3
                for ln in body_lines:
                    canv.setFont(FONT_REGULAR, 8.2)
                    canv.drawCentredString((x0 + x1) / 2.0, cy - 8.2, ln)
                    cy -= 11.5
        # 边
        ids = set(self._boxes)
        pair_set = {(e["from"], e["to"]) for e in self.spec.get("edges", [])}
        for e in self.spec.get("edges", []):
            a, b = e["from"], e["to"]
            if a not in ids or b not in ids:
                raise TemplateError(f"架构图边引用了不存在的节点：{a} -> {b}")
            ax0, ay0, ax1, ay1 = self._boxes[a]
            bx0, by0, bx1, by1 = self._boxes[b]
            # 统一成“上框底部 -> 下框顶部”，与 from/to 的书写顺序无关。
            if ay0 >= by1:
                up, low = (a, self._boxes[a]), (b, self._boxes[b])
            elif by0 >= ay1:
                up, low = (b, self._boxes[b]), (a, self._boxes[a])
            else:
                raise TemplateError(f"架构图边 {a} -> {b} 的两个节点在同一层或纵向重叠，无法绘制。")
            ux = (up[1][0] + up[1][2]) / 2.0
            uy = up[1][1]
            lx0 = (low[1][0] + low[1][2]) / 2.0
            ly = low[1][3]
            offset = 0.0
            if (b, a) in pair_set:
                offset = -4.0 if a < b else 4.0
                ux += offset
                lx0 = max(low[1][0] + 8, min(low[1][2] - 8, lx0 + offset))
            direction = e.get("direction", "down")
            canv.saveState()
            canv.setStrokeColor(HexColor("#5B7C93"))
            canv.setFillColor(HexColor("#5B7C93"))
            canv.setLineWidth(0.9)
            if e.get("style") == "dashed":
                canv.setDash(3, 2)
            mid = (uy + ly) / 2.0
            if abs(ux - lx0) < 0.5:
                canv.line(ux, uy, ux, ly)
                label_x = ux + 6
                label_y = mid - 3.5
            else:
                canv.line(ux, uy, ux, mid)
                canv.line(ux, mid, lx0, mid)
                canv.line(lx0, mid, lx0, ly)
                label_x = (ux + lx0) / 2.0 + 6
                label_y = mid - 3.5
            if direction in ("down", "both"):
                _arrow_head(canv, lx0, ly, 0, -1)
            if direction in ("up", "both"):
                _arrow_head(canv, ux, uy, 0, 1)
            canv.restoreState()
            if e.get("label"):
                label_w = pdfmetrics.stringWidth(e["label"], FONT_REGULAR, 7.8)
                if offset < 0:
                    label_x = max(2, min(ux, lx0) - label_w - 6)
                elif offset > 0:
                    label_x = min(self.width - label_w - 2, max(ux, lx0) + 6)
                elif label_x + label_w > self.width - 2:
                    label_x = max(2, min(ux, lx0) - label_w - 8)
                self._draw_label(canv, label_x, label_y, e["label"])
        canv.restoreState()


class Legend(Flowable):
    def __init__(self, items: list[dict]):
        super().__init__()
        self.items = items
        self._spaceBefore = 2
        self._spaceAfter = 4

    def wrap(self, aw, ah):
        self.width = aw
        total = 0.0
        for it in self.items:
            total += 21 + pdfmetrics.stringWidth(it["text"], FONT_REGULAR, 8) + 26
        if total > aw + 0.5:
            raise TemplateError(f"图例总宽 {total:.1f}pt 超过版心 {aw:.1f}pt，请减少图例项。")
        self.height = 22
        return aw, 22

    def draw(self):
        c = self.canv
        x = 0.0
        for it in self.items:
            tone = it["tone"]
            fill, stroke, dash = TONES[tone]
            c.saveState()
            if dash:
                c.setDash(3, 2)
            c.setFillColor(fill)
            c.setStrokeColor(stroke)
            c.roundRect(x, 4, 16, 11, 3, stroke=1, fill=1)
            c.restoreState()
            c.setFont(FONT_REGULAR, 8)
            c.setFillColor(HexColor("#4A4A4A"))
            c.drawString(x + 21, 7, it["text"])
            x += 21 + pdfmetrics.stringWidth(it["text"], FONT_REGULAR, 8) + 26


def _table(spec: dict) -> Table:
    rows = spec["rows"]
    ncol = max(len(r) for r in rows)
    widths = spec.get("widths")
    if widths:
        if len(widths) != ncol:
            raise TemplateError(f"表格 widths 有 {len(widths)} 列，但行有 {ncol} 列。")
        fixed = [w for w in widths if w is not None]
        nulls = [i for i, w in enumerate(widths) if w is None]
        if nulls:
            remain = INNER_W - sum(fixed)
            if remain <= 0:
                raise TemplateError(f"表格固定列宽合计 {sum(fixed):.1f}pt 已超过版心 {INNER_W:.1f}pt。")
            each = remain / len(nulls)
            widths = [each if w is None else w for w in widths]
        cols = [float(w) for w in widths]
    else:
        cols = [INNER_W / ncol] * ncol
    if any(w <= 8 for w in cols):
        raise TemplateError("表格存在过窄列（<=8pt），请调整 widths。")
    if sum(cols) > INNER_W + 0.5:
        raise TemplateError(
            f"表格列宽合计 {sum(cols):.1f}pt 超过版心 {INNER_W:.1f}pt。可用 widths 中写 null 让渲染器分配余量。"
        )
    style_name = "mono" if spec.get("mono") else "table"
    data = []
    for row in rows:
        cells = []
        for cell in row:
            cells.append(Paragraph(render_inline(str(cell)), _styles[style_name]) if str(cell) else "")
        cells += [""] * (ncol - len(cells))
        data.append(cells)
    t = Table(data, colWidths=cols, hAlign="LEFT", splitByRow=0)
    t.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    return t


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------

BLOCK_KEYS = {
    "heading": {"type", "level", "text", "anchor"},
    "paragraph": {"type", "text", "muted"},
    "item": {"type", "n", "text"},
    "cards": {"type", "items", "columns"},
    "tree": {"type", "rows"},
    "table": {"type", "rows", "widths", "mono"},
    "diagram": {"type", "layers", "edges", "legend"},
    "fill": {"type", "lines"},
    "spacer": {"type", "height"},
}

TOP_KEYS = {"schema", "meta", "pages", "findings"}
META_KEYS = {"document_title", "footer", "max_pages", "author", "subject"}
PAGE_KEYS = {"id", "blocks"}


def _req(obj: dict, key: str, where: str):
    if key not in obj:
        raise TemplateError(f"{where} 缺少必填字段 “{key}”。")
    return obj[key]


def _str(obj: dict, key: str, where: str, allow_empty: bool = False) -> str:
    v = _req(obj, key, where)
    if not isinstance(v, str):
        raise TemplateError(f"{where}.{key} 必须是字符串，实际是 {type(v).__name__}。")
    if not allow_empty and not v.strip():
        raise TemplateError(f"{where}.{key} 不能为空。")
    if len(v) > 20000:
        raise TemplateError(f"{where}.{key} 过长（{len(v)} 字符），请拆分或缩写。")
    return v


def _walk_strings(obj):
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _walk_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_strings(v)
    elif isinstance(obj, str):
        yield obj


def _keys(obj: dict, allowed: set[str], where: str) -> None:
    extra = set(obj) - allowed
    if extra:
        raise TemplateError(f"{where} 含未知字段 {sorted(extra)}；允许的字段为 {sorted(allowed)}。拼写错误或旧版字段不会静默忽略。")


def validate(data) -> None:
    if not isinstance(data, dict):
        raise TemplateError("JSON 顶层必须是对象。")
    _keys(data, TOP_KEYS, "顶层")
    if data.get("schema") not in (SCHEMA, LEGACY_SCHEMA):
        raise TemplateError(f"schema 必须是 “{SCHEMA}”，实际是 {data.get('schema')!r}。")
    if data["schema"] == SCHEMA:
        _req(data, "findings", "顶层")
    meta = _req(data, "meta", "顶层")
    if not isinstance(meta, dict):
        raise TemplateError("meta 必须是对象。")
    _keys(meta, META_KEYS, "meta")
    _str(meta, "document_title", "meta")
    footer = _str(meta, "footer", "meta")
    max_pages = _req(meta, "max_pages", "meta")
    if not isinstance(max_pages, int) or isinstance(max_pages, bool) or max_pages < MIN_PAGES or max_pages > MAX_PAGES:
        raise TemplateError(f"meta.max_pages 必须是 {MIN_PAGES}–{MAX_PAGES} 的整数（正常 3–4 页）。")
    if pdfmetrics.stringWidth(footer, FONT_REGULAR, 7.5) > FRAME_W - 30:
        raise TemplateError(
            f"meta.footer 过长（{pdfmetrics.stringWidth(footer, FONT_REGULAR, 7.5):.1f}pt），"
            f"页脚最多 {FRAME_W - 30:.1f}pt。请缩写为“厂商/型号 · 文档名称 · 日期”。"
        )
    check_glyphs(meta["document_title"], "meta.document_title")
    if "author" in meta:
        _str(meta, "author", "meta", allow_empty=True)
        check_glyphs(meta["author"], "meta.author")
    if "subject" in meta:
        _str(meta, "subject", "meta", allow_empty=True)

    pages = _req(data, "pages", "顶层")
    if not isinstance(pages, list) or not pages:
        raise TemplateError("pages 必须是非空数组。")
    if len(pages) < MIN_PAGES:
        raise TemplateError(f"pages 只有 {len(pages)} 页；模板要求 {MIN_PAGES}–{MAX_PAGES} 页。")
    if len(pages) > max_pages:
        raise TemplateError(
            f"pages 有 {len(pages)} 页，超过 meta.max_pages={max_pages}。正常 3–4 页；请合并内容或明确调整上限。"
        )
    anchors: set[str] = set()
    links: list[str] = []
    page_ids: set[str] = set()
    for pi, page in enumerate(pages, 1):
        if not isinstance(page, dict):
            raise TemplateError(f"pages[{pi}] 必须是对象。")
        _keys(page, PAGE_KEYS, f"第 {pi} 页")
        pid = _str(page, "id", f"第 {pi} 页")
        if pid in page_ids:
            raise TemplateError(f"page.id 重复：{pid}")
        page_ids.add(pid)
        blocks = _req(page, "blocks", f"第 {pi} 页")
        if not isinstance(blocks, list) or not blocks:
            raise TemplateError(f"第 {pi} 页 blocks 必须是非空数组。")
        for bi, block in enumerate(blocks, 1):
            where = f"第 {pi} 页第 {bi} 个区块"
            if not isinstance(block, dict):
                raise TemplateError(f"{where} 必须是对象。")
            btype = _req(block, "type", where)
            if btype not in BLOCK_KEYS:
                raise TemplateError(f"{where} 的 type={btype!r} 不支持；允许 {sorted(BLOCK_KEYS)}。")
            _keys(block, BLOCK_KEYS[btype], where)
            if btype == "heading":
                level = _req(block, "level", where)
                if level not in (1, 2, 3):
                    raise TemplateError(f"{where}.level 必须是 1/2/3。")
                _str(block, "text", where)
                if "anchor" in block:
                    a = _str(block, "anchor", where)
                    if not _ANCHOR_RE.match(a):
                        raise TemplateError(f"{where}.anchor 不合法：{a}（字母开头，仅字母数字下划线连字符）")
                    if a in anchors:
                        raise TemplateError(f"anchor 重复：{a}")
                    anchors.add(a)
            elif btype == "paragraph":
                _str(block, "text", where)
                if "muted" in block and not isinstance(block["muted"], bool):
                    raise TemplateError(f"{where}.muted 必须是 true/false。")
            elif btype == "item":
                _str(block, "text", where)
                if "n" in block:
                    n = block["n"]
                    if not isinstance(n, int) or isinstance(n, bool) or not (1 <= n <= 99):
                        raise TemplateError(f"{where}.n 必须是 1–99 的整数。")
            elif btype == "cards":
                items = _req(block, "items", where)
                if not isinstance(items, list) or len(items) != 2:
                    raise TemplateError(f"{where}.items 必须是 2 个卡片（已交付双栏基线）。")
                cols = block.get("columns", 2)
                if cols != 2:
                    raise TemplateError(f"{where}.columns 目前只支持 2（已交付双栏基线）。")
                for ci, it in enumerate(items, 1):
                    cw = f"{where}.items[{ci}]"
                    if not isinstance(it, dict):
                        raise TemplateError(f"{cw} 必须是对象。")
                    _keys(it, {"title", "text"}, cw)
                    _str(it, "title", cw)
                    _str(it, "text", cw)
                    for token in re.findall(r"`([^`\n]+)`", it["text"]):
                        tw = pdfmetrics.stringWidth(token, FONT_REGULAR, 9.2)
                        if tw > 210:
                            raise TemplateError(
                                f"{cw} 的代码/路径过长（{tw:.1f}pt > 210pt）：{token}\n"
                                "卡片栏宽固定，模板不会把路径折断；请缩短该字段或改用普通文字。"
                            )
            elif btype == "tree":
                rows = _req(block, "rows", where)
                if not isinstance(rows, list) or not (1 <= len(rows) <= 40):
                    raise TemplateError(f"{where}.rows 必须是 1–40 行。")
                for ri, r in enumerate(rows, 1):
                    rw = f"{where}.rows[{ri}]"
                    if not isinstance(r, dict):
                        raise TemplateError(f"{rw} 必须是对象。")
                    _keys(r, {"line", "note", "status"}, rw)
                    _str(r, "line", rw)
                    if "status" in r and r["status"] != "missing":
                        raise TemplateError(f"{rw}.status 仅支持 missing。")
                    if "note" in r:
                        _str(r, "note", rw, allow_empty=True)
            elif btype == "table":
                rows = _req(block, "rows", where)
                if not isinstance(rows, list) or not rows:
                    raise TemplateError(f"{where}.rows 必须是非空数组。")
                ncol = len(rows[0])
                for ri, r in enumerate(rows, 1):
                    if not isinstance(r, list) or len(r) != ncol:
                        raise TemplateError(f"{where}.rows[{ri}] 的列数必须与首行一致（{ncol}）。")
                    for cell in r:
                        if not isinstance(cell, str):
                            raise TemplateError(f"{where}.rows[{ri}] 的单元格必须是字符串。")
                if "widths" in block:
                    ws = block["widths"]
                    if not isinstance(ws, list) or len(ws) != ncol:
                        raise TemplateError(f"{where}.widths 必须是与列数相同的数组（{ncol}）。")
                    for w in ws:
                        if w is not None and (not isinstance(w, (int, float)) or isinstance(w, bool) or w <= 0):
                            raise TemplateError(f"{where}.widths 每项必须是正数或 null。")
                if "mono" in block and not isinstance(block["mono"], bool):
                    raise TemplateError(f"{where}.mono 必须是 true/false。")
            elif btype == "diagram":
                layers = _req(block, "layers", where)
                if not isinstance(layers, list) or not (1 <= len(layers) <= 8):
                    raise TemplateError(f"{where}.layers 必须是 1–8 层。")
                ids: set[str] = set()
                for li, layer in enumerate(layers, 1):
                    lw = f"{where}.layers[{li}]"
                    if not isinstance(layer, dict):
                        raise TemplateError(f"{lw} 必须是对象。")
                    _keys(layer, {"nodes"}, lw)
                    nodes = _req(layer, "nodes", lw)
                    if not isinstance(nodes, list) or not (1 <= len(nodes) <= 2):
                        raise TemplateError(f"{lw}.nodes 必须是 1–2 个节点。")
                    for ni, node in enumerate(nodes, 1):
                        nw = f"{lw}.nodes[{ni}]"
                        if not isinstance(node, dict):
                            raise TemplateError(f"{nw} 必须是对象。")
                        _keys(node, {"id", "title", "lines", "tone", "size", "align"}, nw)
                        nid = _str(node, "id", nw)
                        if not re.match(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$", nid):
                            raise TemplateError(f"{nw}.id 不合法：{nid}")
                        if nid in ids:
                            raise TemplateError(f"图节点 id 重复：{nid}")
                        ids.add(nid)
                        _str(node, "title", nw)
                        lines = node.get("lines", [])
                        if not isinstance(lines, list) or len(lines) > 3:
                            raise TemplateError(f"{nw}.lines 必须是最多 3 行的字符串数组。")
                        for ln in lines:
                            if not isinstance(ln, str) or not ln.strip():
                                raise TemplateError(f"{nw}.lines 每行必须是非空字符串。")
                        if node.get("tone", "provided") not in TONES:
                            raise TemplateError(f"{nw}.tone 只允许 {sorted(TONES)}。")
                        if node.get("size", "wide") not in ("wide", "half", "compact"):
                            raise TemplateError(f"{nw}.size 只允许 wide/half/compact。")
                        if node.get("align", "center") not in ("start", "center", "end"):
                            raise TemplateError(f"{nw}.align 只允许 start/center/end。")
                edges = block.get("edges", [])
                if not isinstance(edges, list) or len(edges) > 24:
                    raise TemplateError(f"{where}.edges 必须是最多 24 条的数组。")
                for ei, e in enumerate(edges, 1):
                    ew = f"{where}.edges[{ei}]"
                    if not isinstance(e, dict):
                        raise TemplateError(f"{ew} 必须是对象。")
                    _keys(e, {"from", "to", "label", "direction", "style"}, ew)
                    a = _str(e, "from", ew)
                    b = _str(e, "to", ew)
                    if a not in ids or b not in ids:
                        raise TemplateError(f"{ew} 引用了不存在的节点：{a} -> {b}")
                    if e.get("direction", "down") not in ("down", "up", "both"):
                        raise TemplateError(f"{ew}.direction 只允许 down/up/both。")
                    if e.get("style", "solid") not in ("solid", "dashed"):
                        raise TemplateError(f"{ew}.style 只允许 solid/dashed。")
                    if "label" in e:
                        _str(e, "label", ew, allow_empty=True)
                legend = block.get("legend", [])
                if not isinstance(legend, list) or len(legend) > 6:
                    raise TemplateError(f"{where}.legend 必须是最多 6 项的数组。")
                for gi, g in enumerate(legend, 1):
                    gw = f"{where}.legend[{gi}]"
                    if not isinstance(g, dict):
                        raise TemplateError(f"{gw} 必须是对象。")
                    _keys(g, {"tone", "text"}, gw)
                    if g.get("tone") not in TONES:
                        raise TemplateError(f"{gw}.tone 只允许 {sorted(TONES)}。")
                    _str(g, "text", gw)
            elif btype == "fill":
                lines = _req(block, "lines", where)
                if not isinstance(lines, list) or not (1 <= len(lines) <= 6):
                    raise TemplateError(f"{where}.lines 必须是 1–6 行。")
                for ln in lines:
                    if not isinstance(ln, str) or not ln.strip():
                        raise TemplateError(f"{where}.lines 每行必须是非空字符串。")
            elif btype == "spacer":
                h = _req(block, "height", where)
                if not isinstance(h, (int, float)) or isinstance(h, bool) or not (1 <= h <= 40):
                    raise TemplateError(f"{where}.height 必须是 1–40 的数字。")
            # 文本校验 + 链接收集
            for key in ("text", "title", "footer"):
                if key in block:
                    check_glyphs(block[key], where)
                    render_inline(block[key], links)
            if btype == "cards":
                for it in block["items"]:
                    for key in ("title", "text"):
                        check_glyphs(it[key], where)
                        render_inline(it[key], links)
            elif btype == "tree":
                for r in block["rows"]:
                    check_glyphs(r["line"], where)
                    if r.get("note"):
                        check_glyphs(r["note"], where)
                        render_inline(r["note"], links)
            elif btype == "table":
                for r in block["rows"]:
                    for cell in r:
                        check_glyphs(cell, where)
                        render_inline(cell, links)
            elif btype == "diagram":
                for layer in block.get("layers", []):
                    for node in layer["nodes"]:
                        check_glyphs(node["title"], where)
                        for ln in node.get("lines", []):
                            check_glyphs(ln, where)
                for e in block.get("edges", []):
                    if e.get("label"):
                        check_glyphs(e["label"], where)
                for g in block.get("legend", []):
                    check_glyphs(g["text"], where)
            elif btype == "fill":
                for ln in block["lines"]:
                    check_glyphs(ln, where)
                    render_inline(ln, links)
    check_glyphs(meta["footer"], "meta.footer")
    for s in _walk_strings(data):
        for token in re.findall(r"`([^`\n]+)`", s):
            tw = pdfmetrics.stringWidth(token, FONT_REGULAR, 10)
            if tw > INNER_W - 40:
                raise TemplateError(
                    f"正文代码/路径过长（{tw:.1f}pt > {INNER_W - 40:.1f}pt）：{token}\n"
                    "模板不会把路径折断；请缩短该字段或拆成多段说明。"
                )
    for href in links:
        if href.startswith("#") and href[1:] not in anchors:
            raise TemplateError(
                f"内部链接目标不存在：{href}\n请在目标标题上添加 \"anchor\": \"{href[1:]}\"，或改正链接。"
            )


# ---------------------------------------------------------------------------
# 构建
# ---------------------------------------------------------------------------

def _build_page(blocks: list[dict]) -> list[Flowable]:
    flows: list[Flowable] = []
    for b in blocks:
        t = b["type"]
        if t == "heading":
            style = "h%d" % b["level"]
            flows.append(_para(b["text"], style, b.get("anchor")))
        elif t == "paragraph":
            style = "foot" if b.get("muted") else "body"
            flows.append(_para(b["text"], style))
        elif t == "item":
            if "n" in b:
                body = "<b>%s</b>　%s" % (b["n"], render_inline(b["text"]))
                flows.append(Paragraph(body, _styles["item"]))
            else:
                flows.append(_para(b["text"], "item"))
        elif t == "cards":
            flows.append(Cards(b["items"], b.get("columns", 2)))
        elif t == "tree":
            flows.append(Tree(b["rows"]))
        elif t == "table":
            flows.append(_table(b))
        elif t == "diagram":
            flows.append(Diagram(b))
            if b.get("legend"):
                flows.append(Legend(b["legend"]))
        elif t == "fill":
            flows.append(Fill(b["lines"]))
        elif t == "spacer":
            flows.append(Spacer(1, float(b["height"])))
        else:  # validated already
            raise TemplateError(f"未实现的区块类型：{t}")
    return flows


def _measure_page(blocks: list[dict], page_no: int) -> None:
    used = 0.0
    first = True
    for bi, block in enumerate(blocks, 1):
        for f in _build_page([block]):
            sb = 0.0 if first else f.getSpaceBefore()
            try:
                w, h = f.wrap(INNER_W, 1e9)
            except TemplateError:
                raise
            except Exception as exc:
                raise TemplateError(f"第 {page_no} 页第 {bi} 个区块排版失败：{type(exc).__name__}: {exc}") from exc
            if w > INNER_W + 0.5:
                raise TemplateError(
                    f"第 {page_no} 页第 {bi} 个区块宽 {w:.1f}pt，超过版心 {INNER_W:.1f}pt。"
                    "请检查表格/图例宽度，禁止横向裁切。"
                )
            sa = f.getSpaceAfter()
            block_h = sb + h + sa
            if used + block_h > INNER_H + 0.01:
                over = used + block_h - INNER_H
                preview = ""
                for key in ("text", "title", "line"):
                    if key in block:
                        preview = str(block[key])[:36]
                        break
                if not preview and block["type"] == "diagram":
                    preview = "架构图"
                if not preview and block["type"] == "table":
                    preview = "表格"
                raise TemplateError(
                    f"第 {page_no} 页内容超出可用高度 {over:.1f}pt（约 {max(1, round(over / 17.5))} 行正文），"
                    f"超出位置：第 {bi} 个区块（{block['type']}）{preview}\n"
                    "已停止生成，未写出 PDF；不会自动裁切、不会缩小字号。\n"
                    "可操作处理：压缩该页文字，或把末尾区块移到下一页/新增页（总页数仍不得超过 4）。"
                )
            used += block_h
            first = False


def _on_page(canv, doc):
    canv.saveState()
    canv.setFont(FONT_REGULAR, 7.5)
    canv.setFillColor(MUTED)
    canv.drawString(MARGIN, FOOTER_Y, doc._r2c_footer)
    canv.drawRightString(PAGE_W - MARGIN, FOOTER_Y, str(doc.page))
    canv.restoreState()


def _has_non_navigation_text(text: str) -> bool:
    remainder = re.sub(r"\[\[[^\[\]]+\|#[^\[\]]+\]\]", "", text)
    return bool(remainder.strip(" \t\r\n　·｜|、"))


def validate_findings(findings, details: list, cover_targets: set, summary_targets: set) -> None:
    """Check that the internal findings index maps to actionable PDF sections."""
    if not isinstance(findings, list):
        raise TemplateError("findings 必须是数组。")

    sections = set()
    heading_order = {}
    heading_number = 0
    for page in details:
        current = None
        for block in page["blocks"]:
            if block["type"] == "heading":
                current = block.get("anchor")
                heading_number += 1
                if current:
                    heading_order[current] = heading_number
            elif current and block["type"] in {"paragraph", "item"} and _has_non_navigation_text(block["text"]):
                sections.add(current)

    ids = set()
    indexed_cover = set()
    for index, finding in enumerate(findings, 1):
        where = f"findings[{index}]"
        if not isinstance(finding, dict):
            raise TemplateError(f"{where} 必须是对象。")
        _keys(finding, {"id", "anchor", "cover", "first_step", "summary"}, where)
        finding_id = _str(finding, "id", where)
        anchor = _str(finding, "anchor", where)
        on_cover = _req(finding, "cover", where)
        if not isinstance(on_cover, bool):
            raise TemplateError(f"{where}.cover 必须是 true/false。")
        if finding_id in ids:
            raise TemplateError(f"审核发现编号重复：{finding_id}。")
        ids.add(finding_id)
        if anchor not in sections:
            raise TemplateError(f"审核发现 {finding_id} 未对应有正文的补齐步骤：{anchor}。")
        if on_cover != (anchor in cover_targets):
            raise TemplateError(f"审核发现 {finding_id} 的首页标红状态与正文链接不一致。")
        if on_cover:
            indexed_cover.add(anchor)
        if "first_step" in finding:
            first_step = _str(finding, "first_step", where)
            if first_step not in sections or heading_order[first_step] - heading_order[anchor] not in (0, 1):
                raise TemplateError(f"审核发现 {finding_id} 须跳到首步 {first_step} 或紧邻其前的流程总标题。")
        summary = finding.get("summary", False)
        if not isinstance(summary, bool):
            raise TemplateError(f"{where}.summary 必须是 true/false。")
        if summary and anchor not in summary_targets:
            raise TemplateError(f"审核发现 {finding_id} 缺少首页摘要到正文的链接：{anchor}。")

    if cover_targets - indexed_cover:
        raise TemplateError("首页缺项未登记到 findings：" + "、".join(sorted(cover_targets - indexed_cover)))


def validate_submission_cover(data: dict) -> None:
    """Check the vendor submission cover before rendering any pages."""
    cover, *details = data["pages"]
    blocks = cover["blocks"]
    navigation = blocks[-1] if len(blocks) > 2 and blocks[-1]["type"] == "paragraph" else None
    content = blocks[:-1] if navigation else blocks
    kinds = [block["type"] for block in content]
    if kinds not in (
        ["heading", "paragraph", "heading", "tree"],
        ["heading", "paragraph", "heading", "tree", "heading", "tree"],
    ):
        raise TemplateError("首页须依次为标题、简短摘要与图例、阶段标题和目录树，可再放第二组阶段标题和目录树，末尾可加导航。")
    stages = [block["text"] for block in content[2::2]]
    if stages not in (["厂商送审包"], ["GitHub PR 候选"], ["厂商送审包", "GitHub PR 候选"]):
        raise TemplateError("阶段标题使用「厂商送审包」和「GitHub PR 候选」，两者都适用时按此顺序。")
    if navigation and _has_non_navigation_text(navigation["text"]):
        raise TemplateError("提交指南首页目录后的段落只放页内导航链接。")

    detail_anchors = {
        block["anchor"]
        for page in details
        for block in page["blocks"]
        if block["type"] == "heading" and block.get("anchor")
    }
    used_targets = set()
    for row in (row for tree in content[3::2] for row in tree["rows"]):
        note = row.get("note", "")
        label = re.split(r"\[\[", note, maxsplit=1)[0].strip()
        marked_missing = label == "缺" or label.startswith(("缺：", "缺:"))
        if (row.get("status") == "missing") != marked_missing:
            raise TemplateError(f"首页目录行 {row['line'].strip()} 的红色状态与「缺」标记须一致。")
        if not marked_missing:
            continue
        targets = re.findall(r"\[\[[^\[\]|]+\|#([^\[\]]+)\]\]", note)
        if len(targets) != 1 or targets[0] not in detail_anchors:
            raise TemplateError(f"首页缺项 {row['line'].strip()} 须有一个指向后页做法标题的链接。")
        if targets[0] in used_targets:
            raise TemplateError(f"首页缺项 {row['line'].strip()} 与另一项共用链接，请拆出各自的做法标题。")
        used_targets.add(targets[0])
    if "findings" in data:
        summary_targets = set(re.findall(r"\[\[[^\[\]|]+\|#([^\[\]]+)\]\]", content[1]["text"]))
        validate_findings(data["findings"], details, used_targets, summary_targets)


def build(data: dict, out: Path | None, check_only: bool = False, submission: bool = False) -> dict:
    register_fonts()
    validate(data)
    if submission or data["schema"] == SCHEMA:
        validate_submission_cover(data)

    for pi, page in enumerate(data["pages"], 1):
        _measure_page(page["blocks"], pi)

    doc = BaseDocTemplate(
        BytesIO(),
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=BOTTOM_MARGIN,
        title=data["meta"]["document_title"],
        author=data["meta"].get("author", data["meta"]["document_title"]),
        subject=data["meta"].get("subject", "R2C 厂商材料审核与补充指导"),
        initialFontName=FONT_REGULAR,
        initialFontSize=10,
    )
    doc._r2c_footer = data["meta"]["footer"]
    frame = Frame(
        MARGIN,
        BOTTOM_MARGIN,
        FRAME_W,
        FRAME_H,
        id="main",
        leftPadding=FRAME_PAD,
        rightPadding=FRAME_PAD,
        topPadding=FRAME_PAD,
        bottomPadding=FRAME_PAD,
    )
    doc.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=_on_page)])

    story: list[Flowable] = []
    for pi, page in enumerate(data["pages"]):
        if pi:
            story.append(PageBreak())
        story.extend(_build_page(page["blocks"]))

    buf: BytesIO = doc.filename
    doc.build(story)
    actual = doc.page
    expected = len(data["pages"])
    if actual != expected:
        raise TemplateError(
            f"实际排版 {actual} 页，与 JSON 的 {expected} 页不一致。"
            "说明某页在真实排版中溢出；已停止写出。请缩短该页内容或显式拆页。"
        )
    pdf = buf.getvalue()
    if len(pdf) < 1000:
        raise TemplateError("生成的 PDF 异常小，已停止写出。")
    if out is not None and not check_only:
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.name + ".tmp")
        tmp.write_bytes(pdf)
        os.replace(tmp, out)
    return {"pages": actual, "bytes": len(pdf), "out": str(out) if out else None}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="R2C 厂商评审 PDF 模板（只填 JSON）")
    ap.add_argument("--data", required=True, help="结构化评审数据 JSON")
    ap.add_argument("--out", help="输出 PDF；--check 时可省略")
    ap.add_argument("--check", action="store_true", help="只校验与试排版，不写 PDF")
    ap.add_argument("--submission", action="store_true", help="启用厂商提交前补齐指南的首页检查")
    args = ap.parse_args(argv)
    try:
        raw = Path(args.data).read_text(encoding="utf-8")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise TemplateError(
                f"JSON 解析失败：{args.data}:{exc.lineno}:{exc.colno} {exc.msg}\n"
                "请检查逗号、引号、注释和尾随逗号（普通 JSON 不支持注释）。"
            ) from exc
        if not args.out and not args.check:
            raise TemplateError("缺少 --out；或加 --check 只校验。")
        result = build(data, Path(args.out) if args.out else None, check_only=args.check, submission=args.submission)
        print(
            "OK: %d 页, %.1f KB%s"
            % (result["pages"], result["bytes"] / 1024.0, "" if args.check else f" -> {result['out']}")
        )
        if args.check:
            print("仅校验，未写 PDF。")
        return 0
    except TemplateError as exc:
        print("错误：%s" % exc, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # 兜底：任何排版/写文件异常都不能留下半份 PDF
        print(f"错误：渲染失败（{type(exc).__name__}）：{exc}", file=sys.stderr)
        print("未写出 PDF。请检查 JSON 区块尺寸，或用 --check 定位；不要改为自动裁切。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
