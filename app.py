import os
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from src.document_processing import (
    MAX_FILE_MB,
    MAX_FILES_PER_UPLOAD,
    MAX_PDF_PAGES,
    MAX_SESSION_PAGES,
    DocumentError,
    load_pages,
)
from src.duplicates import duplicate_warnings
from src.export import reviewed_csv
from src.extraction import ExtractionError, configured_provider
from src.validation import CHOICES, COLUMNS, as_text, blank_record, validate_row

TABLE_COLUMNS = (
    "source_file",
    "reviewed",
    *(field for field in COLUMNS if field not in {"source_file", "reviewed"}),
    "_source_id",
)


def replace_rows(rows):
    # Streamlit keeps edits relative to the starting table. Use a new widget key
    # when a button changes that starting table so old edits aren't applied twice.
    st.session_state.rows = rows
    st.session_state.editor_version += 1
    st.rerun()


def receive_uploads(uploads, rows):
    state = st.session_state
    if len(uploads) > MAX_FILES_PER_UPLOAD:
        st.warning(f"Select up to {MAX_FILES_PER_UPLOAD} files at a time.")
        return

    new_rows = []
    for upload in uploads:
        # The uploader ID survives reruns and gives repeat uploads their own drafts.
        upload_id = upload.file_id
        if upload_id not in state.upload_results:
            try:
                pages = load_pages(
                    upload.name, upload.getvalue(), MAX_SESSION_PAGES - len(state.pages)
                )
            except DocumentError as error:
                state.upload_results[upload_id] = str(error)
            else:
                state.upload_results[upload_id] = ""
                for page in pages:
                    source_id = str(len(state.pages) + 1)
                    state.pages[source_id] = page
                    new_rows.append(blank_record(page.label, source_id))
        error_message = state.upload_results[upload_id]
        if error_message:
            st.text(upload.name)
            st.error(error_message)

    if new_rows:
        replace_rows(rows + new_rows)


def apply_draft(rows, row, draft, notice):
    # Keep manual edits and earlier suggestions, including an explicit zero amount.
    for field, value in draft.items():
        current = as_text(row[field]).strip()
        if not current or (field in CHOICES and current == "unknown"):
            row[field] = value
    st.session_state.extraction_notice = notice
    replace_rows(rows)


def show_preview(rows, ai_enabled):
    pages = st.session_state.pages
    if not pages:
        return

    source_id = st.selectbox(
        "Original document or PDF page",
        options=list(pages),
        format_func=lambda key: f"{key}. {pages[key].label}",
    )
    page = pages[source_id]
    row_number = next(
        (i for i, row in enumerate(rows, start=1) if row["_source_id"] == source_id),
        None,
    )
    with st.expander("Compare with original", expanded=True):
        st.text(page.label)
        if row_number is None:
            st.caption("This page has no draft in the table.")
            if st.button("Restore page draft"):
                replace_rows(rows + [blank_record(page.label, source_id)])
        else:
            st.caption(f"Review table row {row_number}")
        st.image(page.image, width="stretch")

    row = rows[row_number - 1] if row_number is not None else None
    is_reviewed = row is not None and row["reviewed"] is True
    if is_reviewed and ai_enabled:
        st.caption("Clear Reviewed in the table to extract into this row again.")
    if st.button("Extract selected page with OpenAI", type="primary", disabled=not ai_enabled or row is None or is_reviewed):
        try:
            with st.spinner("Reading the selected page with OpenAI?"):
                draft = configured_provider().extract(page.image)
        except ExtractionError as error:
            st.error(str(error))
        else:
            apply_draft(rows, row, draft, "Page processed. Check the draft against the original.")


def review_table():
    st.header("Review transactions")
    st.caption(
        "Check the original, correct the draft, then tick Reviewed. Scroll across for all fields. "
        "To delete a row, select it on the left and press Delete or use the table toolbar."
    )
    if st.session_state.extraction_notice:
        st.success(st.session_state.extraction_notice)
        st.session_state.extraction_notice = ""
    initial = pd.DataFrame(st.session_state.rows, columns=TABLE_COLUMNS)
    initial["reviewed"] = initial["reviewed"].astype("boolean")
    for field in TABLE_COLUMNS:
        if field != "reviewed":
            initial[field] = initial[field].astype("string")
    config = {
        field: st.column_config.TextColumn(
            field.replace("_", " ").capitalize(), width="medium"
        )
        for field in TABLE_COLUMNS
        if field not in {*CHOICES, "reviewed", "_source_id"}
    }
    config.update(
        {
            field: st.column_config.SelectboxColumn(
                field.replace("_", " ").capitalize(), options=options
            )
            for field, options in CHOICES.items()
        }
    )
    config["reviewed"] = st.column_config.CheckboxColumn("Reviewed", default=False)
    config["_source_id"] = None
    edited = st.data_editor(
        initial,
        key=f"review_{st.session_state.editor_version}",
        num_rows="dynamic",
        column_config=config,
        disabled=["source_file", "_source_id"],
        hide_index=True,
        width="stretch",
    )
    rows = edited.to_dict("records")
    if st.button("Add manual row"):
        replace_rows(rows + [blank_record()])
    return rows


def show_export(rows):
    checked = [validate_row(row) for row in rows]
    duplicates = duplicate_warnings([record for record, _, _ in checked])
    if any(warnings for _, warnings, _ in checked) or duplicates:
        st.subheader("Rows needing attention")
        if duplicates:
            st.caption(
                "An invoice and a payment screenshot may relate to the same purchase. Review possible matches together."
            )
        for number, (record, warnings, invalid) in enumerate(checked, start=1):
            messages = warnings + duplicates.get(number, [])
            if messages:
                hold = (
                    " • Fix the highlighted formats before export"
                    if record["reviewed"] and invalid
                    else ""
                )
                st.warning(f"Row {number} · {' • '.join(messages)}{hold}")

    ready = sum(record["reviewed"] and not invalid for record, _, invalid in checked)
    st.header("Download CSV")
    st.caption(
        f"{ready} of {len(rows)} rows ready to export. Finish editing the active cell before downloading."
    )
    st.download_button(
        "Download reviewed CSV",
        reviewed_csv(rows),
        file_name="billbook-reviewed.csv",
        mime="text/csv",
        disabled=ready == 0,
        on_click="ignore",
    )


def main():
    st.set_page_config(page_title="BillBook AI", layout="wide")
    load_dotenv(Path(__file__).with_name(".env"))
    ai_enabled = bool(os.environ.get("OPENAI_API_KEY", "").strip())
    state = st.session_state
    for key, value in {
        "rows": [],
        "pages": {},
        "upload_results": {},
        "editor_version": 0,
        "extraction_notice": "",
    }.items():
        state.setdefault(key, value)

    st.title("BillBook AI")
    st.write(
        "Upload bills, invoices, receipts, or payment screenshots. Review the transaction details and download an Excel-ready CSV."
    )
    if ai_enabled:
        st.info("AI extraction is available. Clicking Extract sends the selected page image to OpenAI and may incur API costs. Uploading, previewing and editing stay in this app session.")
    else:
        st.info("Manual mode. Add a row or upload a document and fill in its draft. Documents stay in this app session.")

    source_column, review_column = st.columns([2, 3])
    with source_column:
        st.header("Documents")
        st.caption(
            f"JPG, JPEG, PNG or PDF · {MAX_FILE_MB} MB per file · {MAX_PDF_PAGES} pages per PDF · "
            f"{MAX_SESSION_PAGES} pages per session"
        )
        uploads = st.file_uploader(
            "Upload documents",
            type=["jpg", "jpeg", "png", "pdf"],
            accept_multiple_files=True,
        )
        upload_feedback = st.container()
        preview = st.container()

    with review_column:
        rows = review_table()
        show_export(rows)
    with upload_feedback:
        receive_uploads(uploads, rows)
    with preview:
        show_preview(rows, ai_enabled)


if __name__ == "__main__":
    main()
