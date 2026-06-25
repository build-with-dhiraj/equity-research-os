"""Extract dashboard col-N 'Why (1-line)' from dossier markdown."""
import os
import re
import sys

# The canonical structured-block contract (shared with 77/78/sync_dashboard_extras).
# Imported lazily/defensively so this module keeps working even if the helper is
# unavailable (e.g. on a checkout without it) — the structured first-path is then
# simply skipped and the legacy fallbacks below take over.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import coln_verdict_word as _cvw
except Exception:  # noqa: BLE001
    _cvw = None


def _strip_md(s: str) -> str:
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"\*([^*]+)\*", r"\1", s)
    s = re.sub(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]", r"\1", s)
    return s.strip()


def _skip_boilerplate(line: str) -> bool:
    low = line.lower()
    if line.startswith("[!"):
        return True
    if "v2 machinery grade" in low:
        return True
    if "vault (munger" in low:
        return True
    if "only principles invoked" in low:
        return True
    if "dossier snapshot" in low:
        return True
    if line.startswith("Status:"):
        return True
    return False


def extract_why_from_dossier(text: str, max_len: int = 320) -> str:
    """Return the one-line thesis — same shape as legacy onboarded rows."""
    if not text:
        return ""

    m = re.search(
        r"## One-line thesis(?:[^\n]*)?\s*\n+([\s\S]+?)(?:\n## |\Z)",
        text,
    )

    # FIRST PATH (structured quick-read): if the `## One-line thesis` body is the
    # canonical **Verdict:**/**Best:**/**Worst:** block written by
    # 77_synthesize_dashboard_why, render col-N as
    #   VERDICT · ✅ best: <best> · ⚠️ worst: <worst>
    # (plain verdict word, [[slug]] cites stripped, clamped to max_len). All the
    # legacy fallbacks below are kept untouched for un-migrated dossiers.
    #
    # Phase 2: this path ALSO yields the trailing `· 📰 <date>: <clause>` segment
    # with NO change here — parse_structured_block now carries news_date/news_text
    # from the optional **News:** line, and render_col_n auto-renders the 📰
    # segment (within NEWS_BUDGET) whenever the parsed dict has both. So a block
    # with a **News:** line returns `… · 📰 <date>: <clause>` automatically; a
    # block without one renders byte-identically to before (no 📰).
    if m and _cvw is not None:
        body = m.group(1)
        if _cvw.has_structured_block(body):
            parsed = _cvw.parse_structured_block("## One-line thesis\n\n" + body)
            if parsed:
                # render_col_n reads parsed["news_date"]/["news_text"] off the dict
                # and appends the 📰 segment itself (see coln_verdict_word.render_col_n).
                rendered = _cvw.render_col_n(parsed, max_len=max_len)
                if rendered:
                    return rendered

    if m:
        body = m.group(1)
        mg = re.search(r"\*\*My grade:\*\*\s*(.+?)(?:\n\n|\n\*\*|\Z)", body, re.S)
        if mg:
            line = _strip_md(mg.group(1).split("\n")[0])
            if line and not _skip_boilerplate(line):
                return line[:max_len]
        for line in body.splitlines():
            s = line.strip()
            if not s or s.startswith("**Writer"):
                continue
            if s.startswith(">"):
                continue
            s = _strip_md(s)
            if len(s) > 25 and not _skip_boilerplate(s):
                return s[:max_len]

    for heading in (
        r"## What the business actually does[^\n]*",
        r"## What the business is",
        r"## 1\. The business[^\n]*",
    ):
        bm = re.search(heading + r"\s*\n+([\s\S]+?)(?:\n## |\Z)", text)
        if bm:
            para = bm.group(1).strip().split("\n\n")[0].replace("\n", " ")
            para = _strip_md(para)
            if len(para) > 30 and not _skip_boilerplate(para):
                return para[:max_len]

    for line in text.splitlines():
        s = line.strip()
        if s.startswith("> [!"):
            continue
        if s.startswith("> ") and len(s) > 30:
            inner = _strip_md(s.lstrip("> "))
            if not _skip_boilerplate(inner):
                return inner[:max_len]

    return ""
