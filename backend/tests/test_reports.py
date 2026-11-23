from types import SimpleNamespace
from io import BytesIO
from datetime import datetime, timezone

import pytest
from reportlab.pdfbase import pdfmetrics
from pypdf import PdfReader

from app.reports import make_pdf, report_font


def test_pdf_embeds_font_for_vietnamese_and_escapes_study_name():
    font = report_font()
    if font == "Helvetica":
        pytest.skip("Install a Unicode font or set REPORT_FONT_PATH")
    name = "Nghiên cứu u não <MRI> & đối chiếu"
    glyphs = pdfmetrics.getFont(font).face.charToGlyph
    assert all(ord(char) in glyphs for char in name)
    case = SimpleNamespace(id="case-id", name=name)
    job = SimpleNamespace(id="job-id", result={
        "training_epochs": 50, "selected_epoch": 45, "seconds": 1,
        "volumes_cm3": {"wt": 2, "tc": 1, "et": 0.5},
        "model_state_id": "test", "weights_sha256": "0" * 64,
    })
    pdf = make_pdf(case, job)
    assert pdf.startswith(b"%PDF")
    assert b"/ToUnicode" in pdf


@pytest.mark.parametrize("name", ["W" * 120, ("Nghiên cứu u não <MRI> & đối chiếu " * 4)[:120]])
def test_report_keeps_long_case_names_and_small_volumes_on_one_a4_page(name):
    case = SimpleNamespace(id="case-id", name=name)
    job = SimpleNamespace(id="job-id", result={
        "selected_epoch": 45, "seconds": 42.5,
        "volumes_cm3": {"wt": 99999.999, "tc": 0.0001, "et": 0},
        "provenance": {"kind": "recorded_inference"},
    })
    document = PdfReader(BytesIO(make_pdf(case, job)))
    assert len(document.pages) == 1
    page = document.pages[0]
    assert float(page.mediabox.width) == pytest.approx(595.276, abs=0.01)
    assert float(page.mediabox.height) == pytest.approx(841.89, abs=0.01)
    text = page.extract_text()
    assert "".join(name.split()) in "".join(text.split())
    assert "0,0001" in text and "99999,999" in text
    assert "recorded prediction" in text


def test_recorded_report_uses_recorded_time_and_discloses_assumed_units():
    case = SimpleNamespace(id="case", name="Ca đã ghi nhận", geometry={
        "shape": [12, 12, 12], "spacing_mm": [1, 1, 1], "units_assumed_mm": True,
    })
    job = SimpleNamespace(id="job", created_at=datetime(2026, 1, 1, tzinfo=timezone.utc), result={
        "selected_epoch": 45, "seconds": 1, "volumes_cm3": {"wt": 2, "tc": 1, "et": 0.5},
        "provenance": {"kind": "recorded_inference", "recorded_at": "2000-01-01T00:00:00Z"},
    })
    pdf = PdfReader(BytesIO(make_pdf(case, job, snapshots={"has_predicted_tumor": True, "oblique": True})))
    assert len(pdf.pages) == 1
    text = pdf.pages[0].extract_text()
    assert "01/01/2000 07:00 (UTC+7)" in text
    assert "01/01/2026" not in text
    assert "giả định mm" in text
    assert "Ảnh xiên" in text
