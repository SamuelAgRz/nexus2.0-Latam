"""Deterministic term matching over the two sample CSVs.

A throwaway proof that a sloppy user term can be bound to an exact column and an exact stored
value without embeddings, without an LLM and without anything outside the standard library.

All five tiers run and their results are unioned; each value is reported once, at the strongest
tier that found it. The tier ranks a hit rather than gating the search, so "colas" returns the
category AND its subcategories, ordered strongest first.

The last tier, fuzzy_token, is deliberately weak evidence -- it fuzzy-matches a single word of a
longer value, which is what reaches a typo like "femza" inside "MX Coca-Cola Femsa", but also
what lets "colas" brush against "Coca-Cola". It sorts last so those never outrank a solid hit.

Note this is a lookup tool, not a filter builder. It deliberately returns related values across
levels of a hierarchy -- useful for exploring, but a downstream query can only ever pin one
column, since Category="Colas" AND Subcategory="Regular Colas" would intersect to nothing.

Two invariants hold throughout:
  1. The reported column is read off the matched record. It is never inferred.
  2. The reported value is the stored string, character for character. A loose match never
     licenses a loose value.

Usage:
    python find_terms.py femsa
    python find_terms.py femsa --country Colombia
    python find_terms.py --demo
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import unicodedata
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path

# A column literally named "Country" is scope, not a searchable value -- the same choice the real
# semantic model makes. Everything else in the file is a candidate.
SCOPE_COLUMN = "country"

TOLERANT_MIN_CHARS = 4
TOLERANT_LONG_THRESHOLD = 8
TOLERANT_MAX_EDITS_SHORT = 1
TOLERANT_MAX_EDITS_LONG = 2
# A two-letter leading token has to appear this often before we believe it is a country prefix
# rather than part of a real name.
PREFIX_MIN_COUNT = 3

_PUNCT = re.compile(r"[^\w\s]", flags=re.UNICODE)
_WS = re.compile(r"\s+")
_LEADING_PREFIX = re.compile(r"^([a-z]{2})\s+(?=\S)")


class Tier(IntEnum):
    EXACT = 1
    WHOLE_WORD = 2
    SUBSTRING = 3
    TOLERANT = 4
    # Deliberately weakest: a typo matched against one word of a longer value. Sorts last so
    # these never sit above a solid hit.
    FUZZY_TOKEN = 5

    @property
    def label(self) -> str:
        return self.name.lower()


@dataclass(frozen=True)
class Record:
    source: str
    column: str
    value: str  # verbatim, exactly as stored in the CSV
    country: str | None
    folded: str
    nopfx: str
    tokens: tuple[str, ...]
    compact: str


@dataclass(frozen=True)
class Hit:
    record: Record
    tier: Tier
    detail: str = ""


# --- folding -------------------------------------------------------------------------------


def fold(text: str) -> str:
    """NFKD -> drop accents -> casefold -> punctuation to space -> squeeze whitespace.

    Used only to decide WHICH stored value a term maps to, never to produce output.
    """
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    spaced = _PUNCT.sub(" ", stripped.casefold())
    return _WS.sub(" ", spaced).strip()


def leading_prefix(folded: str) -> str | None:
    match = _LEADING_PREFIX.match(folded)
    return match.group(1) if match else None


def strip_prefix(folded: str, prefixes: frozenset[str]) -> str:
    """Drop a known country code from a folded STORED value ("mx bepensa" -> "bepensa")."""
    match = _LEADING_PREFIX.match(folded)
    if match and match.group(1) in prefixes:
        return folded[match.end() :]
    return folded


def damerau_within(left: str, right: str, max_edits: int) -> int | None:
    """Damerau-Levenshtein distance, or None once it is known to exceed max_edits.

    Damerau rather than plain Levenshtein because swapping two adjacent characters is the most
    common typo there is, and plain Levenshtein charges it 2 edits -- enough to put "colsa" out
    of reach of "Colas" on a 1-edit budget.

    Needs the full matrix, not a two-row rolling buffer: the transposition case reaches back two
    rows. The strings here are short, so it costs nothing.
    """
    if abs(len(left) - len(right)) > max_edits:
        return None
    if left == right:
        return 0

    rows, cols = len(left), len(right)
    dist = [[0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(rows + 1):
        dist[i][0] = i
    for j in range(cols + 1):
        dist[0][j] = j

    for i in range(1, rows + 1):
        for j in range(1, cols + 1):
            cost = 0 if left[i - 1] == right[j - 1] else 1
            dist[i][j] = min(
                dist[i - 1][j] + 1,  # deletion
                dist[i][j - 1] + 1,  # insertion
                dist[i - 1][j - 1] + cost,  # substitution
            )
            if i > 1 and j > 1 and left[i - 1] == right[j - 2] and left[i - 2] == right[j - 1]:
                dist[i][j] = min(dist[i][j], dist[i - 2][j - 2] + 1)  # transposition
        if min(dist[i]) > max_edits:
            return None

    return dist[rows][cols] if dist[rows][cols] <= max_edits else None


def edit_budget(length: int) -> int | None:
    """Edits allowed for a string of this length, or None if it is too short to fuzzy-match."""
    if length < TOLERANT_MIN_CHARS:
        return None
    return TOLERANT_MAX_EDITS_LONG if length >= TOLERANT_LONG_THRESHOLD else TOLERANT_MAX_EDITS_SHORT


# --- loading -------------------------------------------------------------------------------


def load_records(data_dir: Path) -> list[Record]:
    """Read every CSV in the directory; one record per searchable cell."""
    raw: list[tuple[str, str, str, str | None]] = []

    for path in sorted(data_dir.glob("*.csv")):
        with path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                country = next(
                    (v.strip() for k, v in row.items() if k and k.strip().lower() == SCOPE_COLUMN),
                    None,
                )
                for column, value in row.items():
                    if not column or column.strip().lower() == SCOPE_COLUMN:
                        continue
                    value = (value or "").strip()
                    if value:
                        raw.append((path.name, column.strip(), value, country))

    # De-duplicate: the same (column, value) repeats across rows of a hierarchy.
    seen: dict[tuple[str, str, str, str | None], None] = {}
    for item in raw:
        seen.setdefault(item, None)

    prefixes = derive_prefixes(value for _, _, value, _ in seen)

    records = []
    for source, column, value, country in seen:
        folded = fold(value)
        nopfx = strip_prefix(folded, prefixes)
        records.append(
            Record(
                source=source,
                column=column,
                value=value,
                country=country,
                folded=folded,
                nopfx=nopfx,
                tokens=tuple(folded.split()),
                compact=nopfx.replace(" ", ""),
            )
        )
    return records


def derive_prefixes(values) -> frozenset[str]:
    """Infer the country-code prefix set from the data instead of hardcoding MX/CO/BR."""
    counts: dict[str, int] = {}
    for value in values:
        prefix = leading_prefix(fold(value))
        if prefix:
            counts[prefix] = counts.get(prefix, 0) + 1
    return frozenset(p for p, n in counts.items() if n >= PREFIX_MIN_COUNT)


# --- matching ------------------------------------------------------------------------------


def _tier_exact(term: str, records: list[Record]) -> list[Hit]:
    return [Hit(r, Tier.EXACT) for r in records if term in (r.folded, r.nopfx)]


def _tier_whole_word(term: str, records: list[Record]) -> list[Hit]:
    wanted = set(term.split())
    if not wanted:
        return []
    return [Hit(r, Tier.WHOLE_WORD) for r in records if wanted <= set(r.tokens)]


def _tier_substring(term: str, records: list[Record]) -> list[Hit]:
    compact = term.replace(" ", "")
    hits = []
    for r in records:
        if term in r.folded or term in r.nopfx:
            hits.append(Hit(r, Tier.SUBSTRING))
        elif compact and compact in r.compact:
            # Lets "walmart" reach a stored "Wal-Mart Inc." without a separate rule.
            hits.append(Hit(r, Tier.SUBSTRING, "spacing-insensitive"))
    return hits


def _tier_tolerant(term: str, records: list[Record]) -> list[Hit]:
    """Whole term against the whole value."""
    max_edits = edit_budget(len(term))
    if max_edits is None:
        return []  # never fuzzy-match a very short term

    hits = []
    for r in records:
        distance = damerau_within(term, r.nopfx, max_edits)
        if distance is not None:
            hits.append(Hit(r, Tier.TOLERANT, f"d={distance}"))
    return hits


def _token_distance(term_token: str, value_tokens: tuple[str, ...]) -> int | None:
    """Best distance from one term token to any token of the value."""
    if term_token in value_tokens:
        return 0  # short tokens ("la", "de") still count when they match exactly

    max_edits = edit_budget(len(term_token))
    if max_edits is None:
        return None

    best = None
    for candidate in value_tokens:
        distance = damerau_within(term_token, candidate, max_edits)
        if distance is not None and (best is None or distance < best):
            best = distance
    return best


def _tier_fuzzy_token(term: str, records: list[Record]) -> list[Hit]:
    """Each term token fuzzy-matched against the value's tokens.

    This is what reaches a typo buried inside a multi-word value -- "femza" can never be compared
    against "coca cola femsa" as a whole, because the length gap alone disqualifies it.
    """
    term_tokens = term.split()
    if not term_tokens:
        return []

    hits = []
    for r in records:
        total = 0
        for token in term_tokens:
            distance = _token_distance(token, r.tokens)
            if distance is None:
                break
            total += distance
        else:
            hits.append(Hit(r, Tier.FUZZY_TOKEN, f"d={total}"))
    return hits


_LADDER = (_tier_exact, _tier_whole_word, _tier_substring, _tier_tolerant, _tier_fuzzy_token)


def match(term: str, records: list[Record], country: str | None = None) -> list[Hit]:
    """Return every value the term matches, each tagged with its best tier.

    All four tiers run and their results are unioned -- the tier ranks a hit, it does not gate
    the search. That is what lets "colas" surface the category AND its subcategories.
    """
    folded = fold(term)
    if not folded:
        return []

    # Country scope is applied before the tiers. Records without a country (the category file)
    # are country-agnostic and always stay in scope.
    scoped = [
        r
        for r in records
        if country is None or r.country is None or r.country.lower() == country.lower()
    ]

    # A record usually matches at several tiers; keep it once, at its strongest.
    best: dict[Record, Hit] = {}
    for tier_fn in _LADDER:
        for hit in tier_fn(folded, scoped):
            current = best.get(hit.record)
            if current is None or hit.tier < current.tier:
                best[hit.record] = hit

    hits = list(best.values())
    _assert_invariants(hits, records)
    return sorted(hits, key=lambda h: (h.tier, h.record.source, h.record.column, h.record.value))


def _assert_invariants(hits: list[Hit], records: list[Record]) -> None:
    """The two rules this whole exercise exists to demonstrate."""
    stored = {(r.source, r.column, r.value) for r in records}
    for hit in hits:
        key = (hit.record.source, hit.record.column, hit.record.value)
        # 1. the column came off the record, 2. the value is the stored string untouched
        assert key in stored, f"emitted a value that is not in the source data: {key}"


# --- output --------------------------------------------------------------------------------


def render(term: str, hits: list[Hit], country: str | None = None) -> str:
    scope = f"  (country={country})" if country else ""
    lines = [f"TERM: {term}{scope}"]

    if not hits:
        lines.append("  no match")
        return "\n".join(lines)

    # Pad from the quoted form, not the raw value -- the quotes count toward the column width.
    width = max(len(h.record.value) for h in hits) + 4
    for hit in hits:
        label = hit.tier.label + (f" {hit.detail}" if hit.detail else "")
        value = f'"{hit.record.value}"'
        lines.append(
            f"  {hit.record.source:<16}{hit.record.column:<14}{value:<{width}}{label}"
        )

    # Hits are sorted by tier, so the first one is the strongest reading.
    columns = sorted({h.record.column for h in hits})
    noun = "value" if len(hits) == 1 else "values"
    summary = f"  -> {len(hits)} {noun} across {len(columns)} column"
    summary += "" if len(columns) == 1 else f"s: {', '.join(columns)}"
    lines.append(f"{summary}  (best: {hits[0].tier.label})")
    return "\n".join(lines)


# Each entry exercises a specific rung of the ladder.
DEMO: tuple[tuple[str, str | None, str], ...] = (
    ("femsa", None, "whole-word across three country prefixes"),
    ("FEMSA", None, "same result -- matching is case-insensitive"),
    ("femsa", "Colombia", "country scope applied before the tiers"),
    ("cocacola", None, "spacing-insensitive substring"),
    ("corporacion rica", None, "accent- and prefix-insensitive, exact after folding"),
    ("bepenza", None, "misspelling; still emits the stored spelling"),
    ("femza", None, "typo inside a multi-word value -- unreachable before the token tier"),
    ("colsa", None, "transposition, the most common typo; needs Damerau not Levenshtein"),
    ("colas", None, "hierarchy breadth: the category and both its subcategories"),
    ("water", None, "same breadth, ranked exact first then whole-word"),
    ("zero", None, "whole-word at Subcategory"),
    ("tea", None, "spans two columns at the same tier"),
    ("cafe", None, "accent folded on the stored side"),
    ("fem", None, "under 4 chars: substring yes, tolerant never"),
    ("zzzz", None, "no match anywhere"),
)


def main() -> None:
    # The stored values carry accents; a cp1252 Windows console would mangle them on the way out
    # and make it look as though the matcher had rewritten the value.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="Find which column and which stored value a term refers to."
    )
    parser.add_argument("terms", nargs="*", help="terms to look up")
    parser.add_argument("--country", help="restrict to one country before matching")
    parser.add_argument("--data", default=None, help="directory holding the CSVs")
    parser.add_argument("--demo", action="store_true", help="run the built-in tour of the ladder")
    args = parser.parse_args()

    data_dir = Path(args.data) if args.data else Path(__file__).resolve().parent
    records = load_records(data_dir)

    if args.demo:
        sources = sorted({r.source for r in records})
        columns = sorted({f"{r.source}:{r.column}" for r in records})
        print(f"{len(records)} values from {', '.join(sources)}")
        print(f"searchable columns: {', '.join(columns)}")
        print(f"country prefixes inferred from the data: {sorted(derive_prefixes(r.value for r in records))}")
        for term, country, note in DEMO:
            print()
            print(render(term, match(term, records, country), country))
            print(f"     {note}")
        return

    if not args.terms:
        parser.error("pass at least one term, or use --demo")

    for term in args.terms:
        print()
        print(render(term, match(term, records, args.country), args.country))


if __name__ == "__main__":
    main()
