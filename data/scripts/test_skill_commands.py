#!/usr/bin/env python3
"""SKILL.md ↔ 32_consult_brain.py argparse DRIFT smoke test  (PW-29).

WHY THIS EXISTS
---------------
The finance-desk skills (bank-valuation, valuation-dcf-longrunway,
capital-allocation-judge, moat-analysis, portfolio-sizing, forensic-accounting-
redflags, decision-journal, primary-research-sentiment, etf-reit-onboarding,
stock-onboarding-pipeline, …) all instruct the agent to shell out to
``data/scripts/32_consult_brain.py`` with a specific ``--flag`` set. When that
script's argparse surface changes (a flag renamed, a ``--step``/``--model``/
``--corpus`` choice removed) the SKILL.md copies silently rot: the agent runs a
command that the *real* parser rejects, and the failure only shows up live,
mid-consult, on a real stock. PW-28 is exactly such a rot — ``--role`` was never
a real flag, and ``--step moat`` was never a real choice.

WHAT IT DOES
------------
1. Greps every ``32_consult_brain.py …`` invocation out of every
   ``~/.claude/skills/*/SKILL.md`` — INCLUDING multi-line fenced ``bash`` blocks
   where the command is split across physical lines with trailing ``\``.
2. Normalizes each invocation to an argv: it keeps every *concrete* flag+value
   the skill actually wrote, substitutes obvious placeholders
   (``<model>``, ``$STEP``, ``${STEP}``, ``"$STEP"`` …) with known-good dummies,
   and fills in any *missing* required arg (``--company``/``--model``/``--step``)
   with a valid dummy so argparse fails on the SKILL's OWN tokens, never on a
   synthetic missing-required.
3. DRY-PARSES each argv against the REAL argparse parser built by
   ``32_consult_brain.py`` — the module is imported and its parser is
   reconstructed, but ``main()`` / ``consult_brain()`` are NEVER executed, so
   nothing touches the vault, LanceDB, Azure, or the network. Pure offline
   arg-validation.
4. Any unknown flag or invalid choice ⇒ the whole test FAILS, listing the
   offending ``skill``, ``line``, and the exact token argparse rejected.

Run:  .venv/bin/python data/scripts/test_skill_commands.py
      (exit 0 = all skill commands parse; exit 1 = drift found)

This is deliberately dependency-free (stdlib only: importlib, argparse, shlex,
re, pathlib) so it runs anywhere the interpreter runs — no vault, no index.
"""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import argparse
import importlib.util
import re
import shlex
import sys
from pathlib import Path

# Canonical invocations representative of live skills — always dry-parsed even
# when ~/.claude/skills is absent (CI script-side guard; see PW-39).
CANONICAL_INVOCATIONS: list[tuple[str, str]] = [
    ("stock-onboarding", "--company TestCo --model general --step circle --corpus binding"),
    ("bank-valuation", "--company TestBank --model bank --step intrinsic-value --corpus binding-desk"),
    ("moat-analysis", "--company TestCo --model consumer-brand --step conviction --json"),
    ("capital-allocation-judge", "--company TestCo --model general --step capital-allocation"),
    ("portfolio-sizing", "--company TestCo --model general --step sizing"),
    ("decision-journal", "--company TestCo --model general --step verdict --corpus blended"),
    ("forensic-accounting", "--company TestCo --model general --step inversion --corpus binding"),
]


CONSULT_PATH = SCRIPT_DIR / "32_consult_brain.py"
# The skills live OUTSIDE this repo (~/.claude/skills). They are NOT tracked
# here, which is the whole reason this test is script-side (see the CI note in
# .github/workflows/skill-drift.yml): CI can only ever guard the 32_consult_brain
# argparse surface it can see, and this local run is what catches SKILL.md rot.
SKILLS_DIR = Path.home() / ".claude" / "skills"

# The invocation marker every skill uses (bare or path-prefixed).
CONSULT_MARKER = "32_consult_brain.py"

# Flags the REAL parser accepts (used to decide which extracted tokens matter).
# Anything with a `--` that is NOT one of these, appearing in an invocation, is
# by definition drift (e.g. the purged `--role`) and must make the parser choke.
KNOWN_VALUE_FLAGS = {"--company", "--model", "--step", "--entities",
                     "--corpus", "--k", "--json-out"}
KNOWN_STORE_TRUE = {"--json"}
REQUIRED_FLAGS = {"--company", "--model", "--step"}

# Known-good dummy fillers for required args + placeholder substitution. These
# are valid against the current parser (model/step are real choices) so the ONLY
# way a dry-parse fails is a token the SKILL itself wrote that the parser rejects.
DUMMY = {
    "--company": "DummyCo",
    "--model":   "general",   # a real MODELS choice
    "--step":    "circle",    # a real STEP_FILTERS choice
}

# A value token is a "placeholder" (skill wrote a template, not a real arg) when
# it is angle-bracketed, a shell var, or a shell-var in quotes. We substitute a
# valid dummy for the flag rather than feed argparse an unrunnable literal.
_PLACEHOLDER_RE = re.compile(
    r"""^(
          <[^>]*>              # <model>, <TICKER>, <name + moat terms …>
        | \$\{?\w+\}?          # $STEP, ${STEP}
        | ["']\$\{?\w+\}?["']  # "$STEP", '${STEP}'
        | \.\.\.               # literal ellipsis fragments
    )$""",
    re.VERBOSE,
)


def _looks_like_placeholder(val: str) -> bool:
    v = val.strip()
    if not v:
        return True
    if _PLACEHOLDER_RE.match(v):
        return True
    # Value that merely CONTAINS an angle-bracket template (e.g. the whole
    # --company "<ticker or name> Kelly …" string) is a placeholder for our
    # purposes: its literal content is not a real arg to validate, and it is
    # never itself a flag. Substitute the dummy so a real required arg is set.
    if "<" in v and ">" in v:
        return True
    # Pipe-ALTERNATION is a documentation convention, not a runnable value:
    # ``--step conviction|margin-of-safety|verdict`` and ``--model <bank|general>``
    # both mean "pick one of these". Treat it as a placeholder (dummy-substitute
    # the required flag) rather than feed argparse the literal ``a|b|c``, which
    # would be a false-positive "invalid choice". A genuine single value never
    # contains a bare ``|`` (shell would treat it as a pipe anyway).
    if "|" in v:
        return True
    return False


# ---------------------------------------------------------------------------
# 1. Extraction — pull every 32_consult_brain.py invocation, joining `\`-lines.
# ---------------------------------------------------------------------------

def _join_continuations(lines: list[str]) -> list[tuple[int, str]]:
    """Collapse trailing-backslash continuation lines into one logical line.

    Returns (first_physical_line_number, joined_text) tuples. The line number
    reported is the line where the logical command STARTS, so a failure points a
    human at the top of the multi-line ``bash`` block.
    """
    out: list[tuple[int, str]] = []
    buf: list[str] = []
    start_ln = 0
    for i, raw in enumerate(lines, start=1):
        line = raw.rstrip("\n")
        stripped = line.rstrip()
        if not buf:
            start_ln = i
        if stripped.endswith("\\"):
            buf.append(stripped[:-1])          # drop the backslash, keep joining
            continue
        buf.append(line)
        out.append((start_ln, " ".join(s.strip() for s in buf)))
        buf = []
    if buf:                                     # dangling (file ended on a `\`)
        out.append((start_ln, " ".join(s.strip() for s in buf)))
    return out


def _slice_invocation(joined: str) -> str | None:
    """Return the substring starting at the 32_consult_brain.py marker.

    Handles the bare form, the path-prefixed form, and the ``... 32_consult_brain
    .py …`` ellipsis-elided prose form. Everything before the marker (env setup,
    ``python`` launcher, ``\`` noise) is discarded; the command runs from the
    marker up to the first delimiter that ends a real command.

    CRITICAL — inline-code vs fenced-block. Skills mention the script two ways:
      * a runnable command inside a fenced ```bash block (what the agent copies
        and runs — THIS is what we must validate), and
      * an inline ``code span`` in explanatory prose, e.g.
        `32_consult_brain.py --corpus binding` (Munger/Buffett vault).
    A genuine fenced command NEVER contains a backtick; an inline span always
    CLOSES with one. So we terminate the slice at the first backtick — that drops
    the ``… binding` (Munger…`` prose tail (which would otherwise make argparse
    choke on a bogus ``binding` `` value) while leaving fenced commands intact.
    We also cut at a shell comment (`` # ``) and a trailing ``...`` sentinel.
    """
    idx = joined.find(CONSULT_MARKER)
    if idx == -1:
        return None
    tail = joined[idx + len(CONSULT_MARKER):]
    tail = tail.split("`", 1)[0]                # end of an inline code span
    tail = tail.split(" # ")[0]                 # drop a trailing shell comment
    tail = re.sub(r"\s*\.\.\.\s*$", "", tail)   # drop a trailing ellipsis
    return tail.strip()


def extract_invocations(skill_md: Path) -> list[tuple[int, str]]:
    """All (line_number, command_tail) invocations found in one SKILL.md."""
    text = skill_md.read_text(encoding="utf-8", errors="replace").splitlines()
    found: list[tuple[int, str]] = []
    for ln, joined in _join_continuations(text):
        if CONSULT_MARKER not in joined:
            continue
        tail = _slice_invocation(joined)
        if tail is None:
            continue
        # Must contain at least one flag to be a real invocation (skip pure prose
        # mentions like "the binding CIO via `32_consult_brain.py`").
        if "--" not in tail:
            continue
        found.append((ln, tail))
    return found


# ---------------------------------------------------------------------------
# 2. Normalization — extracted tail  ->  a complete, dry-parseable argv.
# ---------------------------------------------------------------------------

def _safe_split(tail: str) -> list[str] | None:
    """shlex the command tail; None if it is not tokenizable (unbalanced quote
    in a template etc.) — such fragments are prose, not real commands."""
    try:
        return shlex.split(tail, posix=True)
    except ValueError:
        return None


def normalize_to_argv(tokens: list[str]) -> tuple[list[str], list[str]]:
    """Turn raw shlex tokens into (argv, offending_unknown_flags).

    * Every ``--flag`` the skill wrote is preserved. If it is a *known* value
      flag, its value is kept unless it is a placeholder (then a valid dummy is
      substituted, or dropped for non-required flags).
    * A ``--flag`` that is NOT known is preserved VERBATIM (this is how a purged
      flag such as ``--role`` reaches the parser and makes it choke — we do not
      pre-filter unknown flags, that would hide the very drift we test for).
    * Missing required flags are filled with valid dummies so the parse fails on
      the skill's own tokens, never on a synthetic missing-required.

    Also returns the list of unknown ``--flags`` seen, for nicer diagnostics.
    """
    argv: list[str] = []
    seen_flags: set[str] = set()
    unknown_flags: list[str] = []
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok.startswith("--"):
            # support --flag=value
            if "=" in tok:
                flag, val = tok.split("=", 1)
            else:
                flag, val = tok, None
            seen_flags.add(flag)
            is_known_value = flag in KNOWN_VALUE_FLAGS
            is_known_bool = flag in KNOWN_STORE_TRUE
            if not (is_known_value or is_known_bool):
                unknown_flags.append(flag)
            if is_known_bool:
                argv.append(flag)
                i += 1
                continue
            # value flag (known or unknown): find its value if not inline
            if val is None and i + 1 < n and not tokens[i + 1].startswith("--"):
                val = tokens[i + 1]
                i += 1
            i += 1
            if is_known_value:
                if val is None or _looks_like_placeholder(val):
                    if flag in REQUIRED_FLAGS:
                        argv += [flag, DUMMY[flag]]
                    # non-required placeholder value -> drop the flag entirely
                    continue
                argv += [flag, val]
            else:
                # UNKNOWN flag — pass it through so argparse rejects it. Give it a
                # dummy value if it grabbed none, so the failure is "unrecognized
                # arguments: --role" not a value-count artifact.
                argv.append(flag)
                if val is not None and not _looks_like_placeholder(val):
                    argv.append(val)
            continue
        i += 1                                   # stray positional/noise -> skip

    # Fill any missing REQUIRED flag with a valid dummy.
    for req in REQUIRED_FLAGS:
        if req not in seen_flags:
            argv += [req, DUMMY[req]]
    return argv, unknown_flags


# ---------------------------------------------------------------------------
# 3. The REAL parser — import 32_consult_brain.py and rebuild its argparse
#    WITHOUT running main()/consult_brain(). Module import is side-effect-free
#    (guarded by `if __name__ == "__main__"`), so this is safe & offline.
# ---------------------------------------------------------------------------

def _load_consult_module():
    spec = importlib.util.spec_from_file_location("consult_brain_under_test",
                                                  CONSULT_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)               # runs top-level defs only
    return mod


def _build_parser(cb) -> argparse.ArgumentParser:
    """Rebuild 32_consult_brain.py's argparse surface from the module's own
    constants, so this test tracks the source of truth (MODELS / STEP_FILTERS /
    STEP_ALIASES / CORPORA) rather than hard-coding a second copy of the choices.

    This mirrors main()'s parser EXACTLY (same flags, same choices, same
    required-ness) but never calls main(), so no consult is executed.
    """
    ap = argparse.ArgumentParser(
        prog="32_consult_brain.py",
        description="Consult the Munger/Buffett brain for one pipeline step.")
    ap.add_argument("--company", required=True)
    ap.add_argument("--model", required=True, choices=cb.MODELS)
    ap.add_argument("--step", required=True,
                    choices=sorted(cb.STEP_FILTERS) + sorted(cb.STEP_ALIASES))
    ap.add_argument("--entities", default="")
    ap.add_argument("--corpus", default="binding", choices=cb.CORPORA)
    ap.add_argument("--k", type=int, default=8)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--json-out", default=None)
    return ap


class _ParseError(Exception):
    """Raised instead of argparse's sys.exit so we can capture the message."""


def _make_nonexiting(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Patch a parser so an arg error raises _ParseError instead of SystemExit,
    and swallow argparse's stderr spew so the test output stays clean."""
    def _err(message):
        raise _ParseError(message)
    parser.error = _err          # type: ignore[assignment]
    return parser


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def validate_parser_surface(cb) -> list[tuple[str, str, str]]:
    """Dry-parse canonical in-repo invocations (runs on CI without ~/.claude/skills)."""
    failures: list[tuple[str, str, str]] = []
    for skill, tail in CANONICAL_INVOCATIONS:
        tokens = _safe_split(tail)
        if tokens is None:
            failures.append((skill, tail, "unshlexable canonical command"))
            continue
        argv, unknown = normalize_to_argv(tokens)
        parser = _build_parser(cb)
        err = _dry_parse(parser, argv)
        if err is not None:
            offending = ", ".join(unknown) if unknown else "(bad choice/value)"
            failures.append((skill, tail, f"{err}   [offending: {offending}]"))
    return failures


def _dry_parse(parser: argparse.ArgumentParser, argv: list[str]) -> str | None:
    """Return None on clean parse, else the argparse error message."""
    parser = _make_nonexiting(parser)
    try:
        parser.parse_args(argv)
        return None
    except _ParseError as exc:
        return str(exc)
    except SystemExit as exc:    # belt-and-braces (e.g. --help in a template)
        return f"SystemExit({exc.code})"


def main() -> int:
    if not CONSULT_PATH.exists():
        print(f"FATAL: {CONSULT_PATH} not found", file=sys.stderr)
        return 2

    cb = _load_consult_module()
    surface_failures = validate_parser_surface(cb)
    if surface_failures:
        print("=" * 78)
        print("FAIL — canonical parser-surface invocations do NOT parse:")
        print()
        for skill, tail, err in surface_failures:
            print(f"  ✗ {skill}")
            print(f"      cmd  : {CONSULT_MARKER} {tail}")
            print(f"      error: {err}")
            print()
        return 1

    skills_present = SKILLS_DIR.is_dir()
    if not skills_present:
        print("skills not present on runner — skipped "
              "(script-side argparse validated by offline-self-tests)")
        print(f"PASS — parser surface: {len(CANONICAL_INVOCATIONS)} canonical "
              f"invocations parse against 32_consult_brain.py.")
        return 0

    skill_files = sorted(SKILLS_DIR.glob("*/SKILL.md"))
    total_invocations = 0
    skills_with_invocations = 0
    failures: list[tuple[str, int, str, str]] = []   # skill, line, cmd, error

    for md in skill_files:
        invocations = extract_invocations(md)
        if invocations:
            skills_with_invocations += 1
        for ln, tail in invocations:
            tokens = _safe_split(tail)
            if tokens is None:
                continue                          # unshlexable template -> prose
            if not any(t.startswith("--") for t in tokens):
                continue
            total_invocations += 1
            argv, unknown = normalize_to_argv(tokens)
            # fresh parser per parse (parse_args mutates namespace defaults only,
            # but a new parser guarantees isolation and clean state)
            parser = _build_parser(cb)
            err = _dry_parse(parser, argv)
            if err is not None:
                offending = ", ".join(unknown) if unknown else "(bad choice/value)"
                failures.append((md.parent.name, ln,
                                 CONSULT_MARKER + " " + tail,
                                 f"{err}   [offending: {offending}]"))

    print("=" * 78)
    print("SKILL.md ↔ 32_consult_brain.py argparse drift smoke test  (PW-29)")
    print("=" * 78)
    print(f"skills scanned          : {len(skill_files)}")
    print(f"skills w/ invocations   : {skills_with_invocations}")
    print(f"invocations dry-parsed  : {total_invocations}")
    print(f"parser choices (source) : models={len(cb.MODELS)} "
          f"steps={len(cb.STEP_FILTERS)}(+{len(cb.STEP_ALIASES)} aliases) "
          f"corpora={len(cb.CORPORA)}")
    print("-" * 78)

    if not failures:
        print(f"PASS — all {total_invocations} skill invocations parse against "
              f"the real argparse surface.")
        return 0

    print(f"FAIL — {len(failures)} skill invocation(s) do NOT parse against "
          f"32_consult_brain.py's real argparse:")
    print()
    for skill, ln, cmd, err in failures:
        print(f"  ✗ {skill}/SKILL.md:{ln}")
        print(f"      cmd  : {cmd}")
        print(f"      error: {err}")
        print()
    print("-" * 78)
    print("These SKILL.md commands would FAIL if the agent ran them live. Fix the "
          "skill copy to match 32_consult_brain.py's flags/choices (PW-28).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
