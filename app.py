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
from src.export import export_csv
from src.extraction import ExtractionError, configured_provider
from src.validation import CHOICES, COLUMNS, as_text, blank_record, validate_row

TABLE_COLUMNS = (
    "source_file",
    *(field for field in COLUMNS if field != "source_file"),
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
                    state.page_uploads[source_id] = upload_id
                    new_rows.append(blank_record(page.label, source_id))
        error_message = state.upload_results[upload_id]
        if error_message:
            st.text(upload.name)
            st.error(error_message)

    if new_rows:
        replace_rows(rows + new_rows)


def apply_page_drafts(rows, source_id, drafts):
    # Keep the existing draft and its edits, then add a row for each additional entry.
    page = st.session_state.pages[source_id]
    indices = [index for index, row in enumerate(rows) if row["_source_id"] == source_id]
    if drafts and indices:
        row = rows[indices[0]]
        for field, value in drafts[0].items():
            current = as_text(row[field]).strip()
            if not current or (field in CHOICES and current == "unknown"):
                row[field] = value
        position = indices[-1] + 1
        for draft in drafts[1:]:
            rows.insert(position, blank_record(page.label, source_id) | draft)
            position += 1
    if drafts:
        st.session_state.processed_pages.add(source_id)
    return rows


def extract_pages(rows, source_ids):
    provider = configured_provider()
    completed = 0
    empty_pages = []
    error_message = ""
    for source_id in source_ids:
        if source_id in st.session_state.processed_pages:
            continue
        page = st.session_state.pages[source_id]
        page_rows = [row for row in rows if row["_source_id"] == source_id]
        if not page_rows:
            # The user may have deleted the page's original empty draft.
            rows.append(blank_record(page.label, source_id))
        try:
            with st.spinner(f"Extracting {page.label}..."):
                drafts = provider.extract(page.image)
        except ExtractionError as error:
            error_message = f"Stopped at {page.label}. {error}"
            break
        rows = apply_page_drafts(rows, source_id, drafts)
        if drafts:
            completed += 1
        else:
            empty_pages.append(page.label)
    st.session_state.extraction_notice = (
        f"Extracted transactions from {completed} page(s). Compare every transaction with the original."
        if completed else ""
    )
    if empty_pages:
        error_message += " No transactions detected on " + ", ".join(empty_pages) + ". These pages can be retried."
    st.session_state.extraction_error = error_message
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
    row_numbers = [i for i, row in enumerate(rows, start=1) if row["_source_id"] == source_id]
    row_number = row_numbers[0] if row_numbers else None
    page_rows = [rows[number - 1] for number in row_numbers]
    upload_id = st.session_state.page_uploads[source_id]
    document_pages = [key for key in pages if st.session_state.page_uploads[key] == upload_id]
    if st.session_state.extraction_error:
        st.error(st.session_state.extraction_error)
    if len(document_pages) > 1:
        remaining = sum(key not in st.session_state.processed_pages for key in document_pages)
        st.caption(f"{len(document_pages) - remaining} of {len(document_pages)} pages extracted.")
        if st.button("Extract remaining pages of this PDF", type="primary", disabled=not ai_enabled or remaining == 0):
            extract_pages(rows, document_pages)
    processed = source_id in st.session_state.processed_pages
    if processed:
        st.caption("This page has been extracted. Edit its rows in the table.")
    if st.button("Extract selected page with Groq", type="primary" if len(document_pages) == 1 else "secondary",
                 disabled=not ai_enabled or not page_rows or processed):
        extract_pages(rows, [source_id])

    with st.expander("Compare with original", expanded=True):
        if row_number is None:
            st.caption("The selected page has no draft in the table.")
            if st.button("Restore page draft"):
                replace_rows(rows + [blank_record(page.label, source_id)])
        else:
            st.caption(f"Selected page matches table row(s) {', '.join(map(str, row_numbers))}.")
        with st.container(height=600):
            for key in document_pages:
                st.text(pages[key].label)
                st.image(pages[key].image, width="stretch")


def review_table():
    st.header("Review transactions")
    st.caption(
        "Check the original and correct the draft. Scroll across for all fields. "
        "To delete a row, select it on the left and press Delete or use the table toolbar."
    )
    if st.session_state.extraction_notice:
        st.success(st.session_state.extraction_notice)
        st.session_state.extraction_notice = ""
    initial = pd.DataFrame(st.session_state.rows, columns=TABLE_COLUMNS)
    for field in TABLE_COLUMNS:
        initial[field] = initial[field].astype("string")
    config = {
        field: st.column_config.TextColumn(
            field.replace("_", " ").capitalize(), width="medium"
        )
        for field in TABLE_COLUMNS
        if field not in {*CHOICES, "_source_id"}
    }
    config.update(
        {
            field: st.column_config.SelectboxColumn(
                field.replace("_", " ").capitalize(), options=options
            )
            for field, options in CHOICES.items()
        }
    )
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
                    if invalid
                    else ""
                )
                st.warning(f"Row {number} · {' • '.join(messages)}{hold}")

    ready = sum(not invalid for _, _, invalid in checked)
    st.header("Download CSV")
    st.caption(
        f"{ready} of {len(rows)} rows ready to export. Finish editing the active cell before downloading."
    )
    st.download_button(
        "Download CSV",
        export_csv(rows),
        file_name="billbook.csv",
        mime="text/csv",
        disabled=ready == 0,
        on_click="ignore",
    )


def main():
    st.set_page_config(page_title="BillBook AI", layout="wide")
    load_dotenv(Path(__file__).with_name(".env"))
    ai_enabled = bool(os.environ.get("GROQ_API_KEY", "").strip())
    state = st.session_state
    for key, value in {
        "rows": [],
        "pages": {},
        "upload_results": {},
        "page_uploads": {},
        "processed_pages": set(),
        "extraction_error": "",
        "editor_version": 0,
        "extraction_notice": "",
    }.items():
        state.setdefault(key, value)

    st.title("BillBook AI")
    st.write(
        "Upload bills, invoices, receipts, or payment screenshots. Review the transaction details and download an Excel-ready CSV."
    )
    if ai_enabled:
        st.info("AI extraction is available. Extraction sends page images to Groq and may incur API costs. Review every suggested transaction against the original.")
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
