#!/usr/bin/env python3
"""Summarise reports/junit.xml -> reports/test_summary.json (consumed by the gate report)."""

from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET  # noqa: S405 - parsing our own pytest output
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    junit = ROOT / "reports" / "junit.xml"
    if not junit.exists():
        print("no junit.xml")
        return 1
    root = ET.parse(junit).getroot()  # noqa: S314
    suites = [root] if root.tag == "testsuite" else list(root)
    tot = {k: sum(int(s.get(k, 0)) for s in suites) for k in ("tests", "failures", "errors", "skipped")}
    failed = []
    for case in root.iter("testcase"):
        if case.find("failure") is not None or case.find("error") is not None:
            failed.append(f"{case.get('classname')}::{case.get('name')}")
    summary = {"generated_at": datetime.now(UTC).isoformat(), **tot, "failed": tot["failures"] + tot["errors"],
               "failed_tests": failed}
    (ROOT / "reports" / "test_summary.json").write_text(json.dumps(summary, indent=2))
    print(f"tests={tot['tests']} failures={tot['failures']} errors={tot['errors']} skipped={tot['skipped']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
