"""Validate price-list rows and report the outcome of one catalog lookup."""

import argparse
import csv
import json
import re
from collections.abc import Callable
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any, TextIO

SKU = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
PRICE = re.compile(r"[0-9]+(?:\.[0-9]{1,2})?")


def validate_price_list(
    source: TextIO, lookup: Callable[[tuple[str, ...]], set[str]]
) -> dict[str, Any]:
    """Return row issues and the catalog result for a CSV stream."""
    reader = csv.reader(source, strict=True)
    if next(reader, None) != ["sku", "price"]:
        raise ValueError("CSV header must be sku,price")

    issues = []
    first_lines = {}
    rows_checked = 0
    next_line = 2
    for row in reader:
        line = next_line
        next_line = reader.line_num + 1
        rows_checked += 1
        if len(row) != 2:
            issues.append({"line": line, "code": "invalid_row"})
            continue

        sku, price = (value.strip() for value in row)
        if not SKU.fullmatch(sku):
            issues.append({"line": line, "code": "invalid_sku"})
        elif sku in first_lines:
            issues.append({"line": line, "code": "duplicate_sku", "first_line": first_lines[sku]})
        else:
            first_lines[sku] = line

        if not PRICE.fullmatch(price) or Decimal(price) <= 0:
            issues.append({"line": line, "code": "invalid_price"})

    catalog = {"status": "not_needed", "requested_skus": len(first_lines), "missing_skus": None}
    if first_lines:
        try:
            found = lookup(tuple(first_lines))
        except TimeoutError:
            catalog["status"] = "unavailable"
        else:
            catalog["status"] = "available"
            catalog["missing_skus"] = [sku for sku in first_lines if sku not in found]

    return {"rows_checked": rows_checked, "issues": issues, "catalog": catalog}


def lookup_test_catalog(path: Path, skus: tuple[str, ...], *, simulate_timeout: bool) -> set[str]:
    """Return requested SKUs from a local catalog or simulate a timeout."""
    if simulate_timeout:
        raise TimeoutError("test catalog timed out")

    requested = set(skus)
    with path.open(encoding="utf-8-sig") as catalog:
        return requested.intersection(line.strip() for line in catalog)


def main() -> int:
    """Read a price list and write its JSON report to stdout."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("price_list", type=Path, help="CSV with sku and price columns")
    parser.add_argument("--catalog", type=Path, required=True, help="test catalog with one SKU per line")
    parser.add_argument("--simulate-timeout", action="store_true", help="make the test catalog time out")
    args = parser.parse_args()
    lookup = partial(lookup_test_catalog, args.catalog, simulate_timeout=args.simulate_timeout)

    try:
        with args.price_list.open(encoding="utf-8-sig", newline="") as source:
            report = validate_price_list(source, lookup)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")

    print(json.dumps(report, indent=2))
    catalog = report["catalog"]
    has_findings = report["issues"] or catalog["missing_skus"]
    return 1 if has_findings or catalog["status"] == "unavailable" else 0
