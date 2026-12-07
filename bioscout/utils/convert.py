"""Document conversion via LibreOffice (headless).

    bioscout utils convert docx_to_pdf FILE.docx [FILE ...] [-o DIR] [--no-forms]

docx_to_pdf keeps Word form fields / content controls as fillable PDF fields
(LibreOffice's "Create PDF form" option), which Word's own PDF export drops.
Needs LibreOffice; soffice is found on PATH, in the usual Windows install
folders, or via the SOFFICE_PATH environment variable.
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Iterable, Optional

_WINDOWS_CANDIDATES = [
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
]


def find_soffice() -> str:
    """Path to LibreOffice's soffice executable."""
    env = os.environ.get("SOFFICE_PATH")
    if env and Path(env).is_file():
        return env
    for name in ("soffice", "soffice.exe", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    for cand in _WINDOWS_CANDIDATES:
        if Path(cand).is_file():
            return cand
    raise FileNotFoundError(
        "LibreOffice (soffice) not found - install it from libreoffice.org "
        "or set SOFFICE_PATH."
    )


def docx_to_pdf(src, outdir=None, form_fields: bool = True, timeout: int = 120) -> Path:
    """Convert one document (.docx/.doc/.odt/.rtf) to PDF; returns the PDF path."""
    src = Path(src).resolve()
    if not src.is_file():
        raise FileNotFoundError(src)
    outdir = Path(outdir).resolve() if outdir else src.parent
    outdir.mkdir(parents=True, exist_ok=True)

    opts = {
        "ExportFormFields": {"type": "boolean", "value": str(form_fields).lower()},
        "FormsType": {"type": "long", "value": "2"},  # submit format: PDF
        "ExportBookmarks": {"type": "boolean", "value": "true"},
    }
    convert_to = "pdf:writer_pdf_Export:" + json.dumps(opts, separators=(",", ":"))

    # A throwaway profile so this works while LibreOffice is already open.
    with tempfile.TemporaryDirectory() as profile:
        cmd = [find_soffice(), f"-env:UserInstallation={Path(profile).as_uri()}",
               "--headless", "--convert-to", convert_to,
               "--outdir", str(outdir), str(src)]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)

    pdf = outdir / (src.stem + ".pdf")
    if res.returncode != 0 or not pdf.is_file():
        raise RuntimeError(f"conversion failed for {src}\n{res.stdout}\n{res.stderr}")
    return pdf


def run_docx_to_pdf(files: Iterable[str], outdir: Optional[str] = None,
                    form_fields: bool = True) -> int:
    """CLI helper: convert many files (wildcards expanded), print a line each."""
    paths = []
    for pattern in files:
        paths.extend(glob.glob(pattern) or [pattern])  # cmd.exe doesn't expand *
    failed = 0
    for f in paths:
        try:
            print(f"OK   {f} -> {docx_to_pdf(f, outdir, form_fields=form_fields)}")
        except Exception as e:
            failed += 1
            print(f"FAIL {f}: {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Word -> PDF with fillable form fields")
    p.add_argument("files", nargs="+")
    p.add_argument("-o", "--outdir")
    p.add_argument("--no-forms", action="store_true")
    a = p.parse_args()
    raise SystemExit(run_docx_to_pdf(a.files, a.outdir, not a.no_forms))
