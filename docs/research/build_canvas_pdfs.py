"""Build and verify the HydroShield canvas and emergency-coordination PDFs."""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from docx import Document
from pypdf import PdfReader

import build_papers


ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = build_papers.OUTPUT_DIR
DOCUMENTS = (
    (
        ROOT / "docs" / "research" / "business_model_canvas_review_pdf.md",
        "HydroShield_Business_Model_Canvas_Review_Draft.pdf",
        {
            "The nine building blocks",
            "Thesis research gap and contribution",
            "Relationship and preparedness layer",
            "Current roadmap and riskiest assumptions",
            "Climate-action and drinking-water contribution",
            "Review decision",
        },
        ("Customer Segments", "Thesis research gap", "CIATox/SC", "No numerical benefit is demonstrated"),
    ),
    (
        ROOT / "docs" / "EMERGENCY_COORDINATION_REFERENCE.md",
        "HydroShield_Emergency_Coordination_Reference_Note.pdf",
        {
            "Relationship and responsibility map",
            "Preparedness exercise contract",
            "Water-use advisories and alternate water",
            "Related viewer resources",
        },
        ("EXERCISE - NOT AN ACTIVE INCIDENT", "CIATox/SC", "HydroShield cannot publish an advisory"),
    ),
)


def apply_pagination(path: Path, page_break_headings: set[str]) -> None:
    doc = Document(path)
    for paragraph in doc.paragraphs:
        if paragraph.text.strip() in page_break_headings:
            paragraph.paragraph_format.page_break_before = True
    doc.core_properties.author = "LWIN NAING KYAW"
    doc.core_properties.subject = (
        "HydroShield thesis review artifact with explicit evidence and authority boundaries"
    )
    doc.core_properties.keywords = (
        "HydroShield, water quality, business model canvas, emergency coordination, climate adaptation"
    )
    doc.save(path)


def inspect_text(path: Path, required: tuple[str, ...]) -> None:
    reader = PdfReader(path)
    normalized = re.sub(
        r"\s+", " ", "\n".join(page.extract_text() or "" for page in reader.pages)
    )
    missing = [phrase for phrase in required if phrase not in normalized]
    if missing:
        raise RuntimeError(f"Missing required PDF text in {path.name}: {missing}")
    if len(reader.pages) < 3:
        raise RuntimeError(f"Unexpectedly short PDF: {path.name}, {len(reader.pages)} pages")


def build_one(
    source: Path,
    filename: str,
    page_break_headings: set[str],
    required: tuple[str, ...],
    office: str,
    temp_dir: Path,
) -> None:
    stem = Path(filename).stem
    docx = temp_dir / f"{stem}.docx"
    heading_count, image_count = build_papers.create_docx(source, docx)
    apply_pagination(docx, page_break_headings)

    options = (
        'pdf:writer_pdf_Export:{"UseTaggedPDF":{"type":"boolean","value":"true"},'
        '"PDFUACompliance":{"type":"boolean","value":"true"},'
        '"ExportBookmarks":{"type":"boolean","value":"true"}}'
    )
    profile = temp_dir / f"lo-profile-{stem}"
    subprocess.run(
        [
            office,
            f"-env:UserInstallation={profile.as_uri()}",
            "--headless",
            "--convert-to",
            options,
            "--outdir",
            str(temp_dir),
            str(docx),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    pdf = temp_dir / filename
    build_papers.describe_link_annotations(pdf)
    build_papers.inspect_pdf(pdf, heading_count, image_count)
    inspect_text(pdf, required)
    shutil.copy2(pdf, OUTPUT_DIR / filename)


def main() -> None:
    office = shutil.which("soffice")
    if not office:
        raise RuntimeError("LibreOffice soffice is required")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hydroshield-canvas-pdfs-") as temp:
        temp_dir = Path(temp)
        for document in DOCUMENTS:
            build_one(*document, office, temp_dir)
    for _, filename, _, _ in DOCUMENTS:
        print(OUTPUT_DIR / filename)


if __name__ == "__main__":
    main()
