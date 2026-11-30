"""Normalize spreadsheet values without guessing missing document details."""

import re
from datetime import date
from decimal import Decimal
from math import isnan

DOCUMENT_TYPES = ("unknown", "invoice", "bill", "receipt", "payment screenshot")
CATEGORIES = (
    "unknown",
    "sales",
    "inventory",
    "utilities",
    "rent",
    "travel",
    "food",
    "other",
)
DIRECTIONS = ("unknown", "money in", "money out")
PAYMENT_STATUSES = (
    "unknown",
    "paid",
    "successful",
    "pending",
    "failed",
    "unpaid",
    "refunded",
    "cancelled",
)

CHOICES = {
    "document_type": DOCUMENT_TYPES,
    "category": CATEGORIES,
    "direction": DIRECTIONS,
    "payment_status": PAYMENT_STATUSES,
}
COLUMNS = (
    "document_date",
    "document_type",
    "counterparty",
    "description",
    "category",
    "direction",
    "amount",
    "currency",
    "tax_amount",
    "invoice_number",
    "transaction_reference",
    "payment_status",
    "source_file",
    "reviewed",
    "notes",
)
AMOUNT_PATTERN = re.compile(
    r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,2}(?:,[0-9]{2})*,[0-9]{3})(?:\.[0-9]+)?"
)


def as_text(value):
    # A new cell may be None or pandas' NaN. Leave it empty in the CSV.
    if value is None or (isinstance(value, float) and isnan(value)):
        return ""
    return str(value).strip(" ")


def blank_record(source_file="", source_id=""):
    record = dict.fromkeys(COLUMNS, "")
    record.update(dict.fromkeys(CHOICES, "unknown"))
    record.update(source_file=source_file, reviewed=False, _source_id=source_id)
    return record


def normalize_date(value):
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    return ""


def normalize_amount(value):
    if len(value) > 50 or not AMOUNT_PATTERN.fullmatch(value):
        return ""
    # Keep decimal precision and emit plain digits suitable for a spreadsheet.
    number = Decimal(value.replace(",", ""))
    result = format(number, "f") if number else "0"
    return result.rstrip("0").rstrip(".") if "." in result else result


def validate_row(row):
    """Return the clean row, review warnings, and invalid fields that block export."""
    record = {field: as_text(row.get(field)) for field in COLUMNS}
    # Check the checkbox explicitly. A truthy string (e.g. 'false') is not approval.
    record["reviewed"] = row.get("reviewed") is True
    for field, options in CHOICES.items():
        choice = record[field].strip().casefold()
        record[field] = choice if choice in options else "unknown"

    invalid = []
    for field, normalize, message in (
        ("document_date", normalize_date, "Use a valid date in YYYY-MM-DD format"),
        ("amount", normalize_amount, "Enter an amount like 1250.50"),
        ("tax_amount", normalize_amount, "Enter a tax amount like 225.00"),
        (
            "currency",
            lambda value: value.upper() if re.fullmatch(r"[A-Za-z]{3}", value) else "",
            "Use a three-letter currency code like INR",
        ),
    ):
        original = record[field].strip()
        record[field] = normalize(original)
        if original and not record[field]:
            invalid.append(message)

    warnings = list(invalid)
    if not as_text(row.get("amount")).strip():
        warnings.append("Missing amount")
    if not as_text(row.get("document_date")).strip():
        warnings.append("Date missing or unclear")
    if record["direction"] == "unknown":
        warnings.append("Direction unknown")
    if record["payment_status"] == "unknown":
        warnings.append("Payment status unknown")
    return record, warnings, invalid
