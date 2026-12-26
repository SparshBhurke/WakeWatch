"""Append new local Git changes to an existing private Word journal (requires python-docx).

The project-local post-commit hook calls this without arguments. If Word holds
a file lock, close Word and rerun this script to pick up any skipped commits.
"""

import argparse
import os
import re
import subprocess
import tempfile
from datetime import date
from pathlib import Path

from docx import Document

ROOT = Path(__file__).resolve().parents[1]
JOURNAL = ROOT / "reports" / "WakeWatch_Journal.docx"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, encoding="utf8").strip()


def update(path=JOURNAL, note=None):
    doc = Document(path)
    previous = doc.core_properties.identifier
    if not re.fullmatch(r"[0-9a-f]{40}", previous):
        raise ValueError("Journal has no last commit identifier. Check the project copy.")
    # Only advance the marker when the complete document saves successfully.
    head = git("rev-parse", "HEAD")
    commits = git("rev-list", "--reverse", "--first-parent", previous + ".." + head).splitlines()
    if not commits and not note:
        return 0
    for commit in commits:
        day, subject = git("show", "-s", "--format=%cs%n%s", commit).split("\n", 1)
        body = git("show", "-s", "--format=%b", commit)
        p = doc.add_paragraph()
        p.add_run(f"{date.fromisoformat(day):%d %B %Y} ({commit[:8]})  ").bold = True
        p.add_run(subject.rstrip(".") + ".")
        if body:
            p.paragraph_format.keep_with_next = True
            doc.add_paragraph(body)
    if note:
        p = doc.add_paragraph()
        p.add_run(f"{date.today():%d %B %Y}  ").bold = True
        p.add_run(note.strip())
    doc.core_properties.identifier = head
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=".journal-", suffix=".docx", delete=False
    ) as f:
        tmp = Path(f.name)
    try:
        doc.save(tmp)
        Document(tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return len(commits)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--note", help="Append a dated explanation, e.g. for work without a commit.")
    args = p.parse_args()
    try:
        update(note=args.note)
    except PermissionError:
        raise SystemExit("Close the journal in Word and rerun tools/update_journal.py to catch up.")
