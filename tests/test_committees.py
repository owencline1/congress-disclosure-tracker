"""Offline tests for name normalization + resolution (no network).

We bypass CommitteeIndex.load() (which fetches live data) by populating the
indexes by hand, so these run in CI.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from congress_suspicious.committees import CommitteeIndex, _norm_member


def test_norm_member_strips_titles_and_initials():
    assert _norm_member("Ron L Wyden") == "ron wyden"
    assert _norm_member("Hon. Nancy Pelosi") == "nancy pelosi"
    assert _norm_member("James E Hon Banks") == "james banks"   # title buried mid-string
    assert _norm_member("Mark R. Warner") == "mark warner"


def _idx(names: dict, lasts: dict) -> CommitteeIndex:
    idx = CommitteeIndex()
    idx._name_to_bioguide = names
    idx._last_to_bios = lasts
    idx._loaded = True
    return idx


def test_primary_key_resolution():
    idx = _idx({"nancy pelosi": "P000197"}, {"pelosi": {"P000197"}})
    assert idx.resolve_bioguide("Hon. Nancy Pelosi") == "P000197"


def test_unambiguous_lastname_fallback_fixes_nicknames():
    # roster has "jim banks"; FMP sends "James E Hon Banks" -> primary key misses
    idx = _idx({"jim banks": "B001299"}, {"banks": {"B001299"}})
    assert idx.resolve_bioguide("James E Hon Banks") == "B001299"


def test_ambiguous_lastname_is_not_guessed():
    # two members named Scott -> fallback must refuse rather than guess wrong
    idx = _idx({"tim scott": "S001184", "david scott": "S001157"},
               {"scott": {"S001184", "S001157"}})
    assert idx.resolve_bioguide("Robert Scott") is None  # unknown first, ambiguous last


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"ok  {fn.__name__}")
    print(f"\n{len(fns)}/{len(fns)} passed")
