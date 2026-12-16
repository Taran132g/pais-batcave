#!/usr/bin/env python3
"""Build oracle/cave/strength_standards.json from an OpenPowerlifting CSV (openpowerlifting.org, public domain).

For each sex and 5 kg bodyweight band: percentiles 1-99 of every raw (unequipped) lifter's best squat, bench
and deadlift at that bodyweight — once across all ages ("all") and once per OpenPowerlifting age class
("20-23", "24-34", ...). Lifters, not meets: each person counts once per band, at their best.

    python3 tools/build_strength_standards.py openpowerlifting-YYYY-MM-DD.csv
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "oracle/cave/strength_standards.json"
LIFTS = {"squat": "Best3SquatKg", "bench": "Best3BenchKg", "deadlift": "Best3DeadliftKg"}
BAND_KG = 5
MIN_BW, MAX_BW = 45, 145      # bands outside this range are too thin to be meaningful
MIN_LIFTERS = {"all": 200}    # per-age-class bands are thinner, so they need fewer lifters
MIN_LIFTERS_AGE = 80


def band(bw: float) -> int:
    return int(bw // BAND_KG * BAND_KG)


def percentiles(values: list[float]) -> list[float]:
    v = sorted(values)
    return [round(v[min(len(v) - 1, int(len(v) * p / 100))], 1) for p in range(1, 100)]


def main(path: str) -> None:
    best = defaultdict(float)   # (sex, age class, band, lift, name) -> best kg
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            if row["Equipment"] != "Raw" or row["Sex"] not in ("M", "F") or not row["BodyweightKg"]:
                continue
            bw = float(row["BodyweightKg"])
            if not MIN_BW <= bw < MAX_BW:
                continue
            ages = ["all"] + ([row["AgeClass"]] if row["AgeClass"] else [])
            for lift, col in LIFTS.items():
                kg = float(row[col] or 0)
                if kg <= 0:  # negative = failed attempt
                    continue
                for age in ages:
                    key = (row["Sex"], age, band(bw), lift, row["Name"])
                    best[key] = max(best[key], kg)
    groups = defaultdict(list)
    for (sex, age, b, lift, _), kg in best.items():
        groups[(sex, lift, age, b)].append(kg)
    out = {"source": f"OpenPowerlifting ({Path(path).stem}), raw lifters, best lift per lifter per {BAND_KG} kg band",
           "band_kg": BAND_KG, "data": {}}
    for (sex, lift, age, b), vals in sorted(groups.items()):
        if len(vals) >= MIN_LIFTERS.get(age, MIN_LIFTERS_AGE):
            out["data"].setdefault(sex, {}).setdefault(lift, {}).setdefault(age, {})[str(b)] = {"n": len(vals), "p": percentiles(vals)}
    OUT.write_text(json.dumps(out, separators=(",", ":")))
    count = sum(len(a) for s in out["data"].values() for lift in s.values() for a in lift.values())
    print(f"{OUT}: {OUT.stat().st_size // 1024} KB, {count} bands")


if __name__ == "__main__":
    main(sys.argv[1])
