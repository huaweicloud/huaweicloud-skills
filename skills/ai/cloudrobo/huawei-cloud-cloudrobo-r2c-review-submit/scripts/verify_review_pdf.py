#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""校验 R2C 模板生成的 PDF：页数/字体嵌入/边界/重叠/双栏基线（按输入 N/A）/图内文字/链接/页码/外发清单与路径边界，并输出四页拼图。

本脚本只读文件，不修改 PDF。需要 PyMuPDF（fitz）。用与构建相同的、已装依赖的解释器运行：

    python3 <skill>/scripts/verify_review_pdf.py \
        --pdf out.pdf --data review.json --report out.verify.json \
        --contact-sheet contact_sheet.png

若当前解释器缺 PyMuPDF：pip install pymupdf，或设 R2C_VERIFY_PYTHON 指向已装解释器，
或改用已装 reportlab+Pillow+PyMuPDF 的同一解释器（推荐，构建/校验一致）。
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import fitz

PAGE_W, PAGE_H = 595.2756, 841.8898
FRAME_LEFT = 57.0
FRAME_RIGHT = 538.3
FRAME_TOP = 51.4
FRAME_BOTTOM = 784.9
FOOTER_BAND = 795.0

TONE_FILLS = [
    (0.9098, 0.9451, 0.9725),
    (0.9098, 0.9608, 0.9137),
    (1.0, 0.9529, 0.8784),
    (0.9686, 0.9686, 0.9686),
]


def norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def lines_of(page: fitz.Page) -> list[dict]:
    out = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = "".join(span["text"] for span in line["spans"]).strip()
            if not text:
                continue
            out.append(
                {
                    "text": text,
                    "bbox": tuple(round(v, 2) for v in line["bbox"]),
                    "spans": line["spans"],
                }
            )
    return out


def walk_strings(obj):
    if isinstance(obj, dict):
        for v in obj.values():
            yield from walk_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_strings(v)
    elif isinstance(obj, str):
        yield obj


def anchors_of(data: dict) -> dict[str, tuple[int, str]]:
    out: dict[str, tuple[int, str]] = {}
    for pi, page in enumerate(data["pages"], 1):
        for block in page["blocks"]:
            if block.get("type") == "heading" and block.get("anchor"):
                out[block["anchor"]] = (pi, block["text"])
    return out


def links_of(data: dict) -> tuple[list[str], list[str]]:
    internal, external = [], []
    for s in walk_strings(data):
        for m in re.finditer(r"\[\[([^\]|]+)\|([^\]]+)\]\]", s):
            href = m.group(2).strip()
            (internal if href.startswith("#") else external).append(href)
    return internal, external


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="校验 R2C 评审 PDF")
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--report", help="报告 JSON；默认与 PDF 同目录")
    ap.add_argument("--contact-sheet", help="输出低分辨率四页拼图 PNG")
    ap.add_argument("--zoom", type=float, default=0.8, help="拼图分辨率，默认 0.8（低分辨率）")
    args = ap.parse_args(argv)

    try:
        import fitz  # PyMuPDF
    except ImportError:
        print(
            "错误：校验 PDF 需要 PyMuPDF。请在当前解释器安装：pip install pymupdf。",
            file=sys.stderr,
        )
        return 1

    pdf_path = Path(args.pdf)
    data = json.loads(Path(args.data).read_text(encoding="utf-8"))
    report: dict = {"pdf": str(pdf_path), "data": args.data, "pass": False, "checks": []}
    checks = report["checks"]

    def check(name: str, ok: bool, detail: str) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    try:
        doc = fitz.open(pdf_path)
    except Exception as exc:
        print(f"错误：无法打开 PDF {pdf_path}: {exc}", file=sys.stderr)
        return 2

    expected_pages = len(data.get("pages", []))
    check("page_count", doc.page_count == expected_pages, f"pdf={doc.page_count} json={expected_pages}")
    sizes = {(round(p.rect.width, 1), round(p.rect.height, 1)) for p in doc}
    check("a4", sizes == {(595.3, 841.9)}, f"sizes={sorted(sizes)}")

    # 1) 字体：只用嵌入的宋体 Regular/Bold，正文不得落回 Helvetica。
    span_fonts: set[str] = set()
    helvetica_spans: list[tuple[int, str]] = []
    for pno, page in enumerate(doc, 1):
        for line in lines_of(page):
            for span in line["spans"]:
                if not span["text"].strip():
                    continue
                span_fonts.add(span["font"])
                if any(x in span["font"] for x in ("Helvetica", "Arial", "Times", "Courier")):
                    helvetica_spans.append((pno, span["text"][:20]))
    check("no_latin_fallback", not helvetica_spans, f"spans={helvetica_spans[:5]}")
    bold_markers = ("Bold", "SemiBold", "DemiBold", "Demi", "Medium")
    bad_markers = ("Light", "Black", "Heavy")
    has_bold = any(any(m in f for m in bold_markers) for f in span_fonts)
    has_regular = any(not any(m in f for m in bold_markers + bad_markers) for f in span_fonts)
    weights_ok = has_regular and has_bold
    check("cjk_regular_and_bold", weights_ok, f"fonts={sorted(span_fonts)}")
    bad_weights = [f for f in span_fonts if any(m in f for m in bad_markers)]
    check("no_light_or_black_weight", not bad_weights, f"bad={bad_weights}")

    used_fonts = set(span_fonts)
    embed_ok = True
    embed_detail = []
    for pno, page in enumerate(doc, 1):
        for f in page.get_fonts(full=True):
            xref, ext, ftype, basefont = f[0], f[1], f[2], f[3]
            if not any(basefont.endswith("+" + u) or basefont == u or u in basefont for u in used_fonts):
                continue
            if ext == "n/a":
                embed_ok = False
                embed_detail.append(f"p{pno}:{basefont} 未嵌入")
                continue
            try:
                content = doc.extract_font(xref)[3]
            except Exception:
                content = b""
            if not content:
                embed_ok = False
                embed_detail.append(f"p{pno}:{basefont} 无字体流")
            elif "+" not in basefont:
                embed_detail.append(f"p{pno}:{basefont} 非子集命名（可接受但请确认嵌入）")
    check("fonts_embedded", embed_ok, "; ".join(embed_detail) or "all used fonts embedded")

    # 2) 边界：正文/图/框都在版心内，页脚在页脚带。
    out_of_frame = []
    footer_ok = True
    for pno, page in enumerate(doc, 1):
        for line in lines_of(page):
            x0, y0, x1, y1 = line["bbox"]
            if y0 >= FOOTER_BAND:
                if not (50 <= x0 and x1 <= 545 and 795 <= y0 <= 815):
                    footer_ok = False
                continue
            if x0 < FRAME_LEFT - 0.8 or x1 > FRAME_RIGHT + 0.8 or y0 < FRAME_TOP - 0.8 or y1 > FRAME_BOTTOM + 0.8:
                out_of_frame.append((pno, [round(v, 1) for v in line["bbox"]], line["text"][:28]))
    check("content_inside_frame", not out_of_frame, f"out={out_of_frame[:5]}")
    check("footer_inside_band", footer_ok, "footer/page number within footer band")

    drawings_out = []
    for pno, page in enumerate(doc, 1):
        for dr in page.get_drawings():
            r = dr["rect"]
            if r.width <= 1 or r.height <= 1 or r.height > 800:
                continue
            if r.x0 < FRAME_LEFT - 1.2 or r.x1 > FRAME_RIGHT + 1.2 or r.y0 < FRAME_TOP - 1.2 or r.y1 > FRAME_BOTTOM + 1.2:
                drawings_out.append((pno, [round(v, 1) for v in r]))
    check("drawings_inside_frame", not drawings_out, f"out={drawings_out[:5]}")

    # 3) 文字重叠（按行比较；同页同位置不应有两段文字）。
    overlaps = []
    for pno, page in enumerate(doc, 1):
        ls = lines_of(page)
        for i in range(len(ls)):
            a = ls[i]["bbox"]
            for j in range(i + 1, len(ls)):
                b = ls[j]["bbox"]
                ix = min(a[2], b[2]) - max(a[0], b[0])
                iy = min(a[3], b[3]) - max(a[1], b[1])
                if ix > 1.5 and iy > 1.5:
                    overlaps.append((pno, round(ix, 1), round(iy, 1), ls[i]["text"][:18], ls[j]["text"][:18]))
    check("no_text_overlap", not overlaps, f"overlaps={overlaps[:6]}")

    # 4) 双栏卡片基线：标题同一行、左右列同顶、分隔线不被文字跨越。
    #    厂商外发版不要求双栏；输入无 cards 区块时该项按 N/A 记录，存在 cards 时仍逐项检查。
    has_cards = any(b.get("type") == "cards" for p in data["pages"] for b in p["blocks"])
    card_ok = True
    card_detail = []
    for pi, page_data in enumerate(data["pages"]):
        page = doc[pi]
        ls = lines_of(page)
        for block in page_data["blocks"]:
            if block.get("type") != "cards":
                continue
            titles = [it["title"] for it in block["items"]]
            found = []
            for title in titles:
                nt = norm(title)
                cand = next((l for l in ls if norm(l["text"]).startswith(nt)), None)
                if cand is None:
                    card_ok = False
                    card_detail.append(f"p{pi + 1} 找不到卡片标题 {title!r}")
                else:
                    found.append(cand)
            if len(found) == len(titles) and len(found) >= 2:
                ys = [l["bbox"][1] for l in found]
                xs = [l["bbox"][0] for l in found]
                if max(ys) - min(ys) > 0.8:
                    card_ok = False
                    card_detail.append(f"p{pi + 1} 卡片标题基线不齐 {ys}")
                if not (xs[0] < xs[-1] - 100):
                    card_ok = False
                    card_detail.append(f"p{pi + 1} 卡片列未左右排布 {xs}")
                divider = (FRAME_LEFT + FRAME_RIGHT) / 2.0
                title_top = min(l["bbox"][1] for l in found)
                # 只检查卡片背景框内的文字，避免把卡片下方的编号条目算进来。
                card_box = None
                for dr in page.get_drawings():
                    r = dr["rect"]
                    fill = dr.get("fill")
                    if not fill or r.width < 400 or r.height < 30 or r.height > 180:
                        continue
                    if not all(abs(fill[k] - (0.949, 0.9647, 0.9804)[k]) < 0.02 for k in range(3)):
                        continue
                    if r.y0 - 2 <= title_top <= r.y1 + 2:
                        card_box = r
                        break
                if card_box is None:
                    card_ok = False
                    card_detail.append(f"p{pi + 1} 未找到卡片背景框")
                    continue
                for l in ls:
                    if l["bbox"][1] >= card_box.y0 - 1 and l["bbox"][3] <= card_box.y1 + 1:
                        if l["bbox"][0] < divider - 1 and l["bbox"][2] > divider + 1:
                            card_ok = False
                            card_detail.append(f"p{pi + 1} 文字跨越卡片分隔线：{l['text'][:20]}")
    if has_cards:
        check("two_column_baseline", card_ok, "; ".join(dict.fromkeys(card_detail)) or "cards aligned")
    else:
        check("two_column_baseline", True, "N/A：输入无 cards 区块（厂商外发版不要求已交付双栏）")

    # 5) 目录树/代码路径不被折断。
    all_lines = []
    for page in doc:
        all_lines.extend(l["text"] for l in lines_of(page))
    norm_lines = [norm(t) for t in all_lines]
    bad_code = []
    for s in walk_strings(data):
        for m in re.finditer(r"`([^`\n]+)`", s):
            token = m.group(1)
            if not any(norm(token) in nl for nl in norm_lines):
                bad_code.append(token)
        for m in re.finditer(r"[A-Za-z0-9_./{}-]{8,}\.(?:py|yaml|yml|tar\.gz|md|json|zip)", s):
            token = m.group(0)
            if "github" in token or "huaweicloud" in token or token.startswith("//"):
                continue  # URL 内部片段不是本地代码路径
            if not any(norm(token) in nl for nl in norm_lines):
                bad_code.append(token)
    for page_data in data["pages"]:
        for block in page_data["blocks"]:
            if block.get("type") == "tree":
                for row in block["rows"]:
                    if not any(norm(row["line"]) == nl for nl in norm_lines):
                        bad_code.append(row["line"])
    check("code_paths_unbroken", not bad_code, f"broken={list(dict.fromkeys(bad_code))[:8]}")

    # 6) 架构图：节点文字必须在自己框内；边标签与图例必须在页面内。
    diagram_ok = True
    diagram_detail = []
    diagram_pages = [i for i, p in enumerate(data["pages"]) if any(b.get("type") == "diagram" for b in p["blocks"])]
    for pi in diagram_pages:
        page = doc[pi]
        ls = lines_of(page)
        boxes = []
        for dr in page.get_drawings():
            r = dr["rect"]
            fill = dr.get("fill")
            if not fill or r.width < 110 or r.width > 400 or r.height < 38 or r.height > 130:
                continue
            if any(all(abs(fill[k] - t[k]) < 0.02 for k in range(3)) for t in TONE_FILLS):
                boxes.append(r)
        if len(boxes) < 2:
            diagram_ok = False
            diagram_detail.append(f"p{pi + 1} 未找到节点框")
            continue
        node_texts = []
        edge_labels = []
        for block in data["pages"][pi]["blocks"]:
            if block.get("type") != "diagram":
                continue
            for layer in block["layers"]:
                for node in layer["nodes"]:
                    node_texts.append(node["title"])
                    node_texts.extend(node.get("lines", []))
            for e in block.get("edges", []):
                if e.get("label"):
                    edge_labels.append(e["label"])
            for g in block.get("legend", []):
                node_texts.append(g["text"])
        for l in ls:
            n = norm(l["text"])
            if not n or not any(n in norm(t) for t in node_texts):
                continue
            # 图例文字在框外，跳过；其余节点文字必须落在某个节点框内。
            legend_hit = any(norm(l["text"]) == norm(g.get("text", "")) for block in data["pages"][pi]["blocks"] if block.get("type") == "diagram" for g in block.get("legend", []))
            if legend_hit:
                continue
            edge_hit = any(norm(l["text"]) == norm(e) for e in edge_labels)
            if edge_hit:
                if any(
                    l["bbox"][0] < r.x1 and l["bbox"][2] > r.x0 and l["bbox"][1] < r.y1 and l["bbox"][3] > r.y0
                    for r in boxes
                ):
                    diagram_ok = False
                    diagram_detail.append(f"p{pi + 1} 边标签压到节点框：{l['text'][:24]}")
                continue
            inside = any(
                l["bbox"][0] >= r.x0 - 1.5
                and l["bbox"][2] <= r.x1 + 1.5
                and l["bbox"][1] >= r.y0 - 1.5
                and l["bbox"][3] <= r.y1 + 1.5
                for r in boxes
            )
            if not inside:
                diagram_ok = False
                diagram_detail.append(f"p{pi + 1} 图内文字越界：{l['text'][:24]} {[round(v, 1) for v in l['bbox']]}")
        for e in edge_labels:
            if not any(norm(e) in norm(t) for t in all_lines):
                diagram_ok = False
                diagram_detail.append(f"p{pi + 1} 缺少边标签 {e!r}")
    if not diagram_pages:
        diagram_detail.append("无架构图（允许）")
    check("diagram_text_inside_boxes", diagram_ok, "; ".join(dict.fromkeys(diagram_detail)) or "ok")

    # 7) 链接：内部链接落到标题，外部链接为 http(s)；数量与 JSON 一致。
    anchors = anchors_of(data)
    exp_internal, exp_external = links_of(data)
    act_internal, act_external = [], []
    link_bad = []
    for pno, page in enumerate(doc, 1):
        for link in page.get_links():
            kind = link.get("kind")
            rect = link["from"]
            if rect.x0 < FRAME_LEFT - 2 or rect.x1 > FRAME_RIGHT + 2:
                link_bad.append(f"p{pno} 链接矩形越界")
            if kind == 2:
                uri = link.get("uri", "")
                if not re.match(r"^https?://[^/\s]+", uri):
                    link_bad.append(f"p{pno} 非法 URI {uri!r}")
                act_external.append(uri)
            elif kind == 1:
                target = link.get("page", -1)
                y = link.get("to").y if link.get("to") else -1
                if not (0 <= target < doc.page_count) or y < 0:
                    link_bad.append(f"p{pno} 内部链接目标无效 page={target} y={y}")
                    continue
                act_internal.append((pno, target + 1, round(y, 1)))
                tl = [l for l in lines_of(doc[target]) if y - 2 <= l["bbox"][1] <= y + 18]
                expected = {norm(t) for a, (ap, t) in anchors.items() if ap == target + 1}
                if not any(norm(l["text"]) in expected for l in tl):
                    link_bad.append(f"p{pno} 内部链接未落到标题 p{target + 1} y={y:.1f} 附近")
    check("link_count", len(act_internal) == len(exp_internal) and len(act_external) == len(exp_external),
          f"internal={len(act_internal)}/{len(exp_internal)} external={len(act_external)}/{len(exp_external)}")
    check("link_signatures", set(act_external) == set(exp_external), f"external={sorted(set(act_external))}")
    check("link_targets", not link_bad, "; ".join(link_bad[:6]) or "all links land on headings / valid https")
    report["internal_links"] = act_internal
    report["external_links"] = act_external

    # 8) 页脚与页码。
    footer = data["meta"]["footer"]
    foot_ok = True
    for pno, page in enumerate(doc, 1):
        texts = [l["text"].strip() for l in lines_of(page) if l["bbox"][1] >= FOOTER_BAND]
        if footer not in texts or str(pno) not in texts:
            foot_ok = False
    check("footer_and_page_numbers", foot_ok, f"footer={footer!r}")

    # 9) 替换字符/空页。
    all_text = "\n".join(page.get_text() for page in doc)
    check("no_replacement_glyph", "\ufffd" not in all_text, "no U+FFFD")
    # 9.5) 外发版内容边界：不做已交付清单式表述；不对文件名或 tests/ 做一刀切禁用。
    #      自动初筛可能漏判/误判，文件级语义由审阅人核对。
    delivered_list_markers = ["已交付文件", "已交付清单", "已交付项", "已交付材料", "已交付测试"]
    flat = all_text.replace("\n", "")
    hits = [m for m in delivered_list_markers if m in flat]
    check("vendor_scope_no_delivered_list", not hits,
          f"hits={hits}; 自动初筛，文件级语义由审阅人核对")
    # 9.6) 外发版不应暴露本机工作区路径。
    local_markers = ["/Users/", "/home/", "/private/", "/tmp/", "file://", "C:\\Users\\"]
    local_hits = [m for m in local_markers if m in flat]
    check("no_local_workspace_paths", not local_hits, f"hits={local_hits}")
    nonempty = all(page.get_text().strip() for page in doc)
    check("no_blank_page", nonempty, "every page has text")

    # 10) 低分辨率四页拼图（只输出 PNG，供人工/Codex 目检）。
    if args.contact_sheet:
        zoom = max(0.5, min(1.2, args.zoom))
        first = doc[0].get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        pw, ph = first.width, first.height
        gutter, label_h = 10, 16
        cols = 2
        rows = math.ceil(doc.page_count / cols)
        sw = cols * pw + gutter * (cols + 1)
        sh = rows * (ph + label_h) + gutter * (rows + 1)
        sheet = fitz.open()
        sp = sheet.new_page(width=sw, height=sh)
        sp.draw_rect(fitz.Rect(0, 0, sw, sh), color=(1, 1, 1), fill=(1, 1, 1))
        for i, page in enumerate(doc):
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            x = gutter + (i % cols) * (pw + gutter)
            y = gutter + (i // cols) * (ph + label_h + gutter) + label_h
            sp.insert_image(fitz.Rect(x, y, x + pix.width, y + pix.height), pixmap=pix)
            sp.insert_text((x + 2, y - 5), f"P{i + 1}", fontname="helv", fontsize=9, color=(0.25, 0.25, 0.25))
        out_pix = sp.get_pixmap(matrix=fitz.Matrix(1, 1), alpha=False)
        Path(args.contact_sheet).parent.mkdir(parents=True, exist_ok=True)
        out_pix.save(str(args.contact_sheet))
        check("contact_sheet", True, f"{args.contact_sheet} ({out_pix.width}x{out_pix.height})")

    report["pass"] = all(c["ok"] for c in checks)
    report["summary"] = {
        "pages": doc.page_count,
        "fonts": sorted(used_fonts),
        "internal_links": len(act_internal),
        "external_links": len(act_external),
    }
    report_path = Path(args.report) if args.report else pdf_path.with_suffix(".verify.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for c in checks:
        print(("PASS " if c["ok"] else "FAIL ") + c["check"] + " :: " + c["detail"])
    print(("OK " if report["pass"] else "FAIL ") + f"report -> {report_path}")
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
