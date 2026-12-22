"""Summarise the user study: python score_study.py results.csv (see README.md)."""

import csv
import sys
from statistics import mean, median, stdev

KEY = dict(zip([f"q{n}" for n in range(1, 9)], "BCABCABA"))
CONFIDENCE = ["c1", "c2", "c3"]
SUS = [f"s{n}" for n in range(1, 11)]
TASKS = [f"t{n}" for n in range(1, 6)]
FIELDS = (["id", "age_group", "health_background"] + [f"{q}_pre" for q in KEY] + [f"{c}_pre" for c in CONFIDENCE]
          + [part for task in TASKS for part in (task, f"{task}_seconds")] + ["decision"]
          + [f"{q}_post" for q in KEY] + [f"{c}_post" for c in CONFIDENCE] + SUS)


def number(row, field, low, high):
    """The value, or None when skipped. Anything outside the scale stops the script."""
    text = row[field].strip()
    if not text:
        return None
    if not text.isdigit() or not low <= int(text) <= high:
        sys.exit(f"{row['id']}: {field} is '{text}', expected {low} to {high}")
    return int(text)


def quiz(row, when):
    for q in KEY:
        if row[f"{q}_{when}"].strip().upper() not in ("", "A", "B", "C", "D"):
            sys.exit(f"{row['id']}: {q}_{when} must be A, B, C, D or empty")
    return sum(row[f"{q}_{when}"].strip().upper() == answer for q, answer in KEY.items())


def ratings(row, fields):
    values = [number(row, field, 1, 5) for field in fields]
    return None if None in values else values


def sus(row):
    """Odd items score rating - 1, even items 5 - rating; the sum times 2.5 gives 0 to 100."""
    values = ratings(row, SUS)
    return values and 2.5 * sum(v - 1 if i % 2 == 0 else 5 - v for i, v in enumerate(values))


def describe(name, values):
    if not values:
        return print(f"{name}: no complete answers")
    spread = f", SD {stdev(values):.1f}" if len(values) > 1 else ""
    print(f"{name}: mean {mean(values):.1f}{spread}, median {median(values):.1f}, range {min(values):g}-{max(values):g} (n={len(values)})")


def before_after(name, pairs):
    describe(f"{name} before", [a for a, _ in pairs])
    describe(f"{name} after", [b for _, b in pairs])
    print(f"  improved {sum(b > a for a, b in pairs)}, same {sum(b == a for a, b in pairs)}, worse {sum(b < a for a, b in pairs)}")


def main(path):
    with open(path, encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        missing = [field for field in FIELDS if field not in (reader.fieldnames or [])]
        if missing:
            sys.exit(f"Missing columns: {', '.join(missing)}")
        rows = [row for row in reader if (row["id"] or "").strip()]
    if not rows:
        sys.exit("No participants in the file")
    print(f"Participants: {len(rows)}\n")

    before_after("Quiz (out of 8)", [(quiz(row, "pre"), quiz(row, "post")) for row in rows])
    for q, answer in KEY.items():
        right = [sum(row[f"{q}_{when}"].strip().upper() == answer for row in rows) for when in ("pre", "post")]
        print(f"  {q.upper()}: {right[0]} correct before, {right[1]} after")

    print()
    rated = [(ratings(row, [f"{c}_pre" for c in CONFIDENCE]), ratings(row, [f"{c}_post" for c in CONFIDENCE])) for row in rows]
    before_after("Confidence (1 to 5)", [(mean(a), mean(b)) for a, b in rated if a and b])

    print()
    for task in TASKS:
        marks = [mark for row in rows if (mark := number(row, task, 0, 2)) is not None]
        times = [t for row in rows if (t := number(row, f"{task}_seconds", 0, 7200)) is not None]
        print(f"Task {task[1]}: alone {marks.count(2)}, with a hint {marks.count(1)}, not completed {marks.count(0)} (n={len(marks)})"
              + (f"; median {median(times):g} s" if times else ""))
    decisions = [mark for row in rows if (mark := number(row, "decision", 0, 2)) is not None]
    print(f"First step: with a linked reason {decisions.count(2)}, no linked reason {decisions.count(1)}, none or unsafe {decisions.count(0)} (n={len(decisions)})")

    print()
    describe("SUS (0 to 100)", [score for row in rows if (score := sus(row)) is not None])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python score_study.py results.csv")
    main(sys.argv[1])
