"""TR-24: prohibited operational-combat concepts are absent from code, fixtures, labels, APIs and documentation.

A prohibited term may appear only in a statement that excludes it (for example "no weapons", "never targeting").
The check looks at the line and its neighbours, because exclusion lists often span two lines.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCAN = [("backend/app", "*.py"), ("backend/tests", "*.py"), ("frontend/src", "*.ts"), ("frontend/src", "*.tsx"),
        ("frontend/e2e", "*.ts"), ("documentation", "*.md"), (".", "README.md"), ("scripts", "*.py"), ("scripts", "*.sh"),
        ("deployment", "*.yml"), ("deployment", "*.sh"), ("deployment", "*.tf")]
PROHIBITED = re.compile(r"weapon|missile|munition|warhead|ammunition|targeting|target[-_ ]?lock|hostile|adversar|swarm|"
                        r"fire[-_ ]?control|lethal|combat|intercept|kinetic|engagement|\bkill|\battack|\bstrike\b|\bthreat",
                        re.IGNORECASE)
EXCLUSION = re.compile(r"\bno\b|\bnot\b|never|must not|exclu|prohibit|without|non-operational|forbid|refus|\bnor\b|"
                       r"does not|cannot|safety boundary|guardrail|PROHIBITED", re.IGNORECASE)
# Benign technical phrases that contain a listed word but have no operational meaning.
BENIGN = re.compile(r"TLS-intercepting|intercepting proxy|threat model|tamper attack|replay attack|brute[- ]force attack|"
                    r"downgrade attack|attacker|timing attack|side-channel", re.IGNORECASE)
SELF = Path(__file__).resolve()


def _files():
    for base, pat in SCAN:
        for f in sorted((ROOT / base).rglob(pat)):
            if "node_modules" in f.parts or "dist" in f.parts or f.resolve() == SELF:
                continue
            yield f


@pytest.mark.vv("TR-24")
def test_no_prohibited_operational_concepts():
    offending = []
    scanned = 0
    for f in _files():
        scanned += 1
        lines = f.read_text(errors="replace").splitlines()
        for i, line in enumerate(lines):
            if not PROHIBITED.search(line) or BENIGN.search(line):
                continue
            ctx = " ".join(lines[max(0, i - 1): i + 2])
            if line.lstrip().startswith(("- ", "* ")):  # bullet: include the list's lead-in sentence
                j = i
                while j > 0 and (lines[j].lstrip().startswith(("- ", "* ")) or not lines[j].strip()):
                    j -= 1
                ctx += " " + lines[j]
            if not EXCLUSION.search(ctx):
                offending.append(f"{f.relative_to(ROOT)}:{i + 1}: {line.strip()[:140]}")
    assert scanned > 100, "scan found too few files; paths are wrong"
    assert not offending, "Prohibited concepts outside an exclusion statement:\n" + "\n".join(offending)


@pytest.mark.vv("TR-24")
def test_scanner_flags_a_prohibited_line(tmp_path):
    """The scanner itself is checked against a positive and a negative example."""
    bad, ok = "def select_target_lock(): pass", "# never provide target-lock or weapon behaviour"
    assert PROHIBITED.search(bad) and not EXCLUSION.search(bad)
    assert PROHIBITED.search(ok) and EXCLUSION.search(ok)
