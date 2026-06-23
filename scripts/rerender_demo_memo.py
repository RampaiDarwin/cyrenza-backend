"""Re-render the saved demo memo JSON through the DOCX renderer — zero
model calls. Used to iterate on renderer chrome (fonts, cover, footer)
against the exact same gate-passed content, producing a before/after.

Run from the repo root:  .venv/bin/python scripts/rerender_demo_memo.py
"""
import io
import json
import pathlib
import re
import sys
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec  # noqa: E402

DEMO = pathlib.Path(__file__).resolve().parent.parent / "docs" / "demo"
TITLE = "Atlantic Quarter, Cape Town - Investment Committee Memo"

data = json.loads((DEMO / "cyrenza_demo_ic_memo.json").read_text())
content = "\n\n".join(
    f"## {s['heading']}\n\n{s['body']}" for s in data["sections"]
)

spec = RenderSpec(
    title=TITLE,
    content=content,
    sections=None,
    branding=None,
    charts=[],
    table_data=None,
    agent_name="cre-investment-memo",
    professional_format=True,
)
blob = RENDERERS["docx"].render(spec)
out = DEMO / "cyrenza_demo_ic_memo_v2.docx"
out.write_bytes(blob)

z = zipfile.ZipFile(io.BytesIO(blob))
doc = z.read("word/document.xml").decode("utf-8", errors="replace")
foot = ""
for name in z.namelist():
    if "footer" in name:
        foot += z.read(name).decode("utf-8", errors="replace")
fonts = sorted(set(re.findall(r'w:ascii="([^"]+)"', doc)))
print("rendered     :", out)
print("bytes        :", len(blob), "| PK:", blob[:2] == b"PK")
print("fonts in body:", fonts)
print("footnote refs:", doc.count("footnoteReference"))
print("tables       :", doc.count("<w:tbl>"))
print("orphan [?]   :", doc.count("[?]"))
print("cover conf   :", "Private &amp; Confidential" in doc or "Private & Confidential" in doc)
print("footer conf  :", "Private &amp; Confidential" in foot or "Private & Confidential" in foot)
print("footer PAGE  :", "PAGE" in foot)
