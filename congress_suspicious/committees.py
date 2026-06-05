"""Map a member -> the committees they sit on -> the market sectors those
committees oversee. Powers the F1 "committee_overlap" flag.

Data: the free, current `unitedstates/congress-legislators` project
(no API key). We cache the JSON on disk so we hit the network once.

Honest caveat baked in: the committee->sector mapping below is JUDGMENT, not
ground truth. GICS sectors don't line up cleanly with committee jurisdictions
(e.g. defense primes like Lockheed are GICS "Industrials", not "Defense"), and
a committee's reach is fuzzy. Treat overlap as a hint, not proof of access.
"""

from __future__ import annotations

import json
import unicodedata
import urllib.request
from pathlib import Path
from typing import Optional

_BASE = "https://unitedstates.github.io/congress-legislators"
_CACHE = Path(__file__).resolve().parents[1] / "data" / "cache"

# committee name keyword  ->  GICS sectors (must match the strings yfinance's
# sector_of() returns). Kept deliberately TIGHT: each mapping should name the
# narrowest sector where a member plausibly has issuer-relevant oversight. We
# learned the hard way that broad mappings (e.g. Intelligence->Technology) make
# the overlap flag fire on most large-cap trades and stop discriminating.
#
# Rule of thumb used below: map a committee only to sectors it directly
# regulates/funds/oversees the operators of — not every sector it ever touches.
_COMMITTEE_SECTORS = {
    # Defense primes (LMT, RTX, GD...) are GICS "Industrials".
    "armed services": {"Industrials"},
    # Banks, insurers, asset managers, exchanges.
    "financial services": {"Financial Services"},
    "banking": {"Financial Services"},
    # Oil & gas + the regulated utilities the committee oversees.
    "energy": {"Energy", "Utilities"},
    "natural resources": {"Energy", "Basic Materials"},
    "health": {"Healthcare"},                 # HELP / Energy&Commerce health
    "agriculture": {"Consumer Defensive"},    # food producers/distributors
    "transportation": {"Industrials"},        # airlines, rails, logistics
    "science": {"Technology"},                # narrow committee, real tech remit
    "homeland security": {"Industrials"},     # defense/security contractors
    # Intelligence oversees the IC + its contractors -> defense/intel primes
    # only. (Previously also mapped to Technology; that was too broad and
    # inflated scores for any member who also traded big tech.)
    "intelligence": {"Industrials"},
    "veterans": {"Healthcare"},
    # Deliberately empty: jurisdiction too broad to tie to a clean sector, so
    # mapping them would just manufacture overlap noise.
    "commerce": set(),                        # spans tech/telecom/transport/etc.
    "judiciary": set(),                       # antitrust reach is too diffuse
    "ways and means": set(),                  # tax — economy-wide
    "small business": set(),
}


def _fetch(name: str) -> object:
    _CACHE.mkdir(parents=True, exist_ok=True)
    path = _CACHE / name
    if not path.exists():
        url = f"{_BASE}/{name}"
        with urllib.request.urlopen(url, timeout=30) as r:
            path.write_bytes(r.read())
    return json.loads(path.read_text(encoding="utf-8"))


def _norm(s: str) -> str:
    """Loose name key: strip accents/punctuation/middle initials, lowercase."""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = s.replace(".", " ").replace(",", " ").lower()
    return " ".join(s.split())


def _name_key(first: str, last: str) -> str:
    return f"{_norm(first).split(' ')[0]} {_norm(last)}".strip()


class CommitteeIndex:
    """Resolves member name -> overseen sectors, with on-disk caching."""

    def __init__(self) -> None:
        self._name_to_bioguide: dict[str, str] = {}
        self._last_to_bios: dict[str, set[str]] = {}  # last-name -> bioguides
        self._bioguide_to_committees: dict[str, set[str]] = {}
        self._committee_names: dict[str, str] = {}
        self._loaded = False

    def load(self) -> "CommitteeIndex":
        if self._loaded:
            return self
        legislators = _fetch("legislators-current.json")
        committees = _fetch("committees-current.json")
        membership = _fetch("committee-membership-current.json")

        for leg in legislators:
            bio = leg["id"]["bioguide"]
            nm = leg["name"]
            last = nm.get("last", "")
            self._name_to_bioguide[_name_key(nm.get("first", ""), last)] = bio
            # index the nickname too (roster "Jim" vs FMP "James", etc.)
            if nm.get("nickname"):
                self._name_to_bioguide.setdefault(_name_key(nm["nickname"], last), bio)
            # index official_full as a fallback
            if nm.get("official_full"):
                parts = _norm(nm["official_full"]).split()
                if len(parts) >= 2:
                    self._name_to_bioguide.setdefault(f"{parts[0]} {parts[-1]}", bio)
            # last-name index (final token, so multi-word surnames like
            # "Van Hollen" match on "hollen") for an unambiguous fallback
            lk = _norm(last).split()
            if lk:
                self._last_to_bios.setdefault(lk[-1], set()).add(bio)

        for c in committees:
            self._committee_names[c["thomas_id"]] = c["name"]

        for code, members in membership.items():
            base = code[:4] if len(code) > 4 else code  # subcommittees share prefix
            for m in members:
                bio = m.get("bioguide")
                if bio:
                    self._bioguide_to_committees.setdefault(bio, set()).add(base)

        self._loaded = True
        return self

    def _committee_sectors(self, code: str) -> set:
        name = (self._committee_names.get(code) or "").lower()
        out: set[str] = set()
        for kw, secs in _COMMITTEE_SECTORS.items():
            if kw in name:
                out |= secs
        return out

    def sectors_for_member(self, member: str) -> set:
        """Member display name -> set of overseen sectors (possibly empty)."""
        bio = self.resolve_bioguide(member)
        if not bio:
            return set()
        out: set[str] = set()
        for code in self._bioguide_to_committees.get(bio, set()):
            out |= self._committee_sectors(code)
        return out

    def resolve_bioguide(self, member: str) -> Optional[str]:
        key = _norm_member(member)
        bio = self._name_to_bioguide.get(key)
        if bio:
            return bio
        # Fallback: match on last name alone, but ONLY when it's unambiguous
        # (exactly one current member with that surname). Fixes nickname
        # mismatches like FMP "James E Hon Banks" vs roster "Jim Banks".
        tokens = key.split()
        if tokens:
            bios = self._last_to_bios.get(tokens[-1])
            if bios and len(bios) == 1:
                return next(iter(bios))
        return None


# Honorifics / titles / suffixes to drop from trade-data names before matching.
_TITLES = {"hon", "honorable", "mr", "mrs", "ms", "dr", "rep", "sen", "the",
           "jr", "sr", "ii", "iii", "iv"}


def _norm_member(member: str) -> str:
    """Trade-data names are messy: 'Ron L Wyden', 'Hon. Nancy Pelosi',
    'James E Hon Banks'. Drop titles (anywhere, not just prefix) and single-
    letter middle initials, then reduce to 'first last'."""
    toks = [t for t in _norm(member).split() if t not in _TITLES and len(t) > 1]
    if len(toks) >= 2:
        return f"{toks[0]} {toks[-1]}"
    return " ".join(toks)
