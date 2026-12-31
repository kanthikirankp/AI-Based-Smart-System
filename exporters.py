import io
from collections import defaultdict
from typing import Dict, Any, List

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    HRFlowable,
)

from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT


SECTION_HEADERS = {
    "A": ("SECTION A — Short Answer Questions", "2 Marks Each"),
    "B": ("SECTION B — Descriptive / Analytical Questions", "5 Marks Each"),
    "C": ("SECTION C — Long Answer / Problem-Solving Questions", "10 Marks Each"),
}


def _group_by_section(questions: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for q in questions:
        m = int(q.get("marks", 0))
        sec = q.get("section") or ("A" if m == 2 else ("B" if m == 5 else "C"))
        grouped[sec].append(q)
    return grouped


def generate_pdf_bytes(paper: Dict[str, Any], include_metadata: bool = False) -> bytes:
    """Generates a crisp, print-ready university examination PDF using ReportLab."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=1.8 * cm,
        leftMargin=1.8 * cm,
        topMargin=1.6 * cm,
        bottomMargin=1.6 * cm,
        title=paper.get("title", "Examination Paper"),
    )

    styles = getSampleStyleSheet()
    primary = colors.HexColor("#1E3A8A")
    accent = colors.HexColor("#2563EB")
    muted = colors.HexColor("#475569")
    border_col = colors.HexColor("#CBD5E1")
    bg_soft = colors.HexColor("#EFF6FF")

    college_style = ParagraphStyle(
        "College", parent=styles["Heading1"], fontSize=14, textColor=primary,
        alignment=TA_CENTER, spaceAfter=2, fontName="Helvetica-Bold",
    )
    dept_style = ParagraphStyle(
        "Dept", parent=styles["Normal"], fontSize=10, textColor=muted,
        alignment=TA_CENTER, spaceAfter=4, fontName="Helvetica",
    )
    exam_style = ParagraphStyle(
        "Exam", parent=styles["Heading2"], fontSize=12, textColor=colors.HexColor("#0F172A"),
        alignment=TA_CENTER, spaceAfter=8, fontName="Helvetica-Bold",
    )
    sec_style = ParagraphStyle(
        "Section", parent=styles["Heading3"], fontSize=10.5, textColor=primary,
        fontName="Helvetica-Bold", spaceBefore=8, spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "Body", parent=styles["Normal"], fontSize=9.5, leading=13,
        textColor=colors.HexColor("#0F172A"), fontName="Helvetica",
    )
    meta_tag_style = ParagraphStyle(
        "MetaTag", parent=styles["Normal"], fontSize=7.5, leading=10,
        textColor=accent, fontName="Helvetica-Oblique",
    )
    small_style = ParagraphStyle(
        "Small", parent=styles["Normal"], fontSize=8.5, leading=11.5,
        textColor=muted, fontName="Helvetica",
    )
    marks_style = ParagraphStyle(
        "Marks", parent=styles["Normal"], fontSize=9.5, alignment=TA_RIGHT,
        textColor=colors.HexColor("#0F172A"), fontName="Helvetica-Bold",
    )

    elements = []

    # Header Block
    elements.append(Paragraph(paper.get("college_name", "National Institute of Engineering & Technology").upper(), college_style))
    elements.append(Paragraph(paper.get("department", "Department of Artificial Intelligence & Machine Learning"), dept_style))
    elements.append(Paragraph(paper.get("title", "Mid-Semester Examination"), exam_style))

    # Info bar
    meta_data = [
        [
            Paragraph(f"<b>Subject:</b> {paper.get('subject', '')} ({paper.get('subject_code', '')})", body_style),
            Paragraph(f"<b>Duration:</b> {paper.get('exam_duration', '2 Hours')}", body_style),
        ],
        [
            Paragraph(f"<b>Max. Marks:</b> {paper.get('achieved_marks', paper.get('total_marks', 50))}", body_style),
            Paragraph(
                f"<b>Status:</b> {'Validated Blueprint Compliant' if paper.get('status') == 'valid' else paper.get('status', '').upper()}",
                body_style,
            ),
        ],
    ]
    meta_table = Table(meta_data, colWidths=[11.5 * cm, 5.9 * cm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), bg_soft),
                ("BOX", (0, 0), (-1, -1), 0.75, accent),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, border_col),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(meta_table)
    elements.append(Spacer(1, 8))

    # General Instructions
    instructions = paper.get("instructions") or []
    if instructions:
        elements.append(Paragraph("<b>General Instructions:</b>", body_style))
        for i, inst in enumerate(instructions, start=1):
            elements.append(Paragraph(f"{i}. {inst}", small_style))
        elements.append(Spacer(1, 6))

    elements.append(HRFlowable(width="100%", thickness=1, color=border_col, spaceAfter=6))

    # Sections
    grouped = _group_by_section(paper.get("questions_data") or [])
    q_num = 1
    for sec in ["A", "B", "C"]:
        qs = grouped.get(sec, [])
        if not qs:
            continue
        sec_title, sec_sub = SECTION_HEADERS.get(sec, (f"SECTION {sec}", ""))
        sec_total = sum(int(q.get("marks", 0)) for q in qs)
        header_tbl = Table(
            [
                [
                    Paragraph(f"<b>{sec_title}</b> ({sec_sub})", sec_style),
                    Paragraph(f"<b>Total: {sec_total} Marks</b>", marks_style),
                ]
            ],
            colWidths=[13.4 * cm, 4.0 * cm],
        )
        header_tbl.setStyle(
            TableStyle(
                [
                    ("LINEBELOW", (0, 0), (-1, 0), 1.0, primary),
                    ("BOTTOMPADDING", (0, 0), (-1, 0), 3),
                    ("TOPPADDING", (0, 0), (-1, 0), 6),
                    ("VALIGN", (0, 0), (-1, 0), "MIDDLE"),
                ]
            )
        )
        elements.append(header_tbl)
        elements.append(Spacer(1, 4))

        rows = []
        for q in qs:
            text_html = q.get("text", "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            cell_content = [Paragraph(text_html, body_style)]
            if include_metadata:
                cell_content.append(
                    Paragraph(
                        f"[{q.get('question_code', '')} | Unit {q.get('unit')} | {q.get('difficulty')} | {q.get('question_type')} | {q.get('learning_outcome')}]",
                        meta_tag_style,
                    )
                )
            rows.append(
                [
                    Paragraph(f"<b>{q_num}.</b>", body_style),
                    cell_content,
                    Paragraph(f"[{q.get('marks')} M]", marks_style),
                ]
            )
            q_num += 1

        q_tbl = Table(rows, colWidths=[1.0 * cm, 14.4 * cm, 2.0 * cm])
        q_tbl.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 3),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                    ("LINEBELOW", (0, 0), (-1, -2), 0.3, colors.HexColor("#E2E8F0")),
                ]
            )
        )
        elements.append(q_tbl)
        elements.append(Spacer(1, 8))

    # Footer note
    elements.append(Spacer(1, 10))
    elements.append(HRFlowable(width="100%", thickness=0.6, color=border_col, spaceAfter=4))
    elements.append(
        Paragraph(
            f"*** END OF QUESTION PAPER ***   |   Generated by Smart Question Paper Balancer  •  Blueprint Compliance: {paper.get('compliance_score', 0)}%",
            ParagraphStyle("Footer", parent=small_style, alignment=TA_CENTER, fontSize=7.5),
        )
    )

    doc.build(elements)
    buffer.seek(0)
    return buffer.read()


def generate_docx_bytes(paper: Dict[str, Any], include_metadata: bool = False) -> bytes:
    """Generates an editable Microsoft Word (.docx) examination paper using python-docx."""
    doc = Document()

    for section in doc.sections:
        section.top_margin = Inches(0.65)
        section.bottom_margin = Inches(0.65)
        section.left_margin = Inches(0.7)
        section.right_margin = Inches(0.7)

    primary = RGBColor(0x1E, 0x3A, 0x8A)
    accent = RGBColor(0x25, 0x63, 0xEB)
    muted = RGBColor(0x47, 0x55, 0x69)

    p_col = doc.add_paragraph()
    p_col.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_col.paragraph_format.space_after = Pt(2)
    r_col = p_col.add_run(paper.get("college_name", "National Institute of Engineering & Technology").upper())
    r_col.bold = True
    r_col.font.size = Pt(14)
    r_col.font.color.rgb = primary

    p_dept = doc.add_paragraph()
    p_dept.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_dept.paragraph_format.space_after = Pt(3)
    r_dept = p_dept.add_run(paper.get("department", "Department of Artificial Intelligence & Machine Learning"))
    r_dept.font.size = Pt(10)
    r_dept.font.color.rgb = muted

    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_after = Pt(8)
    r_title = p_title.add_run(paper.get("title", "Mid-Semester Examination"))
    r_title.bold = True
    r_title.font.size = Pt(12)

    # Metadata grid table
    meta_tbl = doc.add_table(rows=2, cols=2)
    meta_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta_tbl.style = "Table Grid"
    meta_tbl.cell(0, 0).text = f"Subject: {paper.get('subject', '')} ({paper.get('subject_code', '')})"
    meta_tbl.cell(0, 1).text = f"Time Duration: {paper.get('exam_duration', '2 Hours')}"
    meta_tbl.cell(1, 0).text = f"Maximum Marks: {paper.get('achieved_marks', paper.get('total_marks', 50))}"
    meta_tbl.cell(1, 1).text = f"Compliance Score: {paper.get('compliance_score', 0)}% ({paper.get('status', '').upper()})"
    for row in meta_tbl.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(9.5)

    doc.add_paragraph().paragraph_format.space_after = Pt(4)

    instructions = paper.get("instructions") or []
    if instructions:
        p_ih = doc.add_paragraph()
        p_ih.paragraph_format.space_after = Pt(2)
        ri = p_ih.add_run("General Instructions:")
        ri.bold = True
        ri.font.size = Pt(10)
        for i, inst in enumerate(instructions, start=1):
            pi = doc.add_paragraph(f"{i}. {inst}")
            pi.paragraph_format.space_after = Pt(1)
            pi.paragraph_format.left_indent = Inches(0.2)
            for run in pi.runs:
                run.font.size = Pt(8.5)
                run.font.color.rgb = muted

    grouped = _group_by_section(paper.get("questions_data") or [])
    q_num = 1
    for sec in ["A", "B", "C"]:
        qs = grouped.get(sec, [])
        if not qs:
            continue
        sec_title, sec_sub = SECTION_HEADERS.get(sec, (f"SECTION {sec}", ""))
        sec_total = sum(int(q.get("marks", 0)) for q in qs)

        p_sec = doc.add_paragraph()
        p_sec.paragraph_format.space_before = Pt(10)
        p_sec.paragraph_format.space_after = Pt(4)
        rs = p_sec.add_run(f"{sec_title} ({sec_sub}) — Total: {sec_total} Marks")
        rs.bold = True
        rs.font.size = Pt(10.5)
        rs.font.color.rgb = primary

        q_tbl = doc.add_table(rows=len(qs), cols=3)
        q_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        widths = [Inches(0.45), Inches(5.8), Inches(0.85)]

        for row_idx, q in enumerate(qs):
            row = q_tbl.rows[row_idx]
            row.cells[0].width = widths[0]
            row.cells[1].width = widths[1]
            row.cells[2].width = widths[2]

            p0 = row.cells[0].paragraphs[0]
            r0 = p0.add_run(f"{q_num}.")
            r0.bold = True
            r0.font.size = Pt(9.5)

            p1 = row.cells[1].paragraphs[0]
            p1.paragraph_format.space_after = Pt(2)
            r1 = p1.add_run(q.get("text", ""))
            r1.font.size = Pt(9.5)
            if include_metadata:
                pm = row.cells[1].add_paragraph()
                rm = pm.add_run(
                    f"[{q.get('question_code', '')} | Unit {q.get('unit')} | {q.get('difficulty')} | {q.get('question_type')} | {q.get('learning_outcome')}]"
                )
                rm.italic = True
                rm.font.size = Pt(7.5)
                rm.font.color.rgb = accent

            p2 = row.cells[2].paragraphs[0]
            p2.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            r2 = p2.add_run(f"[{q.get('marks')} M]")
            r2.bold = True
            r2.font.size = Pt(9.5)
            q_num += 1

    p_end = doc.add_paragraph()
    p_end.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_end.paragraph_format.space_before = Pt(14)
    re_ = p_end.add_run("*** END OF QUESTION PAPER ***  |  Generated by Smart Question Paper Balancer")
    re_.font.size = Pt(8)
    re_.font.color.rgb = muted

    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    return buffer.read()
