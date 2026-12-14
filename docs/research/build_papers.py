"""Build tagged thesis PDFs from structured Markdown using LibreOffice."""
from __future__ import annotations
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from markdown_it import MarkdownIt
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, TextStringObject

ROOT = Path(__file__).resolve().parents[2]
SOURCE_DIR = ROOT / 'docs' / 'research'
OUTPUT_DIR = ROOT.parent / 'HydroShield-PDF' / 'research'
PAPERS = (
    ('session_2_mission_north_star.md', 'HydroShield_Session_2_Mission_and_North_Star.pdf'),
    ('session_3_problem_customer_mvp.md', 'HydroShield_Session_3_Problem_Customer_and_MVP.pdf'),
    ('session_4_riskiest_assumption.md', 'HydroShield_Session_4_Riskiest_Assumption.pdf'),
    ('session_6_theory_of_change_and_measurement_plan.md', 'HydroShield_Session_6_Theory_of_Change_and_Measurement_Plan.pdf'),
    ('ai_engineering_agentic_architecture_pdf.md', 'HydroShield_AI_Engineering_and_Agentic_Architecture.pdf'),
)
URL = re.compile(r'https?://[^\s<>]+')


def document_style(doc, title):
    doc.core_properties.title = title
    doc.core_properties.author = 'LWIN NAING KYAW'
    doc.core_properties.language = 'en-US'
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.0)
    sec.top_margin = sec.bottom_margin = Cm(1.9)
    footer = sec.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    label = footer.add_run('HydroShield | page ')
    label.font.name, label.font.size = 'Arial', Pt(8)
    label.font.color.rgb = RGBColor.from_string('526660')
    page_field = OxmlElement('w:fldSimple')
    page_field.set(qn('w:instr'), 'PAGE')
    footer._p.append(page_field)
    normal = doc.styles['Normal']
    normal.font.name, normal.font.size = 'Arial', Pt(10.5)
    normal.font.color.rgb = RGBColor.from_string('18312C')
    normal.paragraph_format.space_after = Pt(6)
    for level, size in [(1, 19), (2, 15), (3, 12)]:
        style = doc.styles[f'Heading {level}']
        style.font.name, style.font.size = 'Arial', Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string('145A46')
        style.paragraph_format.space_before = Pt(12)
        style.paragraph_format.space_after = Pt(5)
        style.paragraph_format.keep_with_next = True


def add_link(paragraph, label, url):
    relation = paragraph.part.relate_to(url, 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink', is_external=True)
    link = OxmlElement('w:hyperlink')
    link.set(qn('r:id'), relation)
    run = OxmlElement('w:r')
    properties = OxmlElement('w:rPr')
    style = OxmlElement('w:rStyle')
    style.set(qn('w:val'), 'Hyperlink')
    properties.append(style)
    run.append(properties)
    text = OxmlElement('w:t')
    text.text = label
    run.append(text)
    link.append(run)
    paragraph._p.append(link)


def add_text(paragraph, text, bold=False, italic=False):
    start = 0
    for match in URL.finditer(text):
        if match.start() > start:
            run = paragraph.add_run(text[start:match.start()])
            run.bold, run.italic = bold, italic
        raw = match.group()
        address = raw.rstrip('.,;')
        add_link(paragraph, address, address)
        paragraph.add_run(raw[len(address):])
        start = match.end()
    if start < len(text):
        run = paragraph.add_run(text[start:])
        run.bold, run.italic = bold, italic


def add_inline(paragraph, token, source_dir):
    bold = italic = False
    link = None
    label = ''
    for child in token.children or []:
        kind = child.type
        if kind == 'strong_open': bold = True
        elif kind == 'strong_close': bold = False
        elif kind == 'em_open': italic = True
        elif kind == 'em_close': italic = False
        elif kind == 'link_open': link, label = child.attrGet('href'), ''
        elif kind == 'link_close':
            if link and link.startswith(('http://', 'https://')): add_link(paragraph, label, link)
            else: add_text(paragraph, label, bold, italic)
            link = None
        elif kind == 'image':
            image = (source_dir / child.attrGet('src')).resolve()
            if source_dir.resolve() not in image.parents: raise ValueError(f'Image outside source directory: {image}')
            alt = child.content.strip()
            if not alt: raise ValueError(f'Missing alternative text: {image}')
            shape = paragraph.add_run().add_picture(str(image), width=Cm(16.5))
            shape._inline.docPr.set('descr', alt)
        elif kind in ('text', 'code_inline', 'softbreak', 'hardbreak'):
            value = ' ' if kind in ('softbreak', 'hardbreak') else child.content
            if link is not None: label += value
            else: add_text(paragraph, value, bold, italic)


def new_numbering(doc, numbered):
    numbering = doc.part.numbering_part.element
    style_name = 'ListNumber' if numbered else 'ListBullet'
    abstract_id = None
    for abstract in numbering.findall(qn('w:abstractNum')):
        for pstyle in abstract.findall('.//' + qn('w:pStyle')):
            if pstyle.get(qn('w:val')) == style_name:
                abstract_id = int(abstract.get(qn('w:abstractNumId')))
                break
    if abstract_id is None: raise RuntimeError(f'No numbering template: {style_name}')
    num = numbering.add_num(abstract_id)
    override = OxmlElement('w:lvlOverride')
    override.set(qn('w:ilvl'), '0')
    start = OxmlElement('w:startOverride')
    start.set(qn('w:val'), '1')
    override.append(start)
    num.append(override)
    return int(num.get(qn('w:numId')))


def apply_numbering(paragraph, num_id):
    numpr = paragraph._p.get_or_add_pPr().get_or_add_numPr()
    numpr.get_or_add_ilvl().val = 0
    numpr.get_or_add_numId().val = num_id


def build_table(doc, tokens, pos):
    rows = []
    pos += 1
    while tokens[pos].type != 'table_close':
        if tokens[pos].type == 'tr_open': rows.append([])
        elif tokens[pos].type == 'inline': rows[-1].append(tokens[pos])
        pos += 1
    count = len(rows[0])
    table = doc.add_table(rows=len(rows), cols=count)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.style = 'Table Grid'
    widths = [16.8 / count] * count
    if count == 5: widths = [1.5, 4.4, 3.7, 4.4, 2.8]
    elif count == 3: widths = [3.2, 7.1, 6.5]
    elif count == 2: widths = [4.2, 12.6]
    for col, width in zip(table.columns, widths): col.width = Cm(width)
    for ri, values in enumerate(rows):
        row = table.rows[ri]
        row._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
        if ri == 0:
            header = OxmlElement('w:tblHeader')
            header.set(qn('w:val'), 'true')
            row._tr.get_or_add_trPr().append(header)
        for ci, token in enumerate(values):
            cell = row.cells[ci]
            cell.width = Cm(widths[ci])
            para = cell.paragraphs[0]
            para.paragraph_format.space_after = Pt(2)
            add_inline(para, token, SOURCE_DIR)
            for run in para.runs:
                run.font.size = Pt(9)
                if ri == 0: run.bold = True
            if ri == 0:
                shade = OxmlElement('w:shd')
                shade.set(qn('w:fill'), 'DCEFE7')
                cell._tc.get_or_add_tcPr().append(shade)
    return pos


def create_docx(source, dest):
    tokens = MarkdownIt('commonmark').enable('table').parse(source.read_text(encoding='utf-8'))
    if tokens[0].type != 'heading_open' or tokens[0].tag != 'h1': raise ValueError(f'Missing title: {source}')
    doc = Document()
    document_style(doc, tokens[1].content)
    list_stack = []
    paragraph = None
    headings = images = 0
    i = 0
    while i < len(tokens):
        token = tokens[i]
        kind = token.type
        if kind == 'heading_open':
            paragraph = doc.add_heading(level=int(token.tag[1]))
            # A preceding numbered construct can make LibreOffice visually add
            # a second section number even though the DOCX/PDF tag tree contains
            # only the literal heading text. An explicit zero numId prevents
            # inherited list numbering while preserving the heading style/tag.
            num_pr = OxmlElement('w:numPr')
            num_id = OxmlElement('w:numId')
            num_id.set(qn('w:val'), '0')
            num_pr.append(num_id)
            paragraph._p.get_or_add_pPr().append(num_pr)
            headings += 1
        elif kind == 'paragraph_open':
            paragraph = doc.add_paragraph()
            # Some PDF readers omit continuations of split paragraphs from
            # their accessibility tree. Keep each paragraph on one page when
            # it fits; lengthy paragraphs can still flow when necessary.
            paragraph.paragraph_format.keep_together = True
            if list_stack and list_stack[-1][1]:
                apply_numbering(paragraph, list_stack[-1][0])
                list_stack[-1][1] = False
        elif kind in ('bullet_list_open', 'ordered_list_open'):
            list_stack.append([new_numbering(doc, kind == 'ordered_list_open'), False])
        elif kind in ('bullet_list_close', 'ordered_list_close'): list_stack.pop()
        elif kind == 'list_item_open': list_stack[-1][1] = True
        elif kind == 'inline' and paragraph is not None:
            images += sum(1 for t in token.children or [] if t.type == 'image')
            add_inline(paragraph, token, source.parent)
        elif kind == 'table_open': i = build_table(doc, tokens, i)
        elif kind in ('heading_close', 'paragraph_close'): paragraph = None
        i += 1
    doc.save(dest)
    return headings, images


def describe_link_annotations(path):
    """Provide accessible descriptions omitted by LibreOffice's export."""
    writer = PdfWriter(clone_from=PdfReader(path))
    for page in writer.pages:
        for reference in page.get('/Annots', []):
            annotation = reference.get_object()
            if annotation.get('/Subtype') != '/Link' or annotation.get('/Contents'):
                continue
            uri = annotation.get('/A', {}).get('/URI')
            if not uri:
                raise ValueError('Link lacks an accessible description or URI')
            annotation[NameObject('/Contents')] = TextStringObject(f'Open reference: {uri}')
    repaired = path.with_suffix('.accessible.pdf')
    with repaired.open('wb') as output:
        writer.write(output)
    repaired.replace(path)


def inspect_pdf(path, expected_headings, expected_images):
    reader = PdfReader(path)
    root = reader.trailer['/Root']
    if not root.get('/MarkInfo', {}).get('/Marked') or not root.get('/Lang'): raise RuntimeError(f'Missing tags or language: {path}')
    if not reader.metadata.title or '/StructTreeRoot' not in root: raise RuntimeError(f'Missing title or structure tree: {path}')
    roles, images = [], []
    def visit(node):
        node = node.get_object() if hasattr(node, 'get_object') else node
        if isinstance(node, list):
            for child in node: visit(child)
        elif isinstance(node, dict):
            role = node.get('/S')
            if role:
                roles.append(str(role))
                if role == '/Figure': images.append(node.get('/Alt'))
            if '/K' in node: visit(node['/K'])
    visit(root['/StructTreeRoot'])
    headings = sum(role in ('/H1', '/H2', '/H3') for role in roles)
    if headings != expected_headings or len(images) != expected_images or not all(images): raise RuntimeError(f'Structure mismatch: {path}, headings {headings}, images {len(images)}')
    if '/Table' in roles and '/TH' not in roles: raise RuntimeError(f'Table headers missing: {path}')


def main():
    office = shutil.which('soffice')
    if not office: raise RuntimeError('LibreOffice soffice is required to export tagged PDFs')
    requested = set(sys.argv[1:])
    known = {source for source, _ in PAPERS}
    unknown = requested - known
    if unknown:
        raise ValueError(f'Unknown paper source(s): {sorted(unknown)}')
    selected = tuple(paper for paper in PAPERS if not requested or paper[0] in requested)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='hydroshield-papers-') as tmp:
        tmpdir = Path(tmp)
        opts = 'pdf:writer_pdf_Export:{"UseTaggedPDF":{"type":"boolean","value":"true"},"PDFUACompliance":{"type":"boolean","value":"true"},"ExportBookmarks":{"type":"boolean","value":"true"}}'
        for source, filename in selected:
            docx = tmpdir / (Path(filename).stem + '.docx')
            counts = create_docx(SOURCE_DIR / source, docx)
            # A fresh profile per paper prevents a just-exited headless Writer
            # process from accepting the next conversion and returning before
            # the final pages are flushed to disk.
            profile = tmpdir / f"lo-profile-{Path(filename).stem}"
            subprocess.run([office, f'-env:UserInstallation={profile.as_uri()}', '--headless', '--convert-to', opts, '--outdir', str(tmpdir), str(docx)], check=True, capture_output=True, text=True)
            pdf = tmpdir / filename
            describe_link_annotations(pdf)
            inspect_pdf(pdf, *counts)
            shutil.copy2(pdf, OUTPUT_DIR / filename)
            print(f'built {OUTPUT_DIR / filename}: {counts[0]} headings, {counts[1]} figures')


if __name__ == '__main__': main()
