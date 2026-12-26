# WakeWatch development journal

Keep the existing local Word journal at `reports/WakeWatch_Journal.docx` up to date when changing WakeWatch. Keep the document and private test inputs out of Git.

Write a concise commit subject and body covering the problem, fix, verification and any limitations. The local post-commit hook appends them to the journal. For uncommitted work or later test results use `python tools/update_journal.py --note "…"` with a Python runtime containing python-docx. Verify the journal after changes. If Word locks it, rerun the updater when available to collect pending commits. Preserve existing entries and edits.
