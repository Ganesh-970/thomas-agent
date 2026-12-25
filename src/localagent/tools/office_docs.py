"""Offline Office & PDF tools: read/create PDF, DOCX, animated PPTX (OOXML), and create/read/edit XLSX."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from localagent.tools.paths import resolve_path
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec


def extract_document_text(path: Path, max_chars: int = 120_000) -> str | None:
    """Extract readable text from .pdf, .docx, .pptx, or .xlsx files; return None if unsupported."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        chunks: list[str] = []
        for idx, page in enumerate(reader.pages, start=1):
            txt = (page.extract_text() or "").strip()
            chunks.append(f"--- Page {idx} ---\n{txt}" if txt else f"--- Page {idx} (empty/scanned) ---")
            if sum(len(c) for c in chunks) > max_chars:
                break
        return "\n\n".join(chunks)[:max_chars]

    if ext == ".docx":
        from docx import Document

        doc = Document(str(path))
        lines = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                lines.append(" | ".join(cell.text.strip() for cell in row.cells))
        return "\n".join(lines)[:max_chars]

    if ext == ".pptx":
        from pptx import Presentation

        prs = Presentation(str(path))
        blocks: list[str] = []
        for idx, slide in enumerate(prs.slides, start=1):
            texts: list[str] = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    t = shape.text_frame.text.strip()
                    if t:
                        texts.append(t)
            note = ""
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                note = slide.notes_slide.notes_text_frame.text.strip()
            block = f"--- Slide {idx} ---\n" + "\n".join(texts)
            if note:
                block += f"\n[Notes]: {note}"
            blocks.append(block)
        return "\n\n".join(blocks)[:max_chars]

    if ext == ".xlsx":
        import openpyxl

        wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
        try:
            blocks = []
            for name in wb.sheetnames:
                ws = wb[name]
                rows_txt: list[str] = []
                for r_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                    if r_idx > 200:
                        rows_txt.append("... [truncated at 200 rows]")
                        break
                    if any(v is not None for v in row):
                        rows_txt.append(" | ".join("" if v is None else str(v) for v in row))
                blocks.append(f"=== Sheet: {name} ===\n" + "\n".join(rows_txt))
            return "\n\n".join(blocks)[:max_chars]
        finally:
            wb.close()

    return None


def _inject_slide_transition(slide: Any, kind: str = "fade") -> None:
    """Attach a real OOXML PowerPoint slide transition element (<p:transition>)."""
    from lxml import etree

    ns_p = "http://schemas.openxmlformats.org/presentationml/2006/main"
    trans = etree.Element(f"{{{ns_p}}}transition", spd="med", advClick="1")
    tag_map = {"fade": "fade", "push": "push", "wipe": "wipe", "cover": "cover", "split": "split"}
    child_tag = tag_map.get(kind.lower(), "fade")
    etree.SubElement(trans, f"{{{ns_p}}}{child_tag}")
    sld = slide._element
    # Remove any existing transition before inserting
    for old in sld.findall(f"{{{ns_p}}}transition"):
        sld.remove(old)
    clr = sld.find(f"{{{ns_p}}}clrMapOvr")
    if clr is not None:
        sld.insert(list(sld).index(clr) + 1, trans)
    else:
        sld.append(trans)


def _inject_shape_animations(slide: Any, shape_ids: list[int], delay_ms: int = 250) -> None:
    """Attach valid OOXML entrance fade-in animations (<p:timing>) so PowerPoint animates shapes."""
    if not shape_ids:
        return
    from lxml import etree

    ns_p = "http://schemas.openxmlformats.org/presentationml/2006/main"
    c_id = 1
    effect_nodes = []
    for i, spid in enumerate(shape_ids):
        c_tn_par = c_id
        c_id += 1
        c_tn_set = c_id
        c_id += 1
        c_tn_anim = c_id
        c_id += 1
        node_type = "clickEffect" if i == 0 else "afterEffect"
        effect_nodes.append(
            f"""
            <p:par xmlns:p="{ns_p}">
              <p:cTn id="{c_tn_par}" presetID="10" presetClass="entr" presetSubtype="0" fill="hold" nodeType="{node_type}">
                <p:stCondLst><p:cond delay="{0 if i == 0 else delay_ms}"/></p:stCondLst>
                <p:childTnLst>
                  <p:set>
                    <p:cBhvr>
                      <p:cTn id="{c_tn_set}" dur="1" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst></p:cTn>
                      <p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl>
                      <p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst>
                    </p:cBhvr>
                    <p:to><p:strVal val="visible"/></p:to>
                  </p:set>
                  <p:animEffect transition="in" filter="fade">
                    <p:cBhvr>
                      <p:cTn id="{c_tn_anim}" dur="450"/>
                      <p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl>
                    </p:cBhvr>
                  </p:animEffect>
                </p:childTnLst>
              </p:cTn>
            </p:par>"""
        )

    timing_xml = f"""
    <p:timing xmlns:p="{ns_p}">
      <p:tnLst>
        <p:par>
          <p:cTn id="100" dur="indefinite" restart="never" nodeType="tmRoot">
            <p:childTnLst>
              <p:seq concurrent="1" nextAc="seek">
                <p:cTn id="101" dur="indefinite" nodeType="mainSeq">
                  <p:childTnLst>
                    <p:par>
                      <p:cTn id="102" fill="hold">
                        <p:stCondLst><p:cond delay="indefinite"/></p:stCondLst>
                        <p:childTnLst>
                          <p:par>
                            <p:cTn id="103" fill="hold">
                              <p:stCondLst><p:cond delay="0"/></p:stCondLst>
                              <p:childTnLst>
                                {''.join(effect_nodes)}
                              </p:childTnLst>
                            </p:cTn>
                          </p:par>
                        </p:childTnLst>
                      </p:cTn>
                    </p:par>
                  </p:childTnLst>
                </p:cTn>
                <p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>
                <p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst>
              </p:seq>
            </p:childTnLst>
          </p:cTn>
        </p:par>
      </p:tnLst>
    </p:timing>"""
    timing_el = etree.fromstring(timing_xml)
    sld = slide._element
    for old in sld.findall(f"{{{ns_p}}}timing"):
        sld.remove(old)
    sld.append(timing_el)


def _resolve_output(raw_path: str, ctx: ToolContext, default_ext: str) -> Path:
    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    out = rp.real_path
    if out.suffix.lower() != default_ext:
        out = out.with_suffix(default_ext)
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


async def tool_create_pdf(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    out = _resolve_output(str(args["path"]), ctx, ".pdf")
    title = str(args.get("title", out.stem))
    content = str(args.get("content", ""))

    decision = await ctx.permissions.request_approval(
        tool_name="create_pdf",
        summary=f"Create PDF '{out.name}' ({len(content)} chars)",
        preview=f"PDF: {out}\nTitle: {title}\n\n{content[:800]}",
        preview_kind="content",
        outside_root=not resolve_path(str(out), ctx.cwd, ctx.allowed_extra_roots).within_root,
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}

    def _build() -> int:
        from fpdf import FPDF

        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 18)
        pdf.cell(0, 12, title.encode("latin-1", "replace").decode("latin-1"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
        pdf.set_font("Helvetica", "", 11)
        for line in content.splitlines():
            safe = line.encode("latin-1", "replace").decode("latin-1")
            pdf.multi_cell(0, 6.5, safe)
        pdf.output(str(out))
        return out.stat().st_size

    size = await asyncio.to_thread(_build)
    return {"path": str(out), "bytes_written": size, "title": title, "approved": True}


async def tool_create_docx(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    out = _resolve_output(str(args["path"]), ctx, ".docx")
    title = str(args.get("title", out.stem))
    sections = list(args.get("sections", []))
    body = str(args.get("content", ""))

    decision = await ctx.permissions.request_approval(
        tool_name="create_docx",
        summary=f"Create Word document '{out.name}'",
        preview=f"DOCX: {out}\nTitle: {title}\nSections: {len(sections)}",
        preview_kind="content",
        outside_root=not resolve_path(str(out), ctx.cwd, ctx.allowed_extra_roots).within_root,
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}

    def _build() -> int:
        from docx import Document

        doc = Document()
        doc.add_heading(title, level=0)
        if body:
            for para in body.split("\n\n"):
                if para.strip():
                    doc.add_paragraph(para.strip())
        for sec in sections:
            if isinstance(sec, dict):
                if sec.get("heading"):
                    doc.add_heading(str(sec["heading"]), level=1)
                if sec.get("text"):
                    doc.add_paragraph(str(sec["text"]))
                for b in sec.get("bullets", []):
                    doc.add_paragraph(str(b), style="List Bullet")
        doc.save(str(out))
        return out.stat().st_size

    size = await asyncio.to_thread(_build)
    return {"path": str(out), "bytes_written": size, "title": title, "approved": True}


async def tool_create_pptx(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    out = _resolve_output(str(args["path"]), ctx, ".pptx")
    title = str(args.get("title", out.stem))
    subtitle = str(args.get("subtitle", "Created locally by LocalAgent"))
    slides = list(args.get("slides", []))
    theme = str(args.get("theme", "dark")).lower()
    animate = bool(args.get("animate", True))
    transition = str(args.get("transition", "fade"))

    decision = await ctx.permissions.request_approval(
        tool_name="create_pptx",
        summary=f"Create {'animated ' if animate else ''}PPTX '{out.name}' ({len(slides) + 1} slides, theme={theme})",
        preview=f"PPTX: {out}\nTitle: {title}\nTransition: {transition} | Animate: {animate}\nSlides: {len(slides)}",
        preview_kind="content",
        outside_root=not resolve_path(str(out), ctx.cwd, ctx.allowed_extra_roots).within_root,
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}

    def _build() -> tuple[int, int]:
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.util import Inches, Pt

        palette = {
            "dark": (RGBColor(13, 16, 23), RGBColor(248, 250, 252), RGBColor(255, 85, 85), RGBColor(26, 31, 46)),
            "light": (RGBColor(248, 250, 252), RGBColor(15, 23, 42), RGBColor(220, 68, 55), RGBColor(232, 238, 246)),
            "ocean": (RGBColor(10, 25, 47), RGBColor(230, 241, 255), RGBColor(100, 255, 218), RGBColor(17, 34, 64)),
        }
        bg_c, fg_c, acc_c, card_c = palette.get(theme, palette["dark"])

        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        blank = prs.slide_layouts[6]

        def _paint_bg(slide: Any) -> None:
            fill = slide.background.fill
            fill.solid()
            fill.fore_color.rgb = bg_c

        # Title slide
        s0 = prs.slides.add_slide(blank)
        _paint_bg(s0)
        stripe = s0.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(2.2), Inches(0.18), Inches(2.7))
        stripe.fill.solid()
        stripe.fill.fore_color.rgb = acc_c
        stripe.line.fill.background()

        tb = s0.shapes.add_textbox(Inches(1.25), Inches(2.25), Inches(10.8), Inches(1.8))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = title
        p.font.size = Pt(46)
        p.font.bold = True
        p.font.color.rgb = fg_c

        sub_tb = s0.shapes.add_textbox(Inches(1.25), Inches(4.05), Inches(10.8), Inches(1.0))
        sf = sub_tb.text_frame
        sf.word_wrap = True
        sp = sf.paragraphs[0]
        sp.text = subtitle
        sp.font.size = Pt(22)
        sp.font.color.rgb = acc_c

        if animate:
            _inject_slide_transition(s0, transition)
            _inject_shape_animations(s0, [tb.shape_id, sub_tb.shape_id])

        # Content slides
        for spec in slides:
            if not isinstance(spec, dict):
                continue
            sl = prs.slides.add_slide(blank)
            _paint_bg(sl)
            anim_ids: list[int] = []

            # Top accent bar
            bar = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.12))
            bar.fill.solid()
            bar.fill.fore_color.rgb = acc_c
            bar.line.fill.background()

            # Slide title
            htb = sl.shapes.add_textbox(Inches(0.8), Inches(0.55), Inches(11.7), Inches(0.9))
            hp = htb.text_frame.paragraphs[0]
            hp.text = str(spec.get("title", "Slide"))
            hp.font.size = Pt(34)
            hp.font.bold = True
            hp.font.color.rgb = fg_c
            anim_ids.append(htb.shape_id)

            bullets = [str(b) for b in spec.get("bullets", [])]
            has_img = bool(spec.get("image") and Path(str(spec["image"])).is_file())
            content_w = Inches(6.8) if has_img else Inches(11.7)

            # Card container for bullets
            if bullets or spec.get("text"):
                card = sl.shapes.add_shape(
                    MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.8), Inches(1.7), content_w, Inches(4.9)
                )
                card.fill.solid()
                card.fill.fore_color.rgb = card_c
                card.line.fill.background()

                btb = sl.shapes.add_textbox(Inches(1.15), Inches(2.05), content_w - Inches(0.65), Inches(4.3))
                btf = btb.text_frame
                btf.word_wrap = True
                if spec.get("text"):
                    bp = btf.paragraphs[0]
                    bp.text = str(spec["text"])
                    bp.font.size = Pt(20)
                    bp.font.color.rgb = fg_c
                for i, b_text in enumerate(bullets):
                    bp = btf.paragraphs[0] if (i == 0 and not spec.get("text")) else btf.add_paragraph()
                    bp.text = f"▸  {b_text}"
                    bp.font.size = Pt(21)
                    bp.space_after = Pt(14)
                    bp.font.color.rgb = fg_c
                anim_ids.append(btb.shape_id)

            if has_img:
                pic = sl.shapes.add_picture(str(spec["image"]), Inches(8.0), Inches(1.85), width=Inches(4.5))
                anim_ids.append(pic.shape_id)

            if spec.get("notes"):
                sl.notes_slide.notes_text_frame.text = str(spec["notes"])

            if animate:
                _inject_slide_transition(sl, transition)
                _inject_shape_animations(sl, anim_ids)

        prs.save(str(out))
        return out.stat().st_size, len(prs.slides)

    size, count = await asyncio.to_thread(_build)
    return {
        "path": str(out),
        "bytes_written": size,
        "slides": count,
        "animated": animate,
        "transition": transition,
        "theme": theme,
        "approved": True,
    }


async def tool_create_xlsx(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    out = _resolve_output(str(args["path"]), ctx, ".xlsx")
    sheets = list(args.get("sheets", []))
    if not sheets:
        raise ValueError("Provide at least one sheet: [{name, headers, rows, chart?}].")

    decision = await ctx.permissions.request_approval(
        tool_name="create_xlsx",
        summary=f"Create Excel workbook '{out.name}' ({len(sheets)} sheet(s))",
        preview=f"XLSX: {out}\nSheets: {', '.join(str(s.get('name', 'Sheet')) for s in sheets)}",
        preview_kind="content",
        outside_root=not resolve_path(str(out), ctx.cwd, ctx.allowed_extra_roots).within_root,
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}

    def _build() -> int:
        import openpyxl
        from openpyxl.chart import BarChart, LineChart, Reference
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter

        wb = openpyxl.Workbook()
        wb.remove(wb.active)  # remove default blank sheet

        header_fill = PatternFill(start_color="1F2937", end_color="1F2937", fill_type="solid")
        header_font = Font(color="FFFFFF", bold=True)

        for s_spec in sheets:
            name = str(s_spec.get("name", "Sheet1"))[:31]
            ws = wb.create_sheet(title=name)
            headers = list(s_spec.get("headers", []))
            rows = list(s_spec.get("rows", []))

            if headers:
                ws.append(headers)
                for col_i in range(1, len(headers) + 1):
                    cell = ws.cell(row=1, column=col_i)
                    cell.fill = header_fill
                    cell.font = header_font
                ws.freeze_panes = "A2"

            for r in rows:
                ws.append(list(r))

            # Auto-fit column widths safely
            for col in ws.columns:
                max_len = max((len(str(c.value or "")) for c in col), default=8)
                col_letter = get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = min(48, max(10, max_len + 3))

            # Optional chart
            chart_kind = s_spec.get("chart")
            if chart_kind and headers and rows and len(headers) >= 2:
                ch = LineChart() if str(chart_kind).lower() == "line" else BarChart()
                ch.title = str(s_spec.get("chart_title", f"{name} Chart"))
                data_ref = Reference(ws, min_col=2, max_col=len(headers), min_row=1, max_row=len(rows) + 1)
                cats_ref = Reference(ws, min_col=1, min_row=2, max_row=len(rows) + 1)
                ch.add_data(data_ref, titles_from_data=True)
                ch.set_categories(cats_ref)
                ws.add_chart(ch, f"A{len(rows) + 4}")

        wb.save(str(out))
        return out.stat().st_size

    size = await asyncio.to_thread(_build)
    return {"path": str(out), "bytes_written": size, "sheets": len(sheets), "approved": True}


async def tool_read_xlsx(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    rp = resolve_path(str(args["path"]), ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.is_file():
        raise FileNotFoundError(f"Excel file not found: {args['path']}")
    sheet_arg = args.get("sheet")
    max_rows = max(1, min(1000, int(args.get("max_rows", 200))))

    def _read() -> dict[str, Any]:
        import openpyxl

        wb = openpyxl.load_workbook(str(target), data_only=False)
        try:
            names = [str(sheet_arg)] if sheet_arg else list(wb.sheetnames)
            data: dict[str, list[list[Any]]] = {}
            for nm in names:
                ws = wb[nm]
                rows: list[list[Any]] = []
                for idx, r in enumerate(ws.iter_rows(values_only=True), start=1):
                    if idx > max_rows:
                        break
                    rows.append(["" if v is None else v for v in r])
                data[nm] = rows
            return {"path": str(target), "sheet_names": list(wb.sheetnames), "sheets": data}
        finally:
            wb.close()

    return await asyncio.to_thread(_read)


async def tool_edit_xlsx(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    rp = resolve_path(str(args["path"]), ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.is_file():
        raise FileNotFoundError(f"Excel file not found: {args['path']}")

    sheet_name = str(args.get("sheet", ""))
    updates: dict[str, Any] = dict(args.get("updates", {}))  # {"B2": 42, "C2": "=B2*2"}
    append_rows: list[list[Any]] = list(args.get("append_rows", []))

    preview_lines = [f"Edit XLSX: {target} (sheet={sheet_name or 'active'})"]
    for ref, val in updates.items():
        preview_lines.append(f"  {ref} = {val!r}")
    for r in append_rows:
        preview_lines.append(f"  + row {r}")

    decision = await ctx.permissions.request_approval(
        tool_name="edit_xlsx",
        summary=f"Edit '{target.name}' ({len(updates)} cell(s), {len(append_rows)} appended row(s))",
        preview="\n".join(preview_lines),
        preview_kind="diff",
        outside_root=not rp.within_root,
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}

    def _edit() -> dict[str, Any]:
        import openpyxl

        wb = openpyxl.load_workbook(str(target))
        if sheet_name:
            ws = wb[sheet_name] if sheet_name in wb.sheetnames else wb.create_sheet(title=sheet_name[:31])
        else:
            ws = wb.active
        for ref, val in updates.items():
            ws[str(ref).upper()] = val
        for row in append_rows:
            ws.append(list(row))
        wb.save(str(target))
        return {
            "path": str(target),
            "sheet": ws.title,
            "cells_updated": len(updates),
            "rows_appended": len(append_rows),
            "bytes": target.stat().st_size,
            "approved": True,
        }

    return await asyncio.to_thread(_edit)


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="create_pdf",
            description="Create a formatted local PDF file.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "title": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
            handler=tool_create_pdf,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="create_docx",
            description="Create a formatted Word (.docx) document with headings and bullets.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "title": {"type": "string"},
                    "content": {"type": "string"},
                    "sections": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "heading": {"type": "string"},
                                "text": {"type": "string"},
                                "bullets": {"type": "array", "items": {"type": "string"}},
                            },
                        },
                    },
                },
                "required": ["path", "title"],
            },
            handler=tool_create_docx,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="create_pptx",
            description="Create a styled 16:9 PowerPoint (.pptx) with native OOXML transitions and animations.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "title": {"type": "string"},
                    "subtitle": {"type": "string"},
                    "theme": {"type": "string", "enum": ["dark", "light", "ocean"], "default": "dark"},
                    "animate": {"type": "boolean", "default": True},
                    "transition": {"type": "string", "enum": ["fade", "push", "wipe", "cover", "split"], "default": "fade"},
                    "slides": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "text": {"type": "string"},
                                "bullets": {"type": "array", "items": {"type": "string"}},
                                "image": {"type": "string"},
                                "notes": {"type": "string"},
                            },
                        },
                    },
                },
                "required": ["path", "title", "slides"],
            },
            handler=tool_create_pptx,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="create_xlsx",
            description="Create a styled Excel (.xlsx) workbook with headers, formulas, and optional charts.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "sheets": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "headers": {"type": "array"},
                                "rows": {"type": "array"},
                                "chart": {"type": "string", "enum": ["bar", "line"]},
                                "chart_title": {"type": "string"},
                            },
                        },
                    },
                },
                "required": ["path", "sheets"],
            },
            handler=tool_create_xlsx,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="read_xlsx",
            description="Read sheet names, cell values, and formulas from an Excel (.xlsx) workbook.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "sheet": {"type": "string"},
                    "max_rows": {"type": "integer", "default": 200},
                },
                "required": ["path"],
            },
            handler=tool_read_xlsx,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="edit_xlsx",
            description="Edit specific cells/formulas or append rows in an existing Excel (.xlsx) workbook.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "sheet": {"type": "string"},
                    "updates": {"type": "object"},
                    "append_rows": {"type": "array"},
                },
                "required": ["path"],
            },
            handler=tool_edit_xlsx,
            read_only=False,
            parallel_safe=False,
        )
    )
