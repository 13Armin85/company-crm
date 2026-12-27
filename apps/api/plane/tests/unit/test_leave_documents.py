"""The downloaded Word form and browser preview must keep the same meaningful content."""

from io import BytesIO

import pytest

from plane.app.services import leave_documents as documents

pytestmark = pytest.mark.unit
pytest.importorskip("docx")

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


def save(document):
    output = BytesIO()
    document.save(output)
    return output.getvalue()


@pytest.mark.parametrize("alignment", ["start", "end", "future-alignment", 'left;position:absolute'])
@pytest.mark.parametrize("location", ["body", "table", "header", "footer"])
def test_extended_word_alignment_preserves_preview_content_without_injecting_css(alignment, location):
    doc = Document()
    if location == "table":
        paragraph = doc.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0]
    elif location in {"header", "footer"}:
        container = getattr(doc.sections[0], location)
        container.is_linked_to_previous = False
        paragraph = container.paragraphs[0]
    else:
        paragraph = doc.add_paragraph()
    paragraph.add_run("متن قالب {{reason}}")
    element = OxmlElement("w:jc")
    element.set(qn("w:val"), alignment)
    paragraph._p.get_or_add_pPr().append(element)
    with pytest.raises(ValueError):
        _ = paragraph.alignment
    filled = documents.render(save(doc), {"reason": "<script>test</script>"})
    html = documents.to_html(filled)
    assert "متن قالب" in html and "&lt;script&gt;test&lt;/script&gt;" in html
    assert "<script>" not in html and "{{reason}}" not in html
    if alignment in {"start", "end"}:
        assert f'text-align:{alignment}' in html
    else:
        assert alignment not in html


def test_draft_summary_needs_no_word_library_and_escapes_all_values(monkeypatch):
    monkeypatch.setattr(documents, "DOCX_AVAILABLE", False)
    shown = documents.draft_preview({"request_number": "LEAVE-1", "reason": '<script>bad()</script>\nمتن', "mode": "ساعتی"})
    assert "LEAVE-1" in shown and "ساعتی" in shown and "&lt;script&gt;" in shown
    assert "<script>" not in shown and "<br>متن" in shown
    assert 'dir="rtl"' in shown and "نسخهٔ امضاشده نیست" in shown


def test_sample_template_has_every_data_slot_and_persian_rtl_layout():
    data = documents.build_sample_template()
    report = documents.validate_template(data)
    assert report["issues"] == []
    assert set(report["placeholders"]) == set(documents.PLACEHOLDERS)
    doc = Document(BytesIO(data))
    assert doc.tables[0]._tbl.tblPr.find(qn("w:bidiVisual")) is not None
    assert all(p._p.pPr.find(qn("w:bidi")) is not None for p in documents._paragraphs(doc))


def test_filling_replaces_split_and_hyperlink_slots_in_body_table_and_header():
    doc = Document()
    paragraph = doc.add_paragraph("درخواست: ")
    paragraph.add_run("{{employee_")
    paragraph.add_run("name}}")
    link = OxmlElement("w:hyperlink")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "{{request_number}}"
    run.append(text)
    link.append(run)
    doc.add_paragraph()._p.append(link)
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "دلیل: {{reason}}"
    doc.sections[0].header.paragraphs[0].text = "واحد: {{unit}}"
    values = {"employee_name": "علی رضایی", "request_number": "LRQ-25", "reason": "مراجعه به پزشک", "unit": "پشتیبانی"}
    filled = documents.render(save(doc), values)
    result = Document(BytesIO(filled))
    assert all("{{" not in documents._paragraph_text(p) for p in documents._paragraphs(result))
    html = documents.to_html(filled)
    assert all(value in html for value in values.values())


def test_preview_escapes_user_text_and_keeps_unsigned_signature_location():
    values = {key: f"مقدار {title}" for key, (title, _) in documents.PLACEHOLDERS.items()}
    values["reason"] = '<script>alert("x")</script>\nتوضیح تکمیلی'
    filled = documents.render(documents.build_sample_template(), values)
    html = documents.to_html(filled)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "<br>توضیح تکمیلی" in html
    assert documents.SIGNATURE_PREVIEW_TEXT in html
    assert "{{" not in html


def test_empty_time_slot_is_blank_in_rendered_word_and_preview():
    doc = Document()
    doc.add_paragraph("پایان: {{end_time}}")
    filled = documents.render(save(doc), {"end_time": ""})
    text = " ".join(documents._paragraph_text(p) for p in documents._paragraphs(Document(BytesIO(filled))))
    assert "{{end_time}}" not in text
    assert "پایان:" in text
    assert "{{end_time}}" not in documents.to_html(filled)
