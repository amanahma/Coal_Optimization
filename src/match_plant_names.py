"""
Phase 1 (name matching): fuzzy-match CEA panel plant names to WRI plant
node names in india_coal_plants_nodes.csv.

Restricted to rail-fed plants only (mode_of_transport contains "RAIL" in
at least one panel row) — this project is rail-freight only, so there is
no point reviewing/confirming name matches for plants that never enter
the rail-linked analysis.

This produces data/processed/plant_name_mapping_REVIEW.csv, a REVIEW file:
every non-exact match is a *candidate*, not a decision. The
`confirmed_wri_name` column is left blank for every fuzzy match — a human
must fill it in (or leave it blank to exclude the plant from
coordinate-dependent analysis). Only true exact-string matches (after
light normalization, score == 1.0) are pre-filled, since there is no
ambiguity to review there.

Uses stdlib difflib only (no network / package installs).
"""

import re
import difflib
import pathlib
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parent.parent
CEA_PATH = ROOT / "data" / "raw" / "cea_coal_panel.csv"
NODES_PATH = ROOT / "data" / "external" / "india_coal_plants_nodes.csv"
OUT_PATH = ROOT / "data" / "processed" / "plant_name_mapping_REVIEW.csv"

FUZZY_HIGH_THRESHOLD = 0.80
FUZZY_LOW_THRESHOLD = 0.55

# Generic corporate / legal words that add noise to matching but carry no
# plant-identity information.
CORPORATE_WORDS = {
    "LIMITED", "LTD", "PRIVATE", "PVT", "COMPANY", "CO", "INC",
    "GENERATION", "ENERGY", "POWER",
}

# Plant-type / unit-qualifier tokens that differ between the two sources
# purely due to formatting convention (e.g. "STPS" vs "TPP" vs nothing).
SUFFIX_WORDS = {
    "TPS", "TPP", "STPS", "STPP", "UMPP", "UMTPP", "NCTPP", "TPS'",
    "EXT", "EXTENSION", "EXP", "PH", "PHASE", "STAGE", "REP", "REPL",
    "ST", "NEW",
}


def tokenize(name: str) -> list[str]:
    s = name.upper()
    s = re.sub(r"[^A-Z0-9\s]", " ", s)
    return [t for t in s.split() if t]


def normalize_full(name: str) -> str:
    """Light normalization: uppercase, strip punctuation, collapse spaces."""
    return " ".join(tokenize(name))


def normalize_core(name: str) -> str:
    """Aggressive normalization: also drop corporate + plant-type suffix
    tokens, to compare the actual plant identity token set."""
    tokens = tokenize(name)
    core = [t for t in tokens if t not in CORPORATE_WORDS and t not in SUFFIX_WORDS]
    return " ".join(core) if core else " ".join(tokens)


def score_pair(cea_name: str, wri_name: str) -> tuple[float, float]:
    """Returns (composite_score, token_jaccard). token_jaccard is surfaced
    separately so near-zero-word-overlap matches (i.e. matches that only
    look alike character-by-character, like YADADRI vs DADRI) can be
    flagged for extra scrutiny even when the composite score looks
    plausible."""
    core_a, core_b = normalize_core(cea_name), normalize_core(wri_name)

    core_ratio = difflib.SequenceMatcher(None, core_a, core_b).ratio()

    tokens_a, tokens_b = set(core_a.split()), set(core_b.split())
    jaccard = (
        len(tokens_a & tokens_b) / len(tokens_a | tokens_b)
        if (tokens_a | tokens_b)
        else 0.0
    )

    return 0.6 * core_ratio + 0.4 * jaccard, jaccard


def classify(score: float, is_exact: bool) -> str:
    if is_exact:
        return "exact"
    if score >= FUZZY_HIGH_THRESHOLD:
        return "fuzzy_high"
    if score >= FUZZY_LOW_THRESHOLD:
        return "fuzzy_low"
    return "none"


def main():
    cea = pd.read_csv(CEA_PATH)
    nodes = pd.read_csv(NODES_PATH)

    all_plants = set(cea["plant_name"].dropna().unique())
    rail_mask = cea["mode_of_transport"].str.contains("RAIL", case=False, na=False)
    cea_names = sorted(cea.loc[rail_mask, "plant_name"].dropna().unique())
    dropped = sorted(all_plants - set(cea_names))
    print(
        f"Rail-only filter: {len(cea_names)}/{len(all_plants)} plants kept, "
        f"{len(dropped)} dropped (never appear with a RAIL-containing "
        f"mode_of_transport):"
    )
    for name in dropped:
        print(f"  - {name}")
    print()

    wri_names = sorted(nodes["name"].dropna().unique())

    rows = []
    for cea_name in cea_names:
        full_a = normalize_full(cea_name)
        scored = [
            (s, j, wri_name)
            for wri_name in wri_names
            for s, j in [score_pair(cea_name, wri_name)]
        ]
        scored.sort(key=lambda x: x[0], reverse=True)

        # A literal exact match (after light normalization) always wins,
        # even if a fuzzy candidate ties or beats it on composite score.
        # Without this, "TALCHER STPS" (which has an exact WRI match of
        # the same name) got outranked by "TALCHER" because both scored
        # 1.0 and "TALCHER" sorted first alphabetically among the ties.
        exact_match = next(
            (w for w in wri_names if normalize_full(w) == full_a), None
        )

        if exact_match is not None:
            best_name, match_type = exact_match, "exact"
            best_score = 1.0
            alt_score, alt_name = next(
                ((s, w) for s, j, w in scored if w != exact_match), (0.0, "")
            )
            tied = False
        else:
            best_score, best_jaccard, best_name = scored[0]
            alt_score, _, alt_name = scored[1] if len(scored) > 1 else (0.0, 0.0, "")
            match_type = classify(best_score, is_exact=False)
            tied = abs(best_score - alt_score) < 0.005 and best_score > 0

        low_word_overlap = (
            match_type != "exact" and scored[0][1] == 0.0
        )

        rows.append(
            {
                "cea_name": cea_name,
                "proposed_wri_name": best_name,
                "match_score": round(best_score, 3),
                "match_type": match_type,
                "tied_with_runner_up": tied,
                "zero_word_overlap_flag": low_word_overlap,
                "runner_up_wri_name": alt_name,
                "runner_up_score": round(alt_score, 3),
                "confirmed_wri_name": best_name if match_type == "exact" else "",
            }
        )

    out = pd.DataFrame(rows)
    out.to_csv(OUT_PATH, index=False)

    counts = out["match_type"].value_counts()
    print("Match type counts:")
    print(counts.to_string())
    print(f"\nWrote {len(out)} rows to {OUT_PATH}")


if __name__ == "__main__":
    main()
