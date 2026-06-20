"""Extract dashboard col-N 'Why (1-line)' from dossier markdown."""
import re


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


def extract_why_from_dossier(text: str, max_len: int = 120) -> str:
    """Return the one-line thesis — same shape as legacy onboarded rows."""
    if not text:
        return ""

    m = re.search(
        r"## One-line thesis(?:[^\n]*)?\s*\n+([\s\S]+?)(?:\n## |\Z)",
        text,
    )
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
