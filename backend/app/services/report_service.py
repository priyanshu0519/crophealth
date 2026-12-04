from __future__ import annotations

import csv
from io import BytesIO, StringIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models.analysis import CropHealthReport, NDVIAnalysisResult, SegmentationResult
from app.models.farm import AgriculturalField


def generate_report_csv(
    report: CropHealthReport,
    field: AgriculturalField,
    ndvi: NDVIAnalysisResult | None,
    seg: SegmentationResult | None,
) -> bytes:
    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Field", "Value"])
    writer.writerow(["Report ID", report.id])
    writer.writerow(["Report Title", report.title])
    writer.writerow(["Generated At (UTC)", report.created_at.isoformat()])
    writer.writerow(["Field Name", field.name])
    writer.writerow(["Crop Type", field.crop_type])
    writer.writerow(["Field Area (ha)", f"{field.area_ha:.4f}"])
    writer.writerow(["CRS EPSG", str(field.crs_epsg)])
    writer.writerow(["Demo Data Flag", str(report.is_demo)])
    meta = report.metadata_json or {}
    if meta.get("acquisition_mode"):
        writer.writerow(["Acquisition Mode", str(meta["acquisition_mode"])])
    if meta.get("stac_item_id"):
        writer.writerow(["STAC Scene ID", str(meta["stac_item_id"])])
    writer.writerow(["Health Status Indicator", report.health_status])
    if ndvi is not None:
        writer.writerow(["NDVI Available", str(ndvi.is_available)])
        writer.writerow(["Mean NDVI", f"{ndvi.mean_ndvi:.4f}" if ndvi.mean_ndvi is not None else "N/A"])
        writer.writerow(["Min NDVI", f"{ndvi.min_ndvi:.4f}" if ndvi.min_ndvi is not None else "N/A"])
        writer.writerow(["Max NDVI", f"{ndvi.max_ndvi:.4f}" if ndvi.max_ndvi is not None else "N/A"])
        writer.writerow(["Valid Pixel Coverage (%)", f"{ndvi.valid_pixel_pct:.2f}"])
        writer.writerow(["NDVI Healthy Area (ha)", f"{ndvi.healthy_area_ha:.4f}"])
        writer.writerow(["NDVI Moderate Stress Area (ha)", f"{ndvi.moderate_stress_area_ha:.4f}"])
        writer.writerow(["NDVI Severe Stress Area (ha)", f"{ndvi.severe_stress_area_ha:.4f}"])
    if seg is not None:
        writer.writerow(["Segmentation Model", f"{seg.model_name} ({seg.model_version})"])
        writer.writerow(["Inference Mode", seg.inference_mode])
        writer.writerow(["Predicted Healthy Area (ha)", f"{seg.healthy_area_ha:.4f}"])
        writer.writerow(["Predicted Affected Area (ha)", f"{seg.affected_area_ha:.4f}"])
        writer.writerow(["Predicted Affected (%)", f"{seg.affected_pct:.2f}"])
    writer.writerow(
        [
            "Scientific Disclaimer",
            "Vegetation stress indicators and segmentation outputs require field agronomic inspection; "
            "they do not constitute a confirmed pathogen or crop disease diagnosis.",
        ]
    )
    return buf.getvalue().encode("utf-8")


def generate_report_pdf(
    report: CropHealthReport,
    field: AgriculturalField,
    ndvi: NDVIAnalysisResult | None,
    seg: SegmentationResult | None,
) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        rightMargin=1.8 * cm,
        leftMargin=1.8 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        fontSize=18,
        textColor=colors.HexColor("#123023"),
        spaceAfter=6,
    )
    heading_style = ParagraphStyle(
        "SectionHeading",
        parent=styles["Heading2"],
        fontSize=12,
        textColor=colors.HexColor("#194331"),
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = styles["BodyText"]

    story: list[Any] = [
        Paragraph("Crop Health Monitoring &amp; Vegetation Stress Report", title_style),
        Paragraph(f"<b>{report.title}</b>", body_style),
        Spacer(1, 8),
        Paragraph(
            f"Field: <b>{field.name}</b> | Crop: <b>{field.crop_type}</b> | "
            f"Area: <b>{field.area_ha:.2f} ha</b> | CRS: <b>EPSG:{field.crs_epsg}</b>",
            body_style,
        ),
        Paragraph(
            f"Generated (UTC): {report.created_at.strftime('%Y-%m-%d %H:%M:%S')} | "
            f"Record Type: {'Demo/Sample Dataset' if report.is_demo else 'Verified Observation'} | "
            f"Source: {report.metadata_json.get('acquisition_mode', 'manual_upload')}",
            body_style,
        ),
        Spacer(1, 10),
        Paragraph("Executive Summary", heading_style),
        Paragraph(report.summary_text, body_style),
    ]

    rows: list[list[str]] = [["Metric", "Measured Value"]]
    rows.append(["Overall Stress Screening Status", report.health_status])
    if ndvi is not None:
        rows.append(["Mean / Min / Max NDVI", (
            f"{ndvi.mean_ndvi:.3f} / {ndvi.min_ndvi:.3f} / {ndvi.max_ndvi:.3f}"
            if ndvi.mean_ndvi is not None and ndvi.min_ndvi is not None and ndvi.max_ndvi is not None
            else f"Unavailable ({ndvi.unavailable_reason or 'missing bands'})"
        )])
        rows.append(["Valid Pixel Coverage", f"{ndvi.valid_pixel_pct:.1f}%"])
        rows.append(["Healthy Vegetation Area (NDVI >= 0.50)", f"{ndvi.healthy_area_ha:.3f} ha"])
        rows.append(["Moderate Stress Area (0.25 <= NDVI < 0.50)", f"{ndvi.moderate_stress_area_ha:.3f} ha"])
        rows.append(["Severe Stress Area (NDVI < 0.25)", f"{ndvi.severe_stress_area_ha:.3f} ha"])
    if seg is not None:
        rows.append(["Segmentation Model", f"{seg.model_name} ({seg.inference_mode})"])
        rows.append(["Segmented Healthy Area", f"{seg.healthy_area_ha:.3f} ha"])
        rows.append(["Segmented Potentially Affected Area", f"{seg.affected_area_ha:.3f} ha ({seg.affected_pct:.2f}%)"])

    story.append(Paragraph("Quantitative Analysis Summary", heading_style))
    table = Table(rows, colWidths=[8.5 * cm, 8.5 * cm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#194331")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#F8FAFC"), colors.white]),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 14))
    story.append(Paragraph("Scientific &amp; Agronomic Disclaimer", heading_style))
    story.append(
        Paragraph(
            "Satellite NDVI indicators and U-Net segmentation outputs highlight candidate vegetation stress "
            "patterns for precision scouting only. They do not identify specific plant pathogens or replace "
            "in-field agronomic inspection or laboratory diagnosis.",
            body_style,
        )
    )

    doc.build(story)
    return buf.getvalue()
