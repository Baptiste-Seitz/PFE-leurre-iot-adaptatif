"""Export the Markdown handover to editable Word and a print PDF (offline)."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urljoin, urlsplit

import pypandoc
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from playwright.sync_api import sync_playwright

DOCS = Path(__file__).resolve().parents[1] / "docs"
SOURCE = DOCS / "passation.md"
WEB_BASE = "https://github.com/Baptiste-Seitz/PFE-leurre-iot-adaptatif/blob/main/docs/"


def portable_links(node):
    """In a downloaded PDF/DOCX, a relative repository link would open a local path."""
    if isinstance(node, list):
        for item in node:
            portable_links(item)
    elif isinstance(node, dict):
        if node.get("t") == "Link":
            target = node["c"][2]
            if not target[0].startswith("#") and not urlsplit(target[0]).scheme:
                target[0] = urljoin(WEB_BASE, target[0])
        for value in node.values():
            portable_links(value)


def word(path):
    doc = Document(path)
    section = doc.sections[0]
    section.page_height, section.page_width = Mm(297), Mm(210)
    section.top_margin = section.bottom_margin = Mm(19)
    section.left_margin = section.right_margin = Mm(20)
    section.header_distance = section.footer_distance = Mm(9)
    base = doc.styles["Normal"]
    base.font.name, base.font.size = "Trebuchet MS", Pt(10.5)
    base.paragraph_format.space_after = Pt(5)
    base.paragraph_format.line_spacing = 1.13
    for level, size in ((1, 24), (2, 19)):
        style = doc.styles[f"Heading {level}"]
        style.font.name, style.font.size = "Georgia", Pt(size)
        style.font.color.rgb = RGBColor.from_string("193C34")
        style.paragraph_format.space_before, style.paragraph_format.space_after = Pt(6), Pt(7)
    header = section.header.paragraphs[0].add_run("ATELIER THERMIQUE  /  B-01")
    header.bold, header.font.size = True, Pt(8)
    footer = section.footer.paragraphs[0]
    footer.add_run("PFE IIoT     /     DOSSIER DE PASSATION                                  ")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    chapters = [p for p in doc.paragraphs if p.style.name == "Heading 2"]
    for p in chapters[1:]:
        p.paragraph_format.page_break_before = True
    for table in doc.tables:
        for i, row in enumerate(table.rows):
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for cell in row.cells:
                if i == 0:
                    shade = OxmlElement("w:shd")
                    shade.set(qn("w:fill"), "E2EDE7")
                    cell._tc.get_or_add_tcPr().append(shade)
                for paragraph in cell.paragraphs:
                    paragraph.style = base
                    paragraph.paragraph_format.space_after = Pt(3)
                    for run in paragraph.runs:
                        run.font.size = Pt(9.5)
    doc.core_properties.title = "Leurre IIoT adaptatif : comprendre et reprendre le projet"
    doc.core_properties.author = "PFE IIoT"
    doc.save(path)


def main():
    tree = json.loads(pypandoc.convert_file(str(SOURCE), "json", format="gfm"))
    portable_links(tree)
    contents = json.dumps(tree, ensure_ascii=False)
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        docx, pdf = folder / "passation.docx", folder / "passation.pdf"
        pypandoc.convert_text(contents, "docx", format="json", outputfile=str(docx))
        word(docx)
        html = pypandoc.convert_text(contents, "html5", format="json", extra_args=["--no-highlight"])
        css = (DOCS / "passation-print.css").read_text(encoding="utf-8")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", args=["--disable-background-networking"])
            page = browser.new_page()
            page.route("**/*", lambda route: route.abort())
            page.set_content(f'<!doctype html><html lang="fr"><meta charset="utf-8"><title>Passation : atelier B-01</title>'
                             f"<style>{css}</style><body>{html}</body></html>")
            page.pdf(path=str(pdf), format="A4", prefer_css_page_size=True, print_background=True,
                     display_header_footer=True, header_template="<span></span>",
                     footer_template='<div style="width:100%;text-align:right;padding-right:18mm;'
                                     'font:8px sans-serif;color:#375a4d">PFE IIoT · PASSATION &nbsp; / &nbsp; '
                                     '<span class="pageNumber"></span> · <span class="totalPages"></span></div>')
            browser.close()
        for output in (docx, pdf):
            (DOCS / output.name).write_bytes(output.read_bytes())
            print(f"docs/{output.name}")


if __name__ == "__main__":
    main()
