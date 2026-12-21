"""Report and enforce separate Python line and branch gates and critical-module coverage."""

import json
import sys
from pathlib import Path

import coverage

ROOT = Path(__file__).resolve().parents[1]
FLOOR = 90
CRITICAL = 95
TARGETS = ("domain/engine.py", "store/repo.py", "store/visitors.py", "service/visitors.py", "api/session.py")


def main() -> int:
    trace = coverage.Coverage(data_file=str(ROOT / ".coverage"), config_file=str(ROOT / "backend/pyproject.toml"))
    trace.load()
    scratch = ROOT / ".tmp"
    scratch.mkdir(exist_ok=True)
    output = scratch / "coverage-details.json"
    trace.json_report(outfile=str(output))
    report = json.loads(output.read_text(encoding="utf-8"))
    totals = report["totals"]
    values = [("python statements/lines", totals["percent_statements_covered"], FLOOR),
              ("python branches", totals["percent_branches_covered"], FLOOR)]
    for path in TARGETS:
        matching = [entry["summary"] for name, entry in report["files"].items() if name.replace("\\", "/").endswith(path)]
        [result] = matching
        values.append((f"{path} lines", result["percent_statements_covered"], CRITICAL))
        values.append((f"{path} branches", result["percent_branches_covered"], CRITICAL))
    for label, value, limit in values:
        sys.stdout.write(f"{'PASS' if value >= limit else 'FAIL'} {label}: {value:.2f}% (gate {limit}%)\n")
    return int(any(value < limit for _, value, limit in values))


if __name__ == "__main__":
    sys.exit(main())
