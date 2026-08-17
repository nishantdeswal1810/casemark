"""Generate synthetic legal-style documents + ground truth, then ingest them.

Produces 8 docs that exercise every routing branch:
  1. nda.docx                 — clean DOCX
  2. complaint.pdf            — clean PDF text
  3. settlement.pdf           — clean PDF (monetary amounts)
  4. notice_letter.pdf        — scanned-like PDF (rendered to image then re-embedded)
  5. service_contract.pdf     — clean PDF (multi-party)
  6. exhibit_photo.png        — JPEG/PNG with overlaid caption (vision branch)
  7. witness_handwritten.png  — handwritten-style image (triggers Vision fallback)
  8. affidavit_lowres.pdf     — low-res scanned PDF (Tesseract path with low confidence)

Doesn't depend on real legal corpora — content is generated programmatically with placeholders.
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas
from docx import Document as DocxDoc

from app.config import settings
from app.db import models
from app.db.base import SessionLocal, init_db
from app.ingestion.pipeline import ingest_document

logger = logging.getLogger(__name__)

SAMPLES_DIR = Path(__file__).resolve().parents[2] / "data" / "samples"
EVAL_DIR = Path(__file__).resolve().parents[2] / "data" / "eval_set"


# ─── Content generators ────────────────────────────────────────────────────────────────────

def _nda_text() -> str:
    return (
        "MUTUAL NON-DISCLOSURE AGREEMENT\n\n"
        "This Mutual Non-Disclosure Agreement (this \"Agreement\") is entered into as of March 14, 2025, "
        "between Hyperion Labs, Inc. (\"Hyperion\") and Northstar Robotics LLC (\"Northstar\").\n\n"
        "1. CONFIDENTIAL INFORMATION. Each party may disclose to the other certain Confidential Information.\n"
        "2. USE. The Receiving Party shall use Confidential Information solely to evaluate a potential business relationship.\n"
        "3. TERM. This Agreement shall continue for three (3) years from the Effective Date.\n"
        "4. GOVERNING LAW. This Agreement is governed by the laws of the State of New York.\n"
        "5. REMEDIES. Each party agrees that breach may cause irreparable harm and that injunctive relief is appropriate.\n"
    )


def _complaint_text() -> str:
    return (
        "UNITED STATES DISTRICT COURT\nSOUTHERN DISTRICT OF NEW YORK\n\n"
        "MARIA HOLLOWAY,                                Plaintiff,\n   v.                                           Case No. 1:25-cv-04812\n"
        "ATLAS CONSTRUCTION CORP.,                      Defendant.\n\n"
        "COMPLAINT FOR NEGLIGENCE\n\n"
        "I. PARTIES\n"
        "1. Plaintiff Maria Holloway is a resident of Queens, New York.\n"
        "2. Defendant Atlas Construction Corp. is a New York corporation with principal offices at 200 West 41st Street, New York, NY.\n\n"
        "II. JURISDICTION AND VENUE\n"
        "3. This Court has jurisdiction under 28 U.S.C. § 1332. Venue is proper in this District.\n\n"
        "III. FACTS\n"
        "4. On February 9, 2025, Plaintiff was lawfully walking on the sidewalk adjacent to a construction site operated by Defendant.\n"
        "5. Debris fell from the building and struck Plaintiff, causing serious injuries.\n"
        "6. Defendant failed to maintain a proper safety perimeter, in violation of OSHA standards.\n\n"
        "IV. CAUSE OF ACTION — NEGLIGENCE\n"
        "7. Defendant owed a duty of care to pedestrians.\n"
        "8. Defendant breached that duty by failing to secure the site.\n"
        "9. As a direct result, Plaintiff suffered damages in excess of $250,000.\n\n"
        "PRAYER FOR RELIEF\n"
        "Plaintiff respectfully requests judgment in the amount of $500,000 plus costs and fees.\n"
    )


def _settlement_text() -> str:
    return (
        "SETTLEMENT AGREEMENT AND RELEASE\n\n"
        "This Settlement Agreement is entered into as of June 1, 2025, between Maria Holloway (\"Releasor\") and "
        "Atlas Construction Corp. (\"Releasee\"), collectively the \"Parties\".\n\n"
        "RECITALS\n"
        "WHEREAS the Parties have a pending dispute styled Holloway v. Atlas Construction Corp., Case No. 1:25-cv-04812;\n"
        "WHEREAS the Parties wish to resolve the dispute without further litigation;\n\n"
        "1. PAYMENT. Releasee agrees to pay Releasor the total sum of $185,000, payable in two installments: "
        "$100,000 within thirty (30) days of execution, and $85,000 within ninety (90) days of execution.\n"
        "2. RELEASE. Upon full payment, Releasor releases Releasee from all claims arising from the February 9, 2025 incident.\n"
        "3. CONFIDENTIALITY. The Parties agree to keep the terms of this Agreement confidential.\n"
        "4. GOVERNING LAW. New York law governs this Agreement.\n"
        "5. NO ADMISSION. Nothing in this Agreement constitutes an admission of liability.\n"
    )


def _notice_letter_text() -> str:
    return (
        "PEARSON SPECTER LITT LLP\n"
        "Attorneys at Law\n"
        "120 Park Avenue, New York, NY 10017\n\n"
        "April 22, 2025\n\n"
        "Mr. Daniel Cross\n"
        "CEO, Cross Holdings Inc.\n"
        "500 Madison Avenue\n"
        "New York, NY 10022\n\n"
        "Re: Breach of Joint Venture Agreement dated October 5, 2024\n\n"
        "Dear Mr. Cross,\n\n"
        "We represent Magna Industries LLC in connection with the above-referenced Joint Venture Agreement. "
        "Our client has identified a material breach by Cross Holdings, namely the failure to remit royalty payments "
        "totaling $42,500 due on March 31, 2025.\n\n"
        "Demand is hereby made for full payment within fourteen (14) days. Failure to cure will result in immediate "
        "termination of the Agreement and the filing of suit for damages and injunctive relief.\n\n"
        "Sincerely,\n\nJessica Pearson, Esq.\nPearson Specter Litt LLP\n"
    )


def _service_contract_text() -> str:
    return (
        "MASTER SERVICES AGREEMENT\n\n"
        "This Master Services Agreement (the \"Agreement\") is made as of January 18, 2025, by and among:\n"
        " (a) Quantum Analytics Inc. (\"Vendor\"),\n"
        " (b) Bayview Capital Partners LP (\"Customer\"), and\n"
        " (c) FirstAtlantic Bank, N.A. (\"Escrow Agent\").\n\n"
        "1. SERVICES. Vendor shall provide quarterly portfolio analytics, on-call advisory, and dashboard hosting.\n"
        "2. FEES. Customer shall pay Vendor $36,000 per quarter, due net 30. Late payments accrue interest at 1.5% per month.\n"
        "3. TERM. The initial term is twenty-four (24) months from the Effective Date and renews for successive 12-month terms unless terminated.\n"
        "4. CONFIDENTIALITY. The Parties agree to maintain Confidential Information in confidence for five (5) years.\n"
        "5. LIMITATION OF LIABILITY. Vendor's aggregate liability shall not exceed the total fees paid in the prior twelve (12) months.\n"
        "6. GOVERNING LAW. Delaware law governs this Agreement.\n"
    )


def _affidavit_text() -> str:
    return (
        "AFFIDAVIT OF WITNESS\n\n"
        "State of New York\nCounty of New York\n\n"
        "I, Thomas Reilly, being duly sworn, depose and say:\n\n"
        "1. I am a resident of Manhattan, New York and over the age of eighteen.\n"
        "2. On February 9, 2025, at approximately 2:15 PM, I was walking northbound on West 41st Street.\n"
        "3. I observed a piece of metal scaffolding fall from the construction site at 200 West 41st Street and strike a pedestrian.\n"
        "4. The pedestrian, later identified as Maria Holloway, fell to the sidewalk and appeared seriously injured.\n"
        "5. I did not observe any worker on the building exterior at the moment of the incident.\n\n"
        "Sworn to before me this 18th day of February, 2025.\n\nThomas Reilly\n\nNotary Public, State of New York\n"
    )


def _witness_handwritten_text() -> str:
    return (
        "Witness Statement of Daniela Ortiz\n\n"
        "I was at the corner of 41st and 8th around 2pm.\n"
        "I saw something fall from the building scaffold.\n"
        "It hit a woman in a blue coat. She fell down.\n"
        "I called 911 right away. The truck came in 6 minutes.\n"
        "No workers were outside on the platform.\n\n"
        "Daniela Ortiz - Feb 10 2025"
    )


def _exhibit_photo_caption() -> str:
    return (
        "EXHIBIT A — Photograph of fallen scaffolding component\n"
        "Recovered from sidewalk at 200 W 41st St, Feb 9 2025 at 14:30."
    )


# ─── File writers ──────────────────────────────────────────────────────────────────────────

def _write_docx(path: Path, text: str) -> None:
    doc = DocxDoc()
    for para in text.split("\n"):
        doc.add_paragraph(para)
    doc.save(str(path))


def _write_clean_pdf(path: Path, text: str) -> None:
    c = canvas.Canvas(str(path), pagesize=LETTER)
    width, height = LETTER
    margin = 56
    y = height - margin
    c.setFont("Helvetica", 11)
    for line in text.split("\n"):
        if y < margin:
            c.showPage()
            c.setFont("Helvetica", 11)
            y = height - margin
        # wrap long lines manually
        max_chars = 95
        while len(line) > max_chars:
            cut = line.rfind(" ", 0, max_chars)
            if cut < 0:
                cut = max_chars
            c.drawString(margin, y, line[:cut])
            y -= 14
            line = line[cut:].lstrip()
            if y < margin:
                c.showPage()
                c.setFont("Helvetica", 11)
                y = height - margin
        c.drawString(margin, y, line)
        y -= 14
    c.save()


def _write_image_pdf(path: Path, text: str, *, low_res: bool = False, noise: bool = False) -> None:
    """Render text to an image then embed it in a PDF — simulating a scanned doc."""
    width, height = (1240, 1754) if not low_res else (620, 877)
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Times New Roman.ttf",
                                  size=24 if not low_res else 14)
    except Exception:
        font = ImageFont.load_default()
    margin = 60 if not low_res else 30
    y = margin
    for line in text.split("\n"):
        draw.text((margin, y), line, font=font, fill=(20, 20, 20))
        y += (28 if not low_res else 16)
    if noise:
        import random

        rand = random.Random(42)
        for _ in range(800):
            x = rand.randint(0, width - 1)
            yy = rand.randint(0, height - 1)
            draw.point((x, yy), fill=(180, 180, 180))
    if low_res:
        # downscale then upscale to simulate scan artifacts
        small = img.resize((width // 2, height // 2))
        img = small.resize((width, height))
    pdf_path = path
    img.save(pdf_path.with_suffix(".png"))
    # Embed PNG into a PDF using reportlab
    c = canvas.Canvas(str(pdf_path), pagesize=(width, height))
    c.drawImage(str(pdf_path.with_suffix(".png")), 0, 0, width=width, height=height)
    c.save()
    pdf_path.with_suffix(".png").unlink(missing_ok=True)


def _write_handwritten_image(path: Path, text: str) -> None:
    """Approximate handwriting via a casual italic font + jittered position; Tesseract will struggle,
    triggering the Gemini Vision fallback."""
    import random
    width, height = 1200, 1600
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Apple Chancery.ttf", size=36)
    except Exception:
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Supplemental/SignPainter.ttc", size=36)
        except Exception:
            font = ImageFont.load_default()
    rand = random.Random(7)
    y = 80
    for line in text.split("\n"):
        x = 60 + rand.randint(-6, 6)
        draw.text((x, y + rand.randint(-4, 4)), line, font=font, fill=(20, 20, 60))
        y += 60
    img.save(path)


def _write_exhibit_image(path: Path, caption: str) -> None:
    """A photo-like image with a caption overlay. Tesseract may read the caption; Vision describes the image."""
    import random
    width, height = 1200, 900
    img = Image.new("RGB", (width, height), (60, 60, 70))
    draw = ImageDraw.Draw(img)
    rand = random.Random(11)
    # Draw rough metallic shapes
    for _ in range(40):
        x = rand.randint(60, width - 60)
        y = rand.randint(150, height - 60)
        r = rand.randint(20, 80)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(120, 120, 130), outline=(200, 200, 210))
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf", size=36)
    except Exception:
        font = ImageFont.load_default()
    draw.rectangle((0, 0, width, 110), fill=(255, 255, 255))
    draw.text((40, 30), caption, fill=(20, 20, 20), font=font)
    img.save(path)


# ─── Orchestration ─────────────────────────────────────────────────────────────────────────

SAMPLES: list[dict] = [
    {"filename": "nda.docx",                "text": _nda_text(),               "writer": "docx"},
    {"filename": "complaint.pdf",           "text": _complaint_text(),         "writer": "clean_pdf"},
    {"filename": "settlement.pdf",          "text": _settlement_text(),        "writer": "clean_pdf"},
    {"filename": "notice_letter.pdf",       "text": _notice_letter_text(),     "writer": "image_pdf",  "noise": True},
    {"filename": "service_contract.pdf",    "text": _service_contract_text(),  "writer": "clean_pdf"},
    {"filename": "exhibit_photo.png",       "text": _exhibit_photo_caption(),  "writer": "exhibit"},
    {"filename": "witness_handwritten.png", "text": _witness_handwritten_text(), "writer": "handwritten"},
    {"filename": "affidavit_lowres.pdf",    "text": _affidavit_text(),         "writer": "image_pdf",  "low_res": True, "noise": True},
]


def _write_samples() -> None:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    for s in SAMPLES:
        path = SAMPLES_DIR / s["filename"]
        if s["writer"] == "docx":
            _write_docx(path, s["text"])
        elif s["writer"] == "clean_pdf":
            _write_clean_pdf(path, s["text"])
        elif s["writer"] == "image_pdf":
            _write_image_pdf(path, s["text"], low_res=s.get("low_res", False), noise=s.get("noise", False))
        elif s["writer"] == "exhibit":
            _write_exhibit_image(path, s["text"])
        elif s["writer"] == "handwritten":
            _write_handwritten_image(path, s["text"])
        else:
            raise ValueError(s["writer"])
    logger.info("wrote %d sample docs to %s", len(SAMPLES), SAMPLES_DIR)


def _write_ground_truth() -> None:
    """Hand-coded ground truth for ingestion + extraction + retrieval evals."""
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    documents: dict[str, dict] = {
        "nda.docx": {
            "text": _nda_text(),
            "fields": {
                "doc_type": "nda",
                "parties": ["Hyperion Labs, Inc.", "Northstar Robotics LLC"],
                "dates": ["March 14, 2025"],
                "monetary_amounts": [],
            },
        },
        "complaint.pdf": {
            "text": _complaint_text(),
            "fields": {
                "doc_type": "complaint",
                "parties": ["Maria Holloway", "Atlas Construction Corp."],
                "dates": ["February 9, 2025"],
                "monetary_amounts": ["$250,000", "$500,000"],
            },
        },
        "settlement.pdf": {
            "text": _settlement_text(),
            "fields": {
                "doc_type": "settlement",
                "parties": ["Maria Holloway", "Atlas Construction Corp."],
                "dates": ["June 1, 2025", "February 9, 2025"],
                "monetary_amounts": ["$185,000", "$100,000", "$85,000"],
            },
        },
        "notice_letter.pdf": {
            "text": _notice_letter_text(),
            "fields": {
                "doc_type": "notice",
                "parties": ["Magna Industries LLC", "Cross Holdings Inc.", "Daniel Cross"],
                "dates": ["April 22, 2025", "October 5, 2024", "March 31, 2025"],
                "monetary_amounts": ["$42,500"],
            },
        },
        "service_contract.pdf": {
            "text": _service_contract_text(),
            "fields": {
                "doc_type": "contract",
                "parties": ["Quantum Analytics Inc.", "Bayview Capital Partners LP", "FirstAtlantic Bank, N.A."],
                "dates": ["January 18, 2025"],
                "monetary_amounts": ["$36,000"],
            },
        },
        "affidavit_lowres.pdf": {
            "text": _affidavit_text(),
            "fields": {
                "doc_type": "affidavit",
                "parties": ["Thomas Reilly", "Maria Holloway"],
                "dates": ["February 9, 2025", "February 18, 2025"],
                "monetary_amounts": [],
            },
        },
        "witness_handwritten.png": {
            "text": _witness_handwritten_text(),
            "fields": {
                "doc_type": "affidavit",
                "parties": ["Daniela Ortiz"],
                "dates": ["February 10, 2025"],
                "monetary_amounts": [],
            },
        },
    }
    retrieval_queries = [
        {"query": "Who are the parties to the NDA?", "relevant_snippets": ["Hyperion Labs", "Northstar Robotics"]},
        {"query": "What date did the scaffolding incident occur?", "relevant_snippets": ["February 9, 2025"]},
        {"query": "What is the settlement amount?", "relevant_snippets": ["$185,000"]},
        {"query": "Which jurisdiction governs the master services agreement?", "relevant_snippets": ["Delaware law governs"]},
        {"query": "What was the breach alleged in the notice letter?", "relevant_snippets": ["royalty payments", "$42,500"]},
        {"query": "What did the affidavit say the witness observed?", "relevant_snippets": ["metal scaffolding", "fall"]},
        {"query": "Who is the plaintiff in the complaint?", "relevant_snippets": ["Maria Holloway"]},
        {"query": "What relief does the complaint seek?", "relevant_snippets": ["$500,000"]},
        {"query": "What is the term of the NDA?", "relevant_snippets": ["three (3) years"]},
        {"query": "What deadline did the demand letter set?", "relevant_snippets": ["fourteen (14) days"]},
    ]
    EVAL_DIR.joinpath("ground_truth.json").write_text(
        json.dumps({"documents": documents, "retrieval_queries": retrieval_queries}, indent=2)
    )
    logger.info("wrote ground truth to %s", EVAL_DIR / "ground_truth.json")


async def _register_and_ingest() -> None:
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    async with SessionLocal() as session:
        for s in SAMPLES:
            sample_path = SAMPLES_DIR / s["filename"]
            data = sample_path.read_bytes()
            mime = (
                "application/pdf" if sample_path.suffix == ".pdf"
                else "image/png" if sample_path.suffix == ".png"
                else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                if sample_path.suffix == ".docx" else "application/octet-stream"
            )
            doc = models.Document(
                filename=sample_path.name, mime=mime, status="queued", stage="queued",
                file_path=str(sample_path),
            )
            session.add(doc)
            await session.flush()
            doc_id = doc.id
            await session.commit()
            try:
                await ingest_document(doc_id)
            except Exception as exc:  # noqa: BLE001
                logger.exception("ingest failed for %s: %s", sample_path.name, exc)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    await init_db()
    _write_samples()
    _write_ground_truth()
    await _register_and_ingest()


if __name__ == "__main__":
    asyncio.run(main())
