"""Export approved records with Excel-friendly encoding and safe text cells."""

import csv
import io
import unicodedata

from src.validation import COLUMNS, validate_row

TYPED_FIELDS = {"document_date", "amount", "tax_amount", "reviewed"}


def safe_text(value):
    # Excel and other spreadsheets can disregard leading whitespace or controls.
    for character in unicodedata.normalize("NFKC", value):
        if character in "\t\r\n":
            return "'" + value
        if character.isspace() or unicodedata.category(character) in {"Cc", "Cf"}:
            continue
        return "'" + value if character in "=+-@" else value
    return value


def reviewed_csv(rows):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS)
    writer.writeheader()
    for row in rows:
        record, _, invalid = validate_row(row)
        if record["reviewed"] and not invalid:
            writer.writerow(
                {
                    field: value if field in TYPED_FIELDS else safe_text(value)
                    for field, value in record.items()
                }
            )
    return buffer.getvalue().encode("utf-8-sig")
