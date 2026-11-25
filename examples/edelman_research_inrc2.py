"""Compare local exact solvers on the disclosed one-week restricted INRC-II adaptation."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import timedelta
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from examples.edelman_research_adaptive import Case, Cell, HOUR, START, Worker, case_receipt, fingerprint, summarize

SOURCE = "https://mobiz.vives.be/inrc2/wp-content/uploads/2014/08/testdatasets_json.zip"
SOURCE_SHA256 = "8be422f6612fa20b894ca43ee1fcb1a7f3f4f911b17eaa9d27145a200ea38b70"
FAMILIES = ("n005w4", "n012w8", "n021w4")
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def cases(source: Path):
    """Map H1/H2/H4 to artificial timed cells with a shared simulated linear pay objective."""
    if hashlib.sha256(source.read_bytes()).hexdigest() != SOURCE_SHA256:
        raise ValueError(f"Dataset archive hash mismatch. Retrieve by organizer URL: {SOURCE}")
    with ZipFile(source) as archive:
        for family in FAMILIES:
            scenario = json.loads(archive.read(f"{family}/Sc-{family}.json"))
            shift_offsets = {item["id"]: index for index, item in enumerate(scenario["shiftTypes"])}
            known_skills = set(scenario["skills"])
            workers = {}
            for index, nurse in enumerate(scenario["nurses"]):
                # Replace distributed benchmark labels with stable synthetic worker IDs.
                name = f"n{index:03d}"
                skills = set(nurse["skills"])
                if not skills or skills - known_skills:
                    raise ValueError(f"{family} has a nurse with an unrecognized or empty skill list.")
                workers[name] = Worker(1700 + 25 * index, frozenset(("hospital", skill) for skill in skills), 1, 7)

            for number in range(10):
                name = f"{family}/WD-{family}-{number}.json"
                data = json.loads(archive.read(name))
                if data["scenario"] != scenario["id"]:
                    raise ValueError(f"Unexpected scenario ID for {name}.")
                cells = {}
                for row in data["requirements"]:
                    if row["skill"] not in known_skills:
                        raise ValueError(f"Unexpected skill for {name}.")
                    for offset, day in enumerate(DAYS):
                        start = START + timedelta(days=offset) + shift_offsets[row["shiftType"]] * HOUR
                        cell = Cell(start, "hospital", row["skill"])
                        minimum = row[f"requirementOn{day}"]["minimum"]
                        if cell in cells or type(minimum) is not int or minimum < 0:
                            raise ValueError(f"Invalid or duplicate coverage requirement in {name}.")
                        cells[cell] = minimum
                times = {row.start for row in cells}
                available = frozenset((worker, "hospital", start) for worker in workers for start in times)
                yield Case(name, cells, workers, available)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    results = []
    with (args.out / "inrc2-cases.jsonl").open("w", encoding="utf-8") as ledger:
        for case in cases(args.archive):
            receipt = case_receipt(case, compare_policy=("wage",), include_greedy=False)
            results.append(receipt)
            ledger.write(json.dumps(receipt) + "\n")
            ledger.flush()
    summary = {
        "source_url": SOURCE, "source_sha256": SOURCE_SHA256, "case_count": len(results),
        "environment": fingerprint(),
        "restricted_constraints": ["H1", "H2", "H4"],
        "objective": "Minimum synthetic wages under exact original minimum coverage",
        "solver_summary": summarize(results),
        "objective_and_status_agreement": dict(Counter(str(row["independent_comparisons"]["wage"]) for row in results)),
        "by_family": {family: summarize([row for row in results if row["id"].split("/")[0] == family])
                      for family in FAMILIES},
    }
    report = json.dumps(summary, indent=2)
    (args.out / "inrc2-summary.json").write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
