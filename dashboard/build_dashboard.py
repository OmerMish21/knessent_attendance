#!/usr/bin/env python3
"""Inline sample_data/sample.json into src/index.html -> dist/index.html (one self-contained file)."""
from pathlib import Path
here = Path(__file__).parent
html = (here / "src" / "index.html").read_text(encoding="utf-8")
data = (here / "sample_data" / "sample.json").read_text(encoding="utf-8").replace("</", "<\\/")
(here / "dist").mkdir(exist_ok=True)
(here / "dist" / "index.html").write_text(html.replace("/*__DATA__*/", data, 1), encoding="utf-8")
print("wrote dist/index.html")
