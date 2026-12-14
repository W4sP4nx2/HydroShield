"""Check the structure and source order of HydroShield thesis PDFs.

These automated checks do not establish full PDF/UA conformance; a standards
validator and human assistive-technology review are still needed.
"""
from collections import Counter
from pathlib import Path
import re
from markdown_it import MarkdownIt
from pypdf import PdfReader
from build_papers import PAPERS, SOURCE_DIR, OUTPUT_DIR


def compact(value):
    return ''.join(ch.lower() for ch in str(value) if ch.isalnum())


def source_structure(path):
    tokens = MarkdownIt('commonmark').enable('table').parse(path.read_text())
    headings, images = [], []
    for i, token in enumerate(tokens):
        if token.type == 'heading_open':
            headings.append((f'/H{token.tag[1]}', tokens[i + 1].content))
        if token.type == 'inline':
            images.extend(child.content for child in token.children or [] if child.type == 'image')
    return headings, images, Counter(t.type for t in tokens)


def page_marked_text(page):
    stack, fragments = [], {}
    def before(op, args, cm, tm):
        if op in (b'BDC', b'BMC'):
            attr = args[1] if op == b'BDC' and len(args) > 1 else {}
            stack.append(attr.get('/MCID') if isinstance(attr, dict) else None)
        elif op == b'EMC' and stack:
            stack.pop()
    def text(fragment, cm, tm, font, size):
        if stack and stack[-1] is not None:
            fragments.setdefault(int(stack[-1]), []).append(fragment)
    page.extract_text(visitor_operand_before=before, visitor_text=text)
    return {key: ''.join(value) for key, value in fragments.items()}


def inspect(source, pdf):
    expected_headings, expected_images, expected = source_structure(source)
    reader = PdfReader(pdf)
    root = reader.trailer['/Root']
    assert bool(root.get('/MarkInfo', {}).get('/Marked')), 'missing MarkInfo'
    assert root.get('/Lang') == 'en-US', 'missing document language'
    assert reader.metadata.title == expected_headings[0][1], 'incorrect document title'
    assert reader.metadata.author == 'LWIN NAING KYAW', 'incorrect researcher metadata'
    assert root.get('/ViewerPreferences', {}).get('/DisplayDocTitle'), 'title not shown in viewer'
    assert root['/StructTreeRoot'].get('/RoleMap', {}).get('/Standard') == '/P', 'paragraph role map missing'
    pages = {p.indirect_reference.idnum: page_marked_text(p) for p in reader.pages}
    nodes, counts, figures, headers, ordered_text = [], Counter(), [], [], []
    split_paragraphs = []
    def paragraph_pages(paragraph):
        found = set()
        if '/Pg' in paragraph:
            found.add(paragraph.raw_get('/Pg').idnum)
        def collect(value):
            value = value.get_object() if hasattr(value, 'get_object') else value
            if isinstance(value, list):
                for child in value: collect(child)
            elif isinstance(value, dict):
                if value.get('/Type') == '/MCR' and '/Pg' in value:
                    found.add(value.raw_get('/Pg').idnum)
                if '/K' in value: collect(value['/K'])
        if '/K' in paragraph: collect(paragraph['/K'])
        return found
    def visit(value, page_id=None):
        if isinstance(value, int):
            if page_id in pages:
                ordered_text.append(pages[page_id].get(int(value), ''))
            return
        obj = value.get_object() if hasattr(value, 'get_object') else value
        if isinstance(obj, list):
            for child in obj: visit(child, page_id)
        elif isinstance(obj, dict):
            if '/Pg' in obj:
                page_id = obj.raw_get('/Pg').idnum
            if '/MCID' in obj and page_id in pages:
                ordered_text.append(pages[page_id].get(int(obj['/MCID']), ''))
            role = str(obj.get('/S', ''))
            if role:
                counts[role] += 1
                if role in ('/P', '/Standard') and len(paragraph_pages(obj)) > 1:
                    split_paragraphs.append(role)
                if role in ('/H1', '/H2', '/H3'):
                    page = obj.raw_get('/Pg')
                    child = obj.get('/K', [])
                    if not isinstance(child, list): child = [child]
                    content = ''.join(pages[page.idnum].get(int(mcid), '') for mcid in child if isinstance(mcid, int))
                    nodes.append((role, content))
                if role == '/Figure': figures.append(str(obj.get('/Alt', '')))
                if role == '/TH': headers.append(str(obj.get('/A', '')))
            if '/K' in obj: visit(obj['/K'], page_id)
    visit(root['/StructTreeRoot'])
    assert len(nodes) == len(expected_headings), f'heading count: {len(nodes)}'
    for actual, wanted in zip(nodes, expected_headings):
        assert actual[0] == wanted[0] and compact(actual[1]) == compact(wanted[1]), f'heading order/content: {actual} vs {wanted}'
    assert figures == expected_images, f'figure alt text: {figures}'
    assert counts['/Table'] == expected['table_open'], 'table count'
    assert counts['/TH'] == expected['th_open'] and all('/Column' in a for a in headers), 'table header scope'
    assert counts['/LI'] == expected['list_item_open'], 'list item count'
    assert not split_paragraphs, f'paragraphs cross pages: {len(split_paragraphs)}'
    assert all('/StructParents' in page for page in reader.pages), 'page missing structure parent'
    assert all('/StructParent' in ann.get_object() for page in reader.pages for ann in page.get('/Annots', [])), 'untagged link'
    assert all(ann.get_object().get('/Contents') for page in reader.pages for ann in page.get('/Annots', []) if ann.get_object().get('/Subtype') == '/Link'), 'link missing accessible description'
    # Walk marked-content references in tag-tree order, including continuations
    # on another page, then compare every source block and table cell in order.
    linear = compact(''.join(ordered_text))
    cursor = 0
    tokens = MarkdownIt('commonmark').enable('table').parse(source.read_text())
    for token in tokens:
        if token.type != 'inline' or any(c.type == 'image' for c in token.children or []):
            continue
        text = compact(''.join(c.content for c in token.children or [] if c.type in ('text', 'code_inline')))
        if text:
            position = linear.find(text, cursor)
            assert position >= 0, f'missing or out-of-order source text: {token.content[:80]}'
            cursor = position + len(text)
    extracted = compact(' '.join(page.extract_text() or '' for page in reader.pages))
    assert extracted.count(compact('long description')) >= len(figures), 'missing figure long description'
    print(f'{pdf.name}: {len(reader.pages)} pages; {len(nodes)} ordered headings; {len(figures)} described figures; {counts["/Table"]} tables; {counts["/LI"]} list items')


def main():
    for source, pdf in PAPERS:
        inspect(SOURCE_DIR / source, OUTPUT_DIR / pdf)


if __name__ == '__main__': main()
