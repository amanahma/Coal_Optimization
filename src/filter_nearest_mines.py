"""
Filters the full plant-mine distance matrix (116,127 pairs) down to each
plant's N nearest mines. This is what makes the transportation LP
tractable and realistic — a plant should only be a candidate to source
from mines it could plausibly use, not from every mine in the country.

WHY THIS MATTERS
-----------------
The unfiltered matrix has 253 plants x 459 mines = 116,127 decision
variables. Most of those pairs are irrelevant (25% of pairs are
1000-1500 km apart). Real coal linkages cluster near a plant, not
nationally. Restricting to the nearest N mines per plant:
  - cuts variables by >90%, making the LP fast and easy to interpret
  - mirrors how real coal-supply linkages actually work
  - avoids nonsense solutions where a plant is "assigned" a mine 1,800 km away

INPUT
-----
plant_mine_distances.csv (from build_distance_matrix.py)

OUTPUT
------
plant_mine_distances_filtered.csv — same columns, but only the
nearest N mines per plant, plus a rank column (1 = closest)

HOW TO RUN
----------
    python filter_nearest_mines.py --input plant_mine_distances.csv \
        --n 12 --out plant_mine_distances_filtered.csv

Requires: pip install pandas
"""

import argparse

import pandas as pd


def filter_nearest(df: pd.DataFrame, n: int, distance_col: str) -> pd.DataFrame:
    df = df.copy()
    df["rank"] = df.groupby("plant_id")[distance_col].rank(method="first")
    filtered = df[df["rank"] <= n].sort_values(["plant_id", "rank"])
    return filtered


def main():
    parser = argparse.ArgumentParser(description="Filter to nearest-N mines per plant")
    parser.add_argument("--input", default="plant_mine_distances.csv")
    parser.add_argument("--n", type=int, default=12,
                         help="how many nearest mines to keep per plant (default 12)")
    parser.add_argument("--distance-col", default="approx_rail_km",
                         choices=["approx_rail_km", "straight_line_km"])
    parser.add_argument("--out", default="plant_mine_distances_filtered.csv")
    args = parser.parse_args()

    df = pd.read_csv(args.input)
    n_plants = df["plant_id"].nunique()
    n_mines = df["mine_id"].nunique()
    print(f"Loaded {len(df)} pairs across {n_plants} plants and {n_mines} mines.")

    filtered = filter_nearest(df, args.n, args.distance_col)
    filtered.to_csv(args.out, index=False)

    print(f"Filtered to nearest {args.n} mines per plant: {len(filtered)} pairs "
          f"({len(filtered) / len(df):.1%} of original).")
    print(f"Saved to {args.out}")

    print("\nSanity check — how many DISTINCT mines are actually used now?")
    print(f"  {filtered['mine_id'].nunique()} of {n_mines} mines appear in at least "
          f"one plant's nearest-{args.n} list.")
    print("  (mines with 0 appearances are too remote from every plant to ever be "
          "selected by the LP — that's expected and fine)")

    print("\nSanity check — plants whose nearest-N mines are ALL still far away "
          "(median distance > 500km, likely coastal/import plants):")
    medians = filtered.groupby("plant_name")[args.distance_col].median()
    far_plants = medians[medians > 500].sort_values(ascending=False)
    if len(far_plants):
        for name, dist in far_plants.head(15).items():
            print(f"  - {name}: median {dist:.0f} km — consider excluding or "
                  f"modeling as import/RAIL-SEA")
    else:
        print("  none — all plants have reasonably close options")


if __name__ == "__main__":
    main()
