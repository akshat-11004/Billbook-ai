"""Flag potential matches without changing the user's records."""

from collections import defaultdict


def duplicate_warnings(records):
    references = defaultdict(list)
    details = defaultdict(list)
    for number, row in enumerate(records, start=1):
        reference = row["transaction_reference"].strip().casefold()
        # A placeholder is not a reference. Preserve punctuation and leading zeroes.
        if reference in {"unknown", "n/a", "na", "-"}:
            reference = ""
        if reference:
            references[reference].append(number)
        counterparty = " ".join(row["counterparty"].casefold().split())
        if (
            row["document_date"]
            and row["amount"]
            and counterparty not in {"", "unknown", "n/a", "-"}
        ):
            key = (row["document_date"], row["amount"], counterparty)
            details[key].append((number, reference, row["currency"]))

    warnings = defaultdict(list)
    for group in references.values():
        for number in group:
            others = [str(other) for other in group if other != number]
            if others:
                warnings[number].append(
                    f"Matching transaction reference in row(s) {', '.join(others)}"
                )
    for group in details.values():
        for number, reference, currency in group:
            others = [
                str(other)
                for other, other_ref, other_currency in group
                if other != number
                and (not reference or not other_ref)
                and (not currency or not other_currency or currency == other_currency)
            ]
            if others:
                warnings[number].append(
                    f"Possible match by date, amount and counterparty in row(s) {', '.join(others)}"
                )
    return dict(warnings)
