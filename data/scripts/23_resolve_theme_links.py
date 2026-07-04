#!/usr/bin/env python3
"""
23_resolve_theme_links.py — Lever 1 mutation.

For every atomic note in mentors/*/atomic/*.md:
  - Find the INLINE-LIST frontmatter themes line: `themes: [ ... ]`.
  - For each value: strip surrounding quotes and any existing [[ ]].
      * If _moc/themes/<value>.md EXISTS -> rewrite value to "[[<value>]]".
      * Else (theme outside the canonical set) -> LEAVE as plain quoted string,
        and tally it under unresolved_themes. Never create a dangling link.
  - Rewrite the line as: themes: ["[[a]]", "[[b]]"]  (order preserved).
  - Idempotent: a value already in [[..]] form is left unchanged; re-running is a no-op.
  - Frontmatter-only: ONLY the themes line is changed (plus an optional
    themes_resolved_at stamp line added inside frontmatter). The BODY
    (everything after the closing '---') must be byte-identical before/after.
    A body hash is computed pre/post; if it would change, that file is aborted.

Block-list themes form (`themes:\n  - "[[x]]"`) is NOT matched by the inline
regex and is intentionally left untouched (those are already wikilinks).

Run with system python:
    /usr/bin/python3 23_resolve_theme_links.py
"""
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import glob
import hashlib
import json
import os
import re
import sys
from collections import Counter
from datetime import date

VAULT_ROOT = str(VAULT_DIR)
ATOMIC_GLOB = os.path.join(VAULT_ROOT, "mentors", "*", "atomic", "*.md")
THEMES_DIR = os.path.join(VAULT_ROOT, "_moc", "themes")
STAMP_DATE = date.today().isoformat()

# inline-list themes line: themes: [ ... ]   (single physical line)
INLINE_THEMES_RE = re.compile(r'^themes:\s*\[(.*)\]\s*$')


def canonical_themes():
    s = set()
    for p in glob.glob(os.path.join(THEMES_DIR, "*.md")):
        s.add(os.path.basename(p)[:-3])
    return s


def split_value(token):
    """Strip whitespace, surrounding quotes, and [[ ]] from one list element."""
    t = token.strip()
    if not t:
        return None, None  # empty element
    quote = None
    if (t.startswith('"') and t.endswith('"')) or (t.startswith("'") and t.endswith("'")):
        quote = t[0]
        t = t[1:-1]
    t = t.strip()
    already_link = t.startswith("[[") and t.endswith("]]")
    if already_link:
        inner = t[2:-2].strip()
        return inner, True
    return t, False


def find_frontmatter_bounds(lines):
    """Return (open_idx, close_idx) of the '---' delimiters, or (None, None)."""
    if not lines or lines[0].rstrip("\n").strip() != "---":
        return None, None
    for i in range(1, len(lines)):
        if lines[i].rstrip("\n").strip() == "---":
            return 0, i
    return None, None


def body_hash(lines, close_idx):
    """Hash everything strictly after the closing '---' line."""
    body = "".join(lines[close_idx + 1:])
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def main():
    canon = canonical_themes()
    files = sorted(glob.glob(ATOMIC_GLOB))

    scanned = 0
    changed = 0
    values_resolved = 0
    unresolved = Counter()
    body_hash_ok = 0
    body_hash_violations = []   # files aborted because body would change
    skipped_no_inline = []      # atomics with no inline themes line (block form / none)
    already_resolved_noop = 0   # files where inline themes were all already links

    for path in files:
        scanned += 1
        with open(path, "r", encoding="utf-8") as fh:
            lines = fh.readlines()

        open_idx, close_idx = find_frontmatter_bounds(lines)
        if open_idx is None:
            skipped_no_inline.append((path, "no-frontmatter"))
            continue

        # locate inline themes line WITHIN frontmatter
        themes_line_idx = None
        m = None
        for i in range(open_idx + 1, close_idx):
            mm = INLINE_THEMES_RE.match(lines[i].rstrip("\n"))
            if mm:
                themes_line_idx = i
                m = mm
                break
        if themes_line_idx is None:
            skipped_no_inline.append((path, "no-inline-themes"))
            continue

        pre_hash = body_hash(lines, close_idx)

        inner = m.group(1)
        # split top-level by comma (theme tokens contain no commas)
        raw_tokens = [tok for tok in inner.split(",")]
        new_values = []
        file_changed = False
        file_resolved = 0
        for tok in raw_tokens:
            val, was_link = split_value(tok)
            if val is None:
                continue  # empty element (e.g., "themes: []")
            if val in canon:
                new_values.append('"[[%s]]"' % val)
                if not was_link:
                    file_resolved += 1
                    file_changed = True
            else:
                # outside canonical set -> leave plain quoted string, tally
                new_values.append('"%s"' % val)
                unresolved[val] += 1
                if was_link:
                    # extremely unlikely (a [[link]] to a non-canonical theme);
                    # preserving as plain string would technically change it, so
                    # keep it as a link to avoid altering existing wikilink.
                    new_values[-1] = '"[[%s]]"' % val

        if not file_changed:
            already_resolved_noop += 1
            continue

        new_line = "themes: [%s]\n" % ", ".join(new_values)
        # build new lines: replace themes line, add stamp before closing ---
        new_lines = list(lines)
        new_lines[themes_line_idx] = new_line

        # add stamp line if not already present in frontmatter
        has_stamp = any(
            new_lines[i].lstrip().startswith("themes_resolved_at:")
            for i in range(open_idx + 1, close_idx)
        )
        if not has_stamp:
            # insert right before the closing '---'
            new_lines.insert(close_idx, "themes_resolved_at: %s\n" % STAMP_DATE)
            # close_idx shifts by +1, but body is below it; recompute for hash check
            new_close_idx = close_idx + 1
        else:
            new_close_idx = close_idx

        post_hash = body_hash(new_lines, new_close_idx)
        if post_hash != pre_hash:
            # HARD GUARANTEE violated -> abort this file, write nothing.
            body_hash_violations.append(path)
            continue

        with open(path, "w", encoding="utf-8") as fh:
            fh.writelines(new_lines)

        body_hash_ok += 1
        changed += 1
        values_resolved += file_resolved

    summary = {
        "files_scanned": scanned,
        "files_changed": changed,
        "files_already_resolved_noop": already_resolved_noop,
        "files_skipped_no_inline_themes": len(skipped_no_inline),
        "skipped_examples": skipped_no_inline[:10],
        "total_theme_values_resolved": values_resolved,
        "unresolved_themes": dict(sorted(unresolved.items(), key=lambda kv: -kv[1])),
        "body_hash_preserved_count": body_hash_ok,
        "body_hash_violations": body_hash_violations,
        "all_body_hashes_preserved": len(body_hash_violations) == 0,
        "stamp_date": STAMP_DATE,
    }
    print(json.dumps(summary, indent=2))
    return 0 if not body_hash_violations else 1


if __name__ == "__main__":
    sys.exit(main())
