"""A fixed, single-page A4 report with vector text and lossless MRI images."""
from datetime import datetime, timezone, timedelta
from functools import lru_cache
from io import BytesIO
import os
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

INK = colors.HexColor("#1d324c")
MUTED = colors.HexColor("#687587")
TEAL = colors.HexColor("#287e85")
PALE = colors.HexColor("#f1f4f7")
LINE = colors.HexColor("#d9e1e8")
VN_TIMEZONE = timezone(timedelta(hours=7))


@lru_cache(maxsize=1)
def report_font():
    candidates = [(os.getenv("REPORT_FONT_PATH", ""), ""),
                  ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
                  ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
                  ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf")]
    for regular, bold in candidates:
        if regular and Path(regular).is_file():
            pdfmetrics.registerFont(TTFont("ResearchUnicode", regular))
            pdfmetrics.registerFont(TTFont("ResearchUnicodeBold", bold if bold and Path(bold).is_file() else regular))
            pdfmetrics.registerFontFamily("ResearchUnicode", normal="ResearchUnicode", bold="ResearchUnicodeBold",
                                          italic="ResearchUnicode", boldItalic="ResearchUnicodeBold")
            return "ResearchUnicode"
    return "Helvetica"


def _text(pdf, text, x, y, size=9, font=None, color=INK, align="left"):
    pdf.setFont(font or report_font(), size)
    pdf.setFillColor(color)
    {"left": pdf.drawString, "right": pdf.drawRightString, "center": pdf.drawCentredString}[align](x, y, str(text))


def _paragraph(pdf, text, x, top, width, max_height, size, font, color=INK):
    # Shrink only this block for long/unbroken names; the page never reflows.
    while True:
        style = ParagraphStyle("report", fontName=font, fontSize=size, leading=size * 1.2,
                               textColor=color, splitLongWords=True, spaceAfter=0)
        paragraph = Paragraph(escape(str(text)), style)
        _, height = paragraph.wrap(width, max_height)
        if height <= max_height or size <= 6:
            break
        size -= 0.25
    paragraph.drawOn(pdf, x, top - height)


def _date_label(value):
    if value is None:
        return "Chưa ghi nhận thời gian"
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(VN_TIMEZONE).strftime("%d/%m/%Y %H:%M") + " (UTC+7)"


def make_pdf(case, job, image_dir=None, snapshots=None) -> bytes:
    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=A4, pageCompression=1)
    pdf.setTitle("BrainTumor AI | Báo cáo phân đoạn MRI | " + case.name)
    pdf.setAuthor("BrainTumor AI")
    pdf.setSubject("Báo cáo nghiên cứu MRI một trang; ảnh gốc và dữ liệu đầy đủ trong ZIP")
    width, height = A4
    margin = 34
    content = width - 2 * margin
    font = report_font()
    bold = "ResearchUnicodeBold" if font == "ResearchUnicode" else "Helvetica-Bold"
    result = job.result
    provenance = result.get("provenance", {})
    recorded = provenance.get("kind") == "recorded_inference"
    analysis_time = getattr(job, "created_at", None)
    if recorded:
        try:
            analysis_time = datetime.fromisoformat(provenance.get("recorded_at", "").replace("Z", "+00:00"))
        except (ValueError, TypeError, AttributeError):
            analysis_time = None

    reference = "BT-" + str(job.id).split("-")[0].upper()
    _text(pdf, "BRAIN TUMOR", margin, 807, 10.5, bold)
    _text(pdf, "AI", margin + pdfmetrics.stringWidth("BRAIN TUMOR", bold, 10.5) + 6, 807, 10.5, bold, TEAL)
    _text(pdf, "PHIẾU PHÂN TÍCH  /  " + reference, width - margin, 807, 7.5, bold, MUTED, align="right")
    _text(pdf, "Báo cáo phân đoạn MRI não", margin, 779, 21, bold)
    _text(pdf, "Định lượng thể tích vùng u bằng mô hình 3D U-Net", margin, 763, 8.5, color=MUTED)
    pdf.setStrokeColor(LINE)
    pdf.setLineWidth(0.7)
    pdf.line(margin, 751, width - margin, 751)
    pdf.setStrokeColor(TEAL)
    pdf.setLineWidth(2.4)
    pdf.line(margin, 751, margin + 38, 751)

    def section(number, title, y):
        _text(pdf, number, margin, y, 8, bold, TEAL)
        _text(pdf, title, margin + 22, y, 8.5, bold)

    section("01", "THÔNG TIN CA NGHIÊN CỨU", 733)
    info_right = margin + 340
    _text(pdf, "Tên ca / nghiên cứu", margin, 715, 7.5, color=MUTED)
    _paragraph(pdf, case.name, margin, 705, 318, 30, 12.5, bold)
    geometry = getattr(case, "geometry", {}) or {}
    if geometry.get("shape") and geometry.get("spacing_mm"):
        shape = " × ".join(str(value) for value in geometry["shape"])
        spacing = " × ".join(f"{value:.2f}".replace(".", ",") for value in geometry["spacing_mm"])
        _text(pdf, f"Ma trận: {shape} voxel   |   Voxel: {spacing} mm", margin, 661, 7.5, color=MUTED)
    else:
        _text(pdf, "Chuỗi xung: T1n · T1c · T2w · T2-FLAIR", margin, 661, 7.5, color=MUTED)
    _text(pdf, "Thời điểm ghi nhận" if recorded else "Thời điểm phân tích", info_right, 715, 7.5, color=MUTED)
    _text(pdf, _date_label(analysis_time), info_right, 702, 8.2)
    _text(pdf, "Mô hình / thời gian xử lý", info_right, 683, 7.5, color=MUTED)
    seconds = f"{result['seconds']:g}".replace(".", ",")
    _text(pdf, f"3D U-Net · E{result['selected_epoch']}  /  {seconds} giây", info_right, 670, 8.2)
    pdf.setStrokeColor(LINE)
    pdf.setLineWidth(0.55)
    pdf.line(margin, 649, width - margin, 649)

    section("02", "KẾT QUẢ ĐỊNH LƯỢNG", 632)
    _text(pdf, "Đơn vị thể tích: cm³", width - margin, 632, 7.5, color=MUTED, align="right")
    pdf.setFillColor(PALE)
    pdf.rect(margin, 605, content, 18, stroke=0, fill=1)
    _text(pdf, "VÙNG PHÂN ĐOẠN", margin + 10, 611, 7.2, bold, MUTED)
    _text(pdf, "NHÃN THÀNH PHẦN", margin + 300, 611, 7.2, bold, MUTED)
    _text(pdf, "THỂ TÍCH (cm³)", width - margin - 10, 611, 7.2, bold, MUTED, align="right")
    for index, (code, name, definition) in enumerate([
        ("wt", "Toàn bộ vùng u", "1 + 2 + 3"),
        ("tc", "Lõi u", "1 + 3"),
        ("et", "Vùng u bắt thuốc", "3"),
    ]):
        baseline = 591 - index * 19
        _text(pdf, code.upper(), margin + 10, baseline, 9, bold, TEAL)
        _text(pdf, name, margin + 45, baseline, 9)
        _text(pdf, definition, margin + 300, baseline, 8.5, color=MUTED)
        volume = float(result["volumes_cm3"][code])
        value = (f"{volume:.4f}" if 0 < volume < 0.001 else f"{volume:.3f}").replace(".", ",")
        _text(pdf, value, width - margin - 10, baseline, 10.5, bold, align="right")
        pdf.setStrokeColor(LINE)
        pdf.setLineWidth(0.35)
        pdf.line(margin, baseline - 6, width - margin, baseline - 6)
    _text(pdf, "WT, TC và ET chồng lấp; không cộng ba thể tích.", margin, 536, 7.4, color=MUTED)

    # Headings/direction labels are vector text; embed native slice pixels
    # losslessly without rasterizing the page or adding invented image detail.
    section("03", "HÌNH ẢNH PHÂN ĐOẠN", 518)
    _text(pdf, "4 chuỗi xung  /  Lớp phủ AI 50%", width - margin, 518, 7.5, color=MUTED, align="right")
    grid_x, gutter = margin + 21, 6
    cell_width = (content - 21 - 3 * gutter) / 4
    cell_height = 108
    pdf.setFillColor(INK)
    pdf.rect(grid_x, 490, content - 21, 21, stroke=0, fill=1)
    pdf.setFillColor(colors.HexColor("#0a0e12"))
    pdf.rect(grid_x, 154, content - 21, 336, stroke=0, fill=1)
    columns = [("t1n", "T1 Native"), ("t1c", "T1 Contrast"), ("t2w", "T2 Weighted"), ("t2f", "T2 FLAIR")]
    rows = [("axial", "AXIAL", ("R", "L", "A", "P")),
            ("coronal", "CORONAL", ("R", "L", "S", "I")),
            ("sagittal", "SAGITTAL", ("P", "A", "S", "I"))]
    for column, (modality, name) in enumerate(columns):
        x = grid_x + column * (cell_width + gutter)
        _text(pdf, name, x + cell_width / 2, 497, 8.2, bold, colors.white, align="center")
        for row, (plane, label, directions) in enumerate(rows):
            y = 490 - (row + 1) * cell_height - row * gutter
            if column == 0:
                pdf.saveState()
                pdf.translate(margin + 8, y + cell_height / 2)
                pdf.rotate(90)
                _text(pdf, label, 0, 0, 7, bold, MUTED, align="center")
                pdf.restoreState()
            if image_dir is not None:
                path = Path(image_dir) / "report" / f"{modality}_{plane}.png"
                with PILImage.open(path) as image:
                    plane_info = (snapshots or {}).get("report_planes", {}).get(f"{modality}_{plane}", {})
                    physical = plane_info.get("size_mm", image.size)
                    scale = min((cell_width - 16) / physical[0], (cell_height - 16) / physical[1])
                    draw_width, draw_height = physical[0] * scale, physical[1] * scale
                    pdf.drawImage(ImageReader(image), x + (cell_width - draw_width) / 2,
                                  y + (cell_height - draw_height) / 2, draw_width, draw_height)
            else:
                _text(pdf, "Chưa có ảnh", x + cell_width / 2, y + cell_height / 2, 7,
                      color=colors.HexColor("#91a7ad"), align="center")
            for text, px, py in [(directions[0], x + 5, y + cell_height / 2 - 2),
                                 (directions[1], x + cell_width - 5, y + cell_height / 2 - 2),
                                 (directions[2], x + cell_width / 2, y + cell_height - 8),
                                 (directions[3], x + cell_width / 2, y + 3)]:
                _text(pdf, text, px, py, 6, color=colors.HexColor("#a0b6bc"), align="center")

    for offset, label, color in [(0, "1  NCR/NET", "#ef5b6c"), (138, "2  Phù nề", "#4dc796"),
                                  (267, "3  U bắt thuốc", "#fabc53")]:
        pdf.setFillColor(colors.HexColor(color))
        pdf.rect(margin + offset + 1, 134, 6, 6, stroke=0, fill=1)
        _text(pdf, label, margin + offset + 14, 134, 7.8, color=MUTED)

    if snapshots and not snapshots["has_predicted_tumor"]:
        caption = "Mask không có voxel u được gán nhãn; hiển thị lát giữa. Kết quả này không loại trừ bệnh."
    else:
        indices = (snapshots or {}).get("slice_indices_zero_based", {})
        index_label = " / ".join(str(indices.get(plane, "—")) for plane in ("axial", "coronal", "sagittal"))
        caption = f"Lát đại diện có vùng u lớn nhất · Axial / Coronal / Sagittal (RAS, từ 0): {index_label}."
    _text(pdf, caption, margin, 119, 7.2, color=MUTED)
    details = []
    if geometry.get("units_assumed_mm"):
        details.append("Đơn vị voxel chưa khai báo: đang giả định mm.")
    if snapshots and snapshots.get("oblique"):
        details.append("Ảnh xiên: mặt phẳng voxel; không resample.")
    else:
        details.append("Hướng radiological; giữ tỷ lệ voxel.")
    details.append("MRI gốc và mặt nạ 3D trong ZIP.")
    detail = " ".join(details)
    _text(pdf, detail, margin, 107, 7.2, color=MUTED)
    if recorded:
        origin = "Nguồn dữ liệu: kết quả đã ghi nhận (recorded prediction); không thực hiện suy luận mới."
    else:
        origin = "Nguồn dữ liệu: kết quả suy luận trực tiếp từ mô hình AI trong ứng dụng."
    _text(pdf, origin, margin, 94, 7.2, color=MUTED)
    _text(pdf, "Chỉ phục vụ nghiên cứu; không thay thế đánh giá chuyên môn. Chưa có ground truth để tính Dice cho ca.",
          margin, 81, 7.2, color=MUTED)
    pdf.setStrokeColor(LINE)
    pdf.setLineWidth(0.6)
    pdf.line(margin, 69, width - margin, 69)
    _text(pdf, "Mã ca: " + str(case.id), margin, 54, 6.7, color=MUTED)
    _text(pdf, "Mã lần phân tích: " + str(job.id), margin, 42, 6.7, color=MUTED)
    _text(pdf, reference, width - margin, 54, 7.2, bold, align="right")
    _text(pdf, "BRAIN TUMOR AI   ·   01 / 01", width - margin, 42, 6.5, color=MUTED, align="right")
    pdf.showPage()
    pdf.save()
    return output.getvalue()
