# BillBook AI

BillBook AI turns bills, invoices, receipts, and payment screenshots into a transaction spreadsheet. Upload documents, compare each draft with its source, review the details, and download a CSV for Excel. You can enter values manually or ask Groq to draft values from a selected page.

## Install and run on Windows

Install [Python 3.13](https://www.python.org/downloads/) and select **Add python.exe to PATH** in the installer. Open PowerShell in the folder containing `app.py` and run:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-cache-dir -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open [http://127.0.0.1:8501](http://127.0.0.1:8501) if the browser does not open automatically. The commands call the virtual environment directly, so PowerShell activation is optional. Press `Ctrl+C` in PowerShell to stop the server.

### Manual mode

Use **Add manual row** for a transaction without a source document, or upload a document and type into its draft. This workflow remains available without an API key.

### Optional Groq setup

1. Follow the [Groq developer quickstart](https://console.groq.com/docs/quickstart) to set up an API project and [create a project API key](https://console.groq.com/keys). Use a free-tier account and check that the vision model is available to your project. Groq applies rate limits and availability can vary by account.
2. With Streamlit stopped, run the following commands. If `.env` already exists, open it directly and skip the copy.

   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```

3. Set `GROQ_API_KEY` in `.env` locally. An existing PowerShell environment variable takes priority. Keep the key private. `.env` is ignored by Git. Existing OpenAI keys cannot be used as Groq keys.
4. Restart Streamlit. The Groq extraction button appears below the page preview. It runs only when you click its button. The default `GROQ_MODEL` is `qwen/qwen3.8-27b`, a vision model. Groq free-tier access and rate limits depend on the account. Paid plans may incur charges. [Model documentation](https://console.groq.com/docs/vision)

## Review and export

1. Upload JPG, JPEG, PNG, or PDF files. Each accepted image or PDF page starts with a separate draft. Statement pages can produce multiple transaction rows. The preview selector and table identify PDF pages by filename and page number. Scroll inside **Compare with original** to see all pages in the selected PDF.
2. Choose a source under **Original document or PDF page**. With an API key, **Extract selected page with Groq** extracts the selected page. For a multi-page PDF, **Extract remaining pages of this PDF** processes its unprocessed pages in order. Each detected transaction gets a row. Each page is extracted once per session to avoid duplicating rows. Correct extracted fields in the table. For manual entry, type directly in the draft.
3. Compare the draft with the preview. Enter dates as `YYYY-MM-DD`, currency as a three-letter code such as `INR`, and amounts like `1250.50` or `1,25,000.50`. Leave unclear values blank or unknown. A bill alone is not proof of payment. Verify category and direction from your business's perspective.
4. Check each row against the original. To add a row without a source, use **Add manual row**. To remove one, select it using the table's left edge and press `Delete` or use the table toolbar. A deleted document draft can be restored from its preview. On a small screen, scroll the table sideways to reach every field.
5. Check **Rows needing attention**. Matching transaction references trigger a warning. When at least one row lacks a reference, matching date, amount, and counterparty can trigger a possible-match warning. Known different currencies suppress that fallback. An invoice and a payment screenshot may describe the same purchase. Decide which rows to keep and review.
6. Select **Download CSV**. The file includes rows with valid formats. Uncertain values can remain blank or unknown after review. The app exports plain decimal amounts, ISO dates, and UTF-8 with BOM. It prefixes formula-like text with an apostrophe. To preserve leading zeros in invoice and transaction references, use Excel's **Data > From Text/CSV** import and set those columns to Text.

## Privacy and limits

- Limits are 10 MB per file, 10 files per upload selection, 24 pages per PDF, 24 pages per session, and 30 megapixels per source image. Previews are converted in memory to JPEGs with a longest edge of at most 2,400 pixels.
- Documents, previews, and drafts live in the Streamlit session. Download your records before closing the session or stopping the app.
- Clicking **Extract selected page with Groq** sends that page image to Groq. Groq's API data controls and retention terms still apply, and API use may incur costs. [Groq data controls](https://console.groq.com/docs/your-data) · [API pricing](https://groq.com/pricing/)
- Statement extraction produces one row per detected transaction. Groq can miss or misread entries, particularly on dense pages, and transactions spanning pages may need manual correction. Compare every statement entry with the original. If extraction stops or no transactions are detected on a page, completed pages are kept and you can retry the remaining pages. Use duplicate warnings as prompts to review the documents together. The app performs no accounting or tax calculations.

## Testing and troubleshooting

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The tests cover document rendering, missing and invalid values, duplicate warnings, CSV safety, and manual mode. The extraction tests use a mocked SDK response.

For a browser test, add a manual row, enter a date and amount, and download the CSV. Upload a PNG and a PDF and switch between their previews.

- If `python` is missing or opens the Microsoft Store, install Python, reopen PowerShell, and check `python --version`.
- If installation fails, check that PowerShell is in the folder containing `requirements.txt` and that you are using the virtual environment's Python. If port 8501 is busy, append `--server.port 8502` to the launch command.
- If the app shows an access or quota error, verify your local key, API project, model access, and billing. Restart after changing `.env`. Manual editing is available during API errors.
- If a PDF is locked or too long, export the relevant pages as an unlocked smaller PDF or as images. For blurry or oversized images, crop to the document and re-upload a readable copy.

## How the code fits together

| File | Role |
| --- | --- |
| `app.py` | Streamlit uploads, source preview, review table, and download |
| `src/document_processing.py` | File validation and in-memory image and PDF rendering with Pillow and PDFium |
| `src/extraction.py` | Small provider interface, extraction instructions, and Groq SDK adapter |
| `src/validation.py` | Shared field definitions, date and decimal normalization, and review warnings |
| `src/duplicates.py` | Matching references and possible-duplicate checks |
| `src/export.py` | CSV generation and spreadsheet formula protection |
| `tests/` | Offline tests for the workflow and modules |
| `.env.example`, `.gitignore`, `.streamlit/config.toml`, `requirements.txt` | Local setup, private-file exclusions, server defaults, and compatible Python dependencies |

Future improvements could include Gujarati and Hindi support, optional local OCR, batch extraction, multi-page invoice grouping, and accounting software integrations.
