"""Replay a one-role repair and record the product roster admission boundary."""
import argparse
import json
from pathlib import Path
import platform

import scipy
from pydantic import ValidationError

from examples.benchmark_named_repair import measure, peak_rss_bytes


SIZES = ((20, 1, 7), (60, 3, 28), (80, 4, 28), (100, 4, 28))


def assess(people, sites, days):
    try:
        return measure(people, sites, days)
    except ValidationError as error:
        issues = error.errors(include_input=False, include_url=False)
        if len(issues) != 1 or issues[0]["loc"] != ("workers",) or issues[0]["type"] != "too_long":
            raise
        return {"employees": people, "sites": sites, "days": days,
                "status": "rejected_before_solve", "worker_limit": issues[0]["ctx"]["max_length"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    results = [assess(*size) for size in SIZES]
    evidence = {"environment": {"platform": platform.platform(), "python": platform.python_version(),
                                "scipy": scipy.__version__},
                "peak_process_rss_bytes": peak_rss_bytes(), "results": results}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
