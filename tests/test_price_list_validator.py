"""Exercise row validation and the test catalog boundary."""

import csv
import json
import subprocess
import sys
import unittest
import zipapp
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from price_list_validator import validate_price_list


class PriceListTests(unittest.TestCase):
    """Check row and catalog results on small independent price lists."""

    def test_batch_and_first_duplicate_line(self):
        """Send each valid SKU once and retain the first duplicate reference."""
        source = StringIO("sku,price\n CUP ,1\nSOAP,1.01\nCUP,2\nCUP,3\n")
        lookup = Mock(return_value={"CUP"})

        report = validate_price_list(source, lookup)

        lookup.assert_called_once_with(("CUP", "SOAP"))
        self.assertEqual(report, {
            "rows_checked": 4,
            "issues": [
                {"line": 4, "code": "duplicate_sku", "first_line": 2},
                {"line": 5, "code": "duplicate_sku", "first_line": 2},
            ],
            "catalog": {"status": "available", "requested_skus": 2, "missing_skus": ["SOAP"]},
        })

    def test_timeout_preserves_row_issues(self):
        """Preserve local validation results when the catalog times out."""
        source = StringIO("sku,price\nBAG,0.00\nBAG,4.50\n")
        lookup = Mock(side_effect=TimeoutError)

        report = validate_price_list(source, lookup)

        lookup.assert_called_once_with(("BAG",))
        self.assertEqual(report, {
            "rows_checked": 2,
            "issues": [
                {"line": 2, "code": "invalid_price"},
                {"line": 3, "code": "duplicate_sku", "first_line": 2},
            ],
            "catalog": {"status": "unavailable", "requested_skus": 1, "missing_skus": None},
        })

    def test_physical_lines_and_price_boundaries(self):
        """Report record starts across quoted newlines and reject invalid price forms."""
        source = StringIO('sku,price\n"bad\nsku",NaN\nONE,0.01\nTWO,-1\nTHREE,1.001\nFOUR,1e2\nFIVE\n')
        lookup = Mock(return_value={"ONE", "TWO", "THREE", "FOUR"})

        report = validate_price_list(source, lookup)

        lookup.assert_called_once_with(("ONE", "TWO", "THREE", "FOUR"))
        self.assertEqual(report["issues"], [
            {"line": 2, "code": "invalid_sku"},
            {"line": 2, "code": "invalid_price"},
            {"line": 5, "code": "invalid_price"},
            {"line": 6, "code": "invalid_price"},
            {"line": 7, "code": "invalid_price"},
            {"line": 8, "code": "invalid_row"},
        ])
        self.assertEqual(report["catalog"]["missing_skus"], [])

    def test_no_valid_skus_skips_the_catalog(self):
        """Skip the lookup when a complete CSV contains no valid SKU."""
        lookup = Mock()

        report = validate_price_list(StringIO("sku,price\n"), lookup)

        lookup.assert_not_called()
        self.assertEqual(report, {
            "rows_checked": 0,
            "issues": [],
            "catalog": {"status": "not_needed", "requested_skus": 0, "missing_skus": None},
        })

    def test_unreadable_csv_skips_the_catalog(self):
        """Reject wrong headers and malformed quoting before catalog lookup."""
        lookup = Mock()

        with self.assertRaisesRegex(ValueError, "CSV header"):
            validate_price_list(StringIO("code,price\nITEM,1\n"), lookup)
        with self.assertRaises(csv.Error):
            validate_price_list(StringIO('sku,price\nITEM,1\n"unclosed,2\n'), lookup)

        lookup.assert_not_called()

    def test_archive_exits_with_an_incomplete_report_status(self):
        """Return the incomplete status from the built command after a timeout."""
        project = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as workdir:
            archive = Path(workdir) / "price-list-validator.pyz"
            zipapp.create_archive(project / "src", archive)
            result = subprocess.run(
                [sys.executable, archive, project / "examples/price-list.csv",
                 "--catalog", project / "examples/catalog.txt", "--simulate-timeout"],
                cwd=workdir,
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(json.loads(result.stdout)["catalog"]["status"], "unavailable")
