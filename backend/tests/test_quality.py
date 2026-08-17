from app.ingestion.quality import score_pdf_page_text


def test_low_text_density_triggers_ocr():
    q = score_pdf_page_text(text="", page_width=612, page_height=792, image_area_ratio=0.9)
    assert q.needs_ocr is True
    assert q.image_only is True


def test_clean_page_is_ok():
    text = "This is a clean page with normal alphabetic content " * 30
    q = score_pdf_page_text(text=text, page_width=612, page_height=792, image_area_ratio=0.0)
    assert q.needs_ocr is False


def test_garbled_extraction_flags_high_non_alpha():
    text = "@@##$$%%^&* @#$@#$ !@#!@# *(&)*(& %^&%^& " * 50
    q = score_pdf_page_text(text=text, page_width=612, page_height=792, image_area_ratio=0.1)
    assert q.needs_ocr is True
