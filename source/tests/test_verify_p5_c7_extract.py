"""Regression tests for ``verify_p5._c7_extract_sentence``.

The contract (docstring at source/verify_p5.py:611) is: return the
sentence containing ``pos``.  The end-of-document case used to return
the WHOLE paper because ``start`` was reset to 0 when no sentence-end
followed ``pos``; on main.tex (85 KB) that turns any citation in the
final sentence into an "engaged" one by accident.

Run: python -m pytest source/tests/test_verify_p5_c7_extract.py -q
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from verify_p5 import _c7_extract_sentence  # noqa: E402


def test_mid_document_returns_previous_plus_current_sentence():
    tex = "Alpha one. Beta two. Gamma cite here. Delta four."
    pos = tex.index("cite")
    out = _c7_extract_sentence(tex, pos)
    assert out == "Beta two. Gamma cite here. "


def test_cite_in_final_sentence_without_trailing_period_does_not_return_whole_paper():
    tex = "Alpha one. Beta two. Gamma cite at the very end"
    pos = tex.index("cite")
    out = _c7_extract_sentence(tex, pos)
    # The whole document (37 chars) would be the bug; the contract is
    # "current + previous sentence" and there is no trailing boundary.
    assert out == "Beta two. Gamma cite at the very end"
    assert len(out) < len(tex)


def test_cite_in_first_sentence_returns_first_sentence_only():
    tex = "Alpha cite here. Beta two."
    pos = tex.index("cite")
    assert _c7_extract_sentence(tex, pos) == "Alpha cite here. "


def test_single_sentence_document_returns_that_sentence():
    tex = "Only cite here"
    pos = tex.index("cite")
    assert _c7_extract_sentence(tex, pos) == tex
