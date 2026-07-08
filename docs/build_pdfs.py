"""Convert markdown docs to styled PDFs via WeasyPrint.

Usage: python /app/docs/build_pdfs.py
Outputs: /app/docs/*.pdf
"""
from pathlib import Path

import markdown
from weasyprint import HTML, CSS

DOCS_DIR = Path("/app/docs")

CSS_HANDBOOK = """
@page {
  size: A4;
  margin: 20mm 18mm 20mm 18mm;
  @bottom-right { content: counter(page) " / " counter(pages); font-size: 9pt; color: #6B6B6B; }
  @bottom-left  { content: "Enrollment Recovery Platform — Engineering Handbook"; font-size: 9pt; color: #6B6B6B; }
}
body {
  font-family: "Helvetica", "Arial", sans-serif;
  font-size: 9.5pt;
  line-height: 1.45;
  color: #1a1a1a;
}
h1 { font-size: 24pt; color: #1a1a1a; border-bottom: 2px solid #8A4E18; padding-bottom: 8px; margin-top: 0; }
h2 { font-size: 15pt; color: #8A4E18; border-bottom: 1px solid #E5E1DA; padding-bottom: 4px; margin-top: 24px; }
h3 { font-size: 11.5pt; color: #3C5A4F; margin-top: 14px; }
h4 { font-size: 10pt; color: #444; }
p { margin: 6px 0; }
code {
  font-family: "Menlo","Consolas","Courier New",monospace;
  font-size: 8.8pt;
  background: #F5F1E8;
  padding: 1px 5px;
  border-radius: 3px;
  color: #8A4E18;
}
pre {
  background: #FAF7F1;
  border-left: 3px solid #8A4E18;
  border-radius: 3px;
  padding: 10px 12px;
  font-family: "Menlo","Consolas","Courier New",monospace;
  font-size: 8.4pt;
  line-height: 1.4;
  white-space: pre-wrap;
  page-break-inside: avoid;
}
pre code { background: none; padding: 0; color: #1a1a1a; }
table { border-collapse: collapse; width: 100%; margin: 10px 0; font-size: 8.8pt; page-break-inside: avoid; }
th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid #E5E1DA; vertical-align: top; }
th { background: #FAF7F1; color: #8A4E18; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; font-size: 8.4pt; }
tr:nth-child(even) td { background: #FDFCF8; }
ul, ol { margin: 6px 0; padding-left: 22px; }
li { margin: 3px 0; }
blockquote { border-left: 3px solid #DCE7E2; margin: 10px 0; padding: 6px 12px; background: #F6FAF7; font-style: italic; color: #3C5A4F; }
hr { border: 0; border-top: 1px solid #E5E1DA; margin: 18px 0; }
strong { color: #1a1a1a; }
a { color: #8A4E18; text-decoration: none; }
"""

CSS_SALES = """
@page {
  size: A4;
  margin: 18mm 16mm 18mm 16mm;
  @bottom-right { content: counter(page) " / " counter(pages); font-size: 9pt; color: #A0968C; }
}
body {
  font-family: "Helvetica","Arial",sans-serif;
  font-size: 10.5pt;
  line-height: 1.55;
  color: #1a1a1a;
}
h1 { font-size: 30pt; color: #1a1a1a; margin: 0 0 6px 0; letter-spacing: -0.5px; }
h2 { font-size: 15pt; color: #8A4E18; font-weight: 500; margin-top: 0; margin-bottom: 20px; font-style: italic; }
h3 { font-size: 13pt; color: #3C5A4F; margin-top: 22px; margin-bottom: 6px; border-bottom: 1px solid #E5E1DA; padding-bottom: 4px; }
p { margin: 8px 0; }
ul { padding-left: 22px; margin: 8px 0; }
li { margin: 5px 0; }
strong { color: #8A4E18; }
em { color: #3C5A4F; }
table { border-collapse: collapse; width: 100%; margin: 12px 0; page-break-inside: avoid; }
th, td { padding: 8px 10px; border-bottom: 1px solid #E5E1DA; vertical-align: top; font-size: 10pt; }
th { background: #FAF7F1; color: #8A4E18; font-weight: 600; text-align: center; letter-spacing: 0.03em; }
tr td:first-child { font-weight: 500; }
tr:nth-child(even) td { background: #FDFCF8; }
hr { border: 0; border-top: 2px solid #DCE7E2; margin: 20px 0; }
code { background: #F5F1E8; padding: 1px 5px; border-radius: 3px; color: #8A4E18; font-size: 9.5pt; }
blockquote { border-left: 3px solid #DCE7E2; background: #F6FAF7; padding: 8px 14px; margin: 12px 0; color: #3C5A4F; }
"""


def build(src_md: Path, out_pdf: Path, css_text: str) -> None:
    html_body = markdown.markdown(
        src_md.read_text(encoding="utf-8"),
        extensions=["extra", "tables", "sane_lists", "toc"],
    )
    html = f"<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>{html_body}</body></html>"
    HTML(string=html).write_pdf(out_pdf, stylesheets=[CSS(string=css_text)])
    print(f"OK  {src_md.name} → {out_pdf.name}  ({out_pdf.stat().st_size // 1024} KB)")


def main() -> None:
    build(DOCS_DIR / "ENGINEERING_HANDBOOK.md", DOCS_DIR / "ENGINEERING_HANDBOOK.pdf", CSS_HANDBOOK)
    build(DOCS_DIR / "SALES_ONE_PAGER.md",     DOCS_DIR / "SALES_ONE_PAGER.pdf",     CSS_SALES)


if __name__ == "__main__":
    main()
