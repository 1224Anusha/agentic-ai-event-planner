"""Professional ReportLab PDF generator for proposals, budget reports, resource lists, and complete reports."""

import os
from datetime import datetime
from typing import Any, Dict, List

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from backend.utils.helpers import format_money, normalize_12h_time


NAVY = colors.HexColor("#080D1B")
DARK_CARD = colors.HexColor("#111A2E")
PURPLE = colors.HexColor("#755CFF")
CYAN = colors.HexColor("#00C2FF")
SLATE = colors.HexColor("#475569")
LIGHT_BG = colors.HexColor("#F1F5F9")
BORDER = colors.HexColor("#CBD5E1")
WARN_RED = colors.HexColor("#DC2626")
SUCCESS_GREEN = colors.HexColor("#16A34A")


def _draw_header_footer(canvas, doc, event_title: str, report_title: str):
    canvas.saveState()
    width, height = A4
    # Top accent bar
    canvas.setFillColor(NAVY)
    canvas.rect(0, height - 1.3 * cm, width, 1.3 * cm, stroke=0, fill=1)
    canvas.setFillColor(CYAN)
    canvas.rect(0, height - 1.35 * cm, width, 0.08 * cm, stroke=0, fill=1)

    canvas.setFillColor(colors.white)
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(1.5 * cm, height - 0.85 * cm, "AGENTIC AI EVENT PLANNER")
    canvas.setFont("Helvetica", 9)
    canvas.setFillColor(colors.HexColor("#94A3B8"))
    canvas.drawRightString(width - 1.5 * cm, height - 0.85 * cm, report_title)

    # Footer
    canvas.setStrokeColor(BORDER)
    canvas.line(1.5 * cm, 1.3 * cm, width - 1.5 * cm, 1.3 * cm)
    canvas.setFillColor(SLATE)
    canvas.setFont("Helvetica", 8)
    canvas.drawString(1.5 * cm, 0.8 * cm, f"{event_title} | Generated {datetime.now().strftime('%Y-%m-%d %I:%M %p')}")
    canvas.drawRightString(width - 1.5 * cm, 0.8 * cm, f"Page {doc.page}")
    canvas.restoreState()


def _styled_table(data: List[List[Any]], col_widths=None) -> Table:
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), DARK_CARD),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 9),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
                ("TOPPADDING", (0, 0), (-1, 0), 8),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 1), (-1, -1), 8.5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
                ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 1), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 1), (-1, -1), 5),
            ]
        )
    )
    return tbl


def _budget_chart(categories: List[Dict[str, Any]]) -> Drawing:
    drawing = Drawing(460, 175)
    chart = VerticalBarChart()
    chart.x = 50
    chart.y = 35
    chart.height = 120
    chart.width = 390
    values = [float(c.get("estimated_cost", 0)) for c in categories] or [0]
    labels = [str(c.get("name", ""))[:10] for c in categories] or ["N/A"]
    chart.data = [values]
    chart.categoryAxis.categoryNames = labels
    chart.categoryAxis.labels.fontSize = 7.5
    chart.categoryAxis.labels.boxAnchor = "n"
    chart.valueAxis.valueMin = 0
    chart.valueAxis.labels.fontSize = 7.5
    chart.bars[0].fillColor = PURPLE
    chart.bars[0].strokeColor = CYAN
    drawing.add(chart)
    return drawing


def generate_pdf_report(
    output_path: str,
    report_type: str,
    event: Dict[str, Any],
    budget: Dict[str, Any],
    resources: Dict[str, Any],
    schedule: Dict[str, Any],
    proposal: Dict[str, Any],
    selected_venue: Dict[str, Any] = None,
    payment: Dict[str, Any] = None,
) -> str:
    """Render a branded PDF report to output_path and return output_path."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    report_titles = {
        "proposal": "AI Executive Event Proposal",
        "budget": "Detailed Budget & Cost Analysis Report",
        "resources": "Operational Resource Estimation Report",
        "receipt": "Verified Payment Receipt & Booking Summary",
        "complete": "Complete Agentic AI Event Plan Report",
    }
    report_title = report_titles.get(report_type, "Event Planning Report")
    currency = event.get("currency", "INR")

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("EvTitle", parent=styles["Heading1"], fontSize=18, textColor=NAVY, spaceAfter=6)
    h2_style = ParagraphStyle("EvH2", parent=styles["Heading2"], fontSize=12.5, textColor=PURPLE, spaceBefore=12, spaceAfter=6)
    body_style = ParagraphStyle("EvBody", parent=styles["Normal"], fontSize=9.5, leading=13.5, textColor=colors.HexColor("#1E293B"))
    cell_style = ParagraphStyle("EvCell", parent=styles["Normal"], fontSize=8.2, leading=10.5, textColor=colors.HexColor("#1E293B"))

    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=2.0 * cm,
        bottomMargin=1.8 * cm,
        title=f"{event.get('title', 'Event')} - {report_title}",
    )

    story: List[Any] = []
    story.append(Paragraph(event.get("title", "Untitled Event"), title_style))
    story.append(
        Paragraph(
            f"<b>{report_title}</b> &nbsp;|&nbsp; Version v{event.get('current_version', 1)} &nbsp;|&nbsp; "
            f"Mode: {str(proposal.get('generation_mode', 'fallback')).upper()}",
            body_style,
        )
    )
    story.append(Spacer(1, 10))

    # Event metadata grid
    meta_rows = [
        ["Event Type", event.get("event_type", ""), "Event Date & Time", f"{event.get('event_date', '')} • {normalize_12h_time(event.get('event_time', '09:30 AM'))}"],
        ["Location", event.get("location", ""), "Duration", f"{event.get('duration_hours', 0)} Hours"],
        ["Expected Attendees", str(event.get("attendees", 0)), "Available Budget", format_money(float(event.get("budget", 0)), currency)],
    ]
    meta_table = Table(meta_rows, colWidths=[3.2 * cm, 5.8 * cm, 3.2 * cm, 5.8 * cm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
                ("BACKGROUND", (2, 0), (2, -1), LIGHT_BG),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 10))

    if report_type in ("proposal", "complete"):
        story.append(Paragraph("1. Event Overview & Objectives", h2_style))
        story.append(Paragraph(proposal.get("overview") or event.get("description", ""), body_style))
        story.append(Spacer(1, 6))
        for obj in proposal.get("objectives") or []:
            story.append(Paragraph(f"&bull; {obj}", body_style))
        if proposal.get("requirements_summary"):
            story.append(Spacer(1, 6))
            story.append(Paragraph(f"<b>Requirements Summary:</b> {proposal['requirements_summary']}", body_style))
        venue_info = selected_venue or (proposal.get("full_plan") or {}).get("selected_venue") or {}
        if venue_info and venue_info.get("name"):
            story.append(Spacer(1, 6))
            story.append(
                Paragraph(
                    f"<b>Selected Venue:</b> {venue_info.get('name')} — {venue_info.get('location', '')} "
                    f"(Capacity: {venue_info.get('capacity', 'N/A')}, Est. {format_money(float(venue_info.get('estimated_price', 0)), currency)})",
                    body_style,
                )
            )

    if report_type == "receipt" and payment:
        story.append(Paragraph("Official Payment Receipt (100% Full Payment)", h2_style))
        raw_pdate = payment.get("payment_date") or payment.get("verified_at") or payment.get("created_at") or ""
        try:
            pdate_str = datetime.fromisoformat(str(raw_pdate)).strftime("%Y-%m-%d %I:%M %p") if raw_pdate else datetime.now().strftime("%Y-%m-%d %I:%M %p")
        except Exception:
            pdate_str = str(raw_pdate)
        p_rows = [
            ["Transaction ID", str(payment.get("transaction_ref", "")), "Payment Status", "Fully Paid"],
            ["Event Title", Paragraph(str(event.get("title", "")), cell_style), "Payment Date", pdate_str],
            ["Amount Paid", format_money(float(payment.get("amount", 0)), currency), "Payment Method", str(payment.get("payment_method", "UPI QR"))],
            ["Payer Name", Paragraph(str(payment.get("payer_name", "")), cell_style), "Payer Email", Paragraph(str(payment.get("payer_email", "")), cell_style)],
        ]
        story.append(_styled_table(p_rows, col_widths=[3.4 * cm, 5.6 * cm, 3.4 * cm, 5.6 * cm]))
        story.append(Spacer(1, 8))

    if report_type in ("budget", "proposal", "complete") and budget:
        story.append(Paragraph("Budget Breakdown & Financial Summary", h2_style))
        avail = float(budget.get("available_budget", 0))
        est = float(budget.get("total_estimated_cost", 0))
        rem = float(budget.get("remaining_budget", 0))
        status_note = budget.get("notes", "")
        story.append(
            Paragraph(
                f"<b>Available Budget:</b> {format_money(avail, currency)} &nbsp;|&nbsp; "
                f"<b>Estimated Expenditure:</b> {format_money(est, currency)} &nbsp;|&nbsp; "
                f"<b>Variance:</b> {format_money(rem, currency)}",
                body_style,
            )
        )
        if status_note:
            color_tag = "#DC2626" if budget.get("is_over_budget") else "#16A34A"
            story.append(Paragraph(f"<font color='{color_tag}'><b>{status_note}</b></font>", body_style))
        story.append(Spacer(1, 8))

        cats = budget.get("categories") or []
        if cats:
            b_rows = [["Category", "Estimated Cost", "Share (%)", "Rationale"]]
            for c in cats:
                b_rows.append(
                    [
                        Paragraph(str(c.get("name", "")), cell_style),
                        format_money(float(c.get("estimated_cost", 0)), currency),
                        f"{c.get('percentage', 0)}%",
                        Paragraph(str(c.get("rationale", "")), cell_style),
                    ]
                )
            story.append(_styled_table(b_rows, col_widths=[3.4 * cm, 3.2 * cm, 2.0 * cm, 9.4 * cm]))
            story.append(Spacer(1, 10))
            story.append(_budget_chart(cats))
            story.append(Spacer(1, 6))

        for tip in budget.get("optimization_suggestions") or []:
            story.append(Paragraph(f"&bull; {tip}", body_style))

    if report_type in ("resources", "proposal", "complete") and resources:
        story.append(Paragraph("Resource Estimation Plan", h2_style))
        if resources.get("summary"):
            story.append(Paragraph(resources["summary"], body_style))
            story.append(Spacer(1, 6))
        r_rows = [["Category", "Resource", "Qty", "Priority", "Purpose"]]
        for it in resources.get("items") or []:
            r_rows.append(
                [
                    Paragraph(str(it.get("category", "")), cell_style),
                    Paragraph(str(it.get("resource_name", "")), cell_style),
                    f"{it.get('quantity', '')} {it.get('unit', '')}",
                    str(it.get("priority", "")),
                    Paragraph(str(it.get("purpose", "")), cell_style),
                ]
            )
        story.append(_styled_table(r_rows, col_widths=[3.0 * cm, 4.0 * cm, 2.2 * cm, 1.8 * cm, 7.0 * cm]))

    if report_type in ("proposal", "complete") and schedule and (schedule.get("items") or []):
        story.append(Paragraph("Event Schedule & Run-of-Show", h2_style))
        sc_rows = [["Time", "Phase", "Activity", "Deadline", "Owner"]]
        for t in schedule.get("items") or []:
            sc_rows.append(
                [
                    f"{normalize_12h_time(str(t.get('start_time', '')))} - {normalize_12h_time(str(t.get('end_time', '')))}",
                    Paragraph(str(t.get("phase", "")), cell_style),
                    Paragraph(str(t.get("title", "")), cell_style),
                    str(t.get("deadline", "")),
                    Paragraph(str(t.get("owner", "")), cell_style),
                ]
            )
        story.append(_styled_table(sc_rows, col_widths=[3.4 * cm, 3.1 * cm, 5.7 * cm, 2.3 * cm, 3.5 * cm]))

    if report_type in ("proposal", "complete"):
        story.append(Paragraph("AI Recommendations & Conclusion", h2_style))
        for rec in proposal.get("ai_recommendations") or []:
            story.append(Paragraph(f"&bull; {rec}", body_style))
        if proposal.get("conclusion"):
            story.append(Spacer(1, 6))
            story.append(Paragraph(proposal["conclusion"], body_style))

    ev_title = str(event.get("title", "Event"))
    doc.build(
        story,
        onFirstPage=lambda c, d: _draw_header_footer(c, d, ev_title, report_title),
        onLaterPages=lambda c, d: _draw_header_footer(c, d, ev_title, report_title),
    )
    return output_path
