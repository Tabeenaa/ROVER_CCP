import markdown
import re

def convert_md_to_html(md_path, html_path):
    with open(md_path, "r", encoding="utf-8") as f:
        md_text = f.read()

    # Pre-process horizontal rules to explicit page-break divs
    md_text = re.sub(r'^(?:---|\*\*\*)\s*$', '<div class="page-break"></div>', md_text, flags=re.MULTILINE)

    # Convert markdown to HTML using extensions
    html_body = markdown.markdown(
        md_text,
        extensions=['tables', 'fenced_code', 'nl2br']
    )

    # Style callout boxes and placeholders
    html_body = re.sub(
        r'<pre><code>\+---+\n([\s\S]*?)\+---+</code></pre>',
        r'<div class="figure-placeholder"><div class="fig-inner">\1</div></div>',
        html_body
    )

    full_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>ROVER CCP — Project-Based Learning Report</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Times+New+Roman&display=swap');

  @page {{
    size: A4;
    margin: 25mm 20mm 25mm 25mm; /* Left 25mm for binding */
    @bottom-center {{
      content: counter(page);
      font-family: 'Times New Roman', Times, serif;
      font-size: 11pt;
    }}
  }}

  * {{
    box-sizing: border-box;
  }}

  body {{
    font-family: 'Times New Roman', Times, serif;
    font-size: 12pt;
    line-height: 1.5;
    color: #111827;
    background: #f1f5f9;
    margin: 0;
    padding: 30px 0;
  }}

  .document-container {{
    width: 210mm;
    min-height: 297mm;
    margin: 0 auto;
    background: #ffffff;
    padding: 25mm 20mm 25mm 25mm;
    box-shadow: 0 4px 20px rgba(0,0,0,0.08);
  }}

  @media print {{
    body {{
      background: none;
      padding: 0;
    }}
    .document-container {{
      width: 100%;
      box-shadow: none;
      padding: 0;
      margin: 0;
    }}
    .page-break {{
      page-break-after: always;
      break-after: page;
      height: 0;
    }}
    .no-print {{
      display: none !important;
    }}
  }}

  .page-break {{
    page-break-after: always;
    break-after: page;
    border-top: 1px dashed #cbd5e1;
    margin: 40px 0;
  }}

  h1 {{
    font-size: 16pt;
    font-weight: bold;
    text-align: center;
    color: #003366;
    margin-top: 24pt;
    margin-bottom: 14pt;
    text-transform: uppercase;
    letter-spacing: 0.5px;
  }}

  h2 {{
    font-size: 14pt;
    font-weight: bold;
    color: #003366;
    margin-top: 20pt;
    margin-bottom: 10pt;
    border-bottom: 1.5px solid #003366;
    padding-bottom: 4px;
  }}

  h3 {{
    font-size: 12pt;
    font-weight: bold;
    color: #1e293b;
    margin-top: 16pt;
    margin-bottom: 8pt;
  }}

  p {{
    text-align: justify;
    text-justify: inter-word;
    margin-top: 0;
    margin-bottom: 8pt;
  }}

  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 14pt 0;
    font-size: 10pt;
  }}

  th, td {{
    border: 1px solid #cbd5e1;
    padding: 6pt 8pt;
    text-align: left;
    vertical-align: middle;
  }}

  th {{
    background-color: #003366;
    color: #ffffff;
    font-weight: bold;
    text-align: center;
  }}

  tr:nth-child(even) td {{
    background-color: #f8fafc;
  }}

  pre {{
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-left: 4px solid #4f46e5;
    padding: 10pt;
    font-family: 'Courier New', Courier, monospace;
    font-size: 9.5pt;
    line-height: 1.3;
    overflow-x: auto;
    white-space: pre;
    margin: 12pt 0;
  }}

  code {{
    font-family: 'Courier New', Courier, monospace;
    font-size: 10pt;
    background: #f1f5f9;
    padding: 1px 4px;
    border-radius: 3px;
  }}

  blockquote {{
    border-left: 4px solid #d97706;
    background: #fffbeb;
    padding: 8pt 14pt;
    margin: 12pt 0;
    font-style: italic;
  }}

  ul, ol {{
    margin-top: 0;
    margin-bottom: 8pt;
    padding-left: 24pt;
  }}

  li {{
    margin-bottom: 4pt;
    text-align: justify;
  }}

  .figure-placeholder {{
    border: 2px dashed #0284c7;
    background: #f0f9ff;
    padding: 20pt;
    text-align: center;
    border-radius: 6px;
    margin: 18pt 0;
  }}

  .fig-inner {{
    color: #0369a1;
    font-weight: 600;
    font-size: 11pt;
  }}

  /* Print Action Banner */
  .print-banner {{
    background: #003366;
    color: #ffffff;
    padding: 12px 20px;
    text-align: center;
    font-size: 14px;
    font-weight: 500;
    position: sticky;
    top: 0;
    z-index: 1000;
    box-shadow: 0 2px 10px rgba(0,0,0,0.15);
  }}

  .print-btn {{
    background: #10b981;
    color: #ffffff;
    border: none;
    padding: 6px 16px;
    font-size: 13px;
    font-weight: 600;
    border-radius: 4px;
    cursor: pointer;
    margin-left: 15px;
    transition: background 0.2s;
  }}

  .print-btn:hover {{
    background: #059669;
  }}
</style>
</head>
<body>

<div class="print-banner no-print">
  <span>📄 <strong>University Project Report Preview</strong> — Ready for Print or PDF Export</span>
  <button class="print-btn" onclick="window.print()">🖨️ Print / Save as PDF (Ctrl + P)</button>
</div>

<div class="document-container">
  {html_body}
</div>

</body>
</html>
"""
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(full_html)
    print(f"HTML report saved to {html_path}")

if __name__ == "__main__":
    import os
    docs_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
    convert_md_to_html(
        os.path.join(docs_dir, "Project_Report_ROVER_CCP.md"),
        os.path.join(docs_dir, "Project_Report_ROVER_CCP.html"),
    )
