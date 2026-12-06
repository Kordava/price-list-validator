# Price List Validator

This CLI helps catalog operators review a supplier price list. It reports row
errors and checks all distinct SKUs against a test catalog in one batch.
The examples use synthetic data and a local catalog simulator.

```csv
sku,price
MUG-01,12.50
MUG-01,13.50
```

When the catalog times out, the JSON report still identifies line 3 as a
duplicate of line 2 and sets `catalog.status` to `unavailable`.
[Run and verify the demo](#run-and-verify-the-demo).

## Run and verify the demo

Use a POSIX shell with `mktemp` and `diff`, and put CPython 3.12.x on `PATH`.
The demo and tests were verified with CPython 3.12.3. From the repository root,
build and install the command as a self-contained executable in a temporary
directory. The build uses the Python standard library.

```sh
project_dir=$PWD
demo_dir=$(mktemp -d)
mkdir "$demo_dir/bin"
python3.12 -B -m zipapp src \
  -p '/usr/bin/env python3.12' -o "$demo_dir/bin/price-list-validator"

status=0
(
  cd "$demo_dir" && ./bin/price-list-validator \
    "$project_dir/examples/price-list.csv" \
    --catalog "$project_dir/examples/catalog.txt" --simulate-timeout
) > "$demo_dir/report.json" || status=$?
test "$status" -eq 1
cat "$demo_dir/report.json"
diff -u examples/expected-timeout.json "$demo_dir/report.json"
```

The comparison exits successfully with no differences. The full demo reports
the duplicate on line 3 and the zero price on line 4. Remove
`--simulate-timeout` to see `available` and `missing_skus: ["TEA-03"]`, with the
same row issues. Run the full test suite from the repository root.

```sh
PYTHONPATH=src python3.12 -B -m unittest discover -s tests -v
```

## Input and report

- Use a UTF-8 CSV with a `sku,price` header and two fields per record. The
  command trims each field. SKUs are case-sensitive and use ASCII letters,
  digits, `.`, `_` or `-`, starting with a letter or digit. Prices must be
  greater than zero and use digits with an optional decimal point followed by
  one or two digits.
- The catalog fixture has one SKU per line. Catalog checks include valid SKUs
  from rows with price issues. The report uses the physical line where each
  record begins, including when a quoted field spans lines.
- Exit code `0` means all checks passed, `1` means the JSON report has issues
  or a catalog timeout, and `2` means a usage or input error reported on stderr.

## Why the report survives a timeout

If the catalog exception reaches the command before the report is written,
the operator loses the row findings for that run. The [validator](src/price_list_validator.py)
finishes reading the CSV once, keeps the first line for each distinct SKU, and
converts a timeout at the batch lookup into a catalog status. The
[regression test](tests/test_price_list_validator.py#L37) verifies the batch call
and the row findings after a timeout.
