import csv
import io

import pytest

from src.duplicates import duplicate_warnings
from src.export import reviewed_csv
from src.validation import COLUMNS, blank_record, validate_row


def test_missing_fields_stay_missing():
    record, warnings, invalid = validate_row({"amount": None, "direction": "maybe"})
    assert record["amount"] == record["tax_amount"] == record["currency"] == ""
    assert record["direction"] == record["payment_status"] == "unknown"
    assert set(warnings) == {
        "Missing amount",
        "Date missing or unclear",
        "Direction unknown",
        "Payment status unknown",
    }
    assert invalid == []


@pytest.mark.parametrize("amount", ["1,2,3", "1e10", "NaN", "Infinity", "=3+4", "₹100"])
def test_invalid_values_are_blank_and_reported(amount):
    record, warnings, invalid = validate_row(
        {"document_date": "2026-02-30", "amount": amount, "currency": "₹"}
    )
    assert record["document_date"] == record["amount"] == record["currency"] == ""
    assert len(invalid) == 3
    assert set(invalid) <= set(warnings)


def test_duplicates_prefer_reference_and_check_fallback():
    base = blank_record() | {
        "document_date": "2026-11-25",
        "amount": "1,00,000.00",
        "counterparty": " Example Shop ",
        "currency": "inr",
    }
    inputs = [
        base
        | {"transaction_reference": "00ABC", "document_type": "payment screenshot"},
        base | {"transaction_reference": "00abc", "amount": "999"},
        base | {"transaction_reference": "00XYZ"},
        base
        | {
            "document_type": "invoice",
            "amount": "100000",
            "counterparty": "example   shop",
        },
        base | {"currency": "USD"},
    ]
    warnings = duplicate_warnings([validate_row(row)[0] for row in inputs])
    assert warnings[1] == [
        "Matching transaction reference in row(s) 2",
        "Possible match by date, amount and counterparty in row(s) 4",
    ]
    assert warnings[2] == ["Matching transaction reference in row(s) 1"]
    assert warnings[4] == [
        "Possible match by date, amount and counterparty in row(s) 1, 3"
    ]
    assert 5 not in warnings


def test_export_approved_rows_with_bom_and_safe_text():
    row = blank_record("@report.png") | {
        "document_date": "2026-11-25",
        "counterparty": "કિરાણા",
        "description": "  =1+2",
        "amount": "-1,25,000.2500",
        "tax_amount": "+0.00",
        "currency": "inr",
        "invoice_number": "+00123",
        "transaction_reference": "000123",
        "notes": "\t-1+3",
        "reviewed": True,
    }
    output = reviewed_csv(
        [
            row,
            row | {"reviewed": False},
            row | {"amount": "@bad"},
            row | {"reviewed": "false"},
        ]
    )
    assert output.startswith(b"\xef\xbb\xbf")
    reader = csv.DictReader(io.StringIO(output.decode("utf-8-sig")))
    assert reader.fieldnames == list(COLUMNS)
    (exported,) = reader
    assert exported["source_file"] == "'@report.png"
    assert exported["description"] == "'=1+2"
    assert exported["invoice_number"] == "'+00123"
    assert exported["notes"] == "'\t-1+3"
    assert exported["transaction_reference"] == "000123"
    assert exported["counterparty"] == "કિરાણા"
    assert exported["amount"] == "-125000.25"
    assert exported["tax_amount"] == "0"
    assert exported["currency"] == "INR"
    assert exported["document_date"] == "2026-11-25"


@pytest.mark.parametrize(
    "text", ["-text", "\n=1", "\ufeff@SUM(A1)", "　＋5", "\ranything"]
)
def test_formula_prefixes_in_text_are_escaped(text):
    export = reviewed_csv([{"notes": text, "reviewed": True}]).decode("utf-8-sig")
    assert next(csv.DictReader(io.StringIO(export)))["notes"] == "'" + text
