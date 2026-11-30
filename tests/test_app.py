import io
from pathlib import Path
from unittest.mock import Mock

from PIL import Image
from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_manual_mode_reaches_reviewed_csv_without_api_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *_: False)
    app = AppTest.from_file(str(APP_PATH), default_timeout=15).run()
    assert not app.exception
    assert "Manual mode" in app.info[0].value
    assert app.get("download_button")[0].proto.disabled

    app.button[0].click().run()
    assert not app.exception
    assert len(app.dataframe[0].value) == 1

    # AppTest cannot type into the grid. Feed the same edit mapping as the browser.
    app.session_state["review_1"] = {
        "edited_rows": {
            0: {"amount": "1250.50", "document_date": "2026-11-25"}
        },
        "added_rows": [],
        "deleted_rows": [],
    }
    app.run()
    assert not app.exception
    assert not app.get("download_button")[0].proto.disabled
    assert any(
        "1 of 1 rows ready to export" in caption.value for caption in app.caption
    )


def test_selected_pdf_page_extraction_preserves_manual_values(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "mock-key")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *_: False)
    provider = Mock()
    provider.extract.return_value = [{
        "amount": "999",
        "counterparty": "Example shop",
        "direction": "money in",
    }, {"amount": "50", "counterparty": "Second shop"}]
    monkeypatch.setattr("src.extraction.configured_provider", lambda: provider)

    with io.BytesIO() as output:
        page = Image.new("RGB", (40, 60), "white")
        page.save(output, format="PDF", save_all=True, append_images=[page])
        pdf = output.getvalue()

    app = AppTest.from_file(str(APP_PATH), default_timeout=15).run()
    app.file_uploader[0].set_value([("bill.pdf", pdf, "application/pdf")]).run()
    assert not app.exception
    assert app.dataframe[0].value["source_file"].tolist() == [
        "bill.pdf (page 1 of 2)",
        "bill.pdf (page 2 of 2)",
    ]
    app.session_state["review_1"] = {
        "edited_rows": {1: {"amount": "25"}},
        "added_rows": [],
        "deleted_rows": [],
    }
    app.selectbox[0].set_value("2").run()
    next(
        button for button in app.button if button.label.endswith("with Groq")
    ).click().run()
    assert not app.exception
    assert app.dataframe[0].value["amount"].tolist() == ["", "25", "50"]
    assert app.dataframe[0].value["counterparty"].tolist() == ["", "Example shop", "Second shop"]
    assert app.dataframe[0].value["direction"].tolist() == ["unknown", "money in", "unknown"]
    provider.extract.assert_called_once_with(app.session_state.pages["2"].image)


def test_pdf_batch_keeps_completed_pages_after_error(monkeypatch):
    from src.extraction import ExtractionError

    monkeypatch.setenv("GROQ_API_KEY", "mock-key")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *_: False)
    provider = Mock()
    provider.extract.side_effect = [[{"amount": "10"}, {"amount": "20"}], ExtractionError("Rate limit reached.")]
    monkeypatch.setattr("src.extraction.configured_provider", lambda: provider)
    with io.BytesIO() as output:
        image = Image.new("RGB", (40, 60), "white")
        image.save(output, format="PDF", save_all=True, append_images=[image])
        pdf = output.getvalue()
    app = AppTest.from_file(str(APP_PATH), default_timeout=15).run()
    app.file_uploader[0].set_value([("statement.pdf", pdf, "application/pdf")]).run()
    next(button for button in app.button if "remaining pages" in button.label).click().run()
    assert not app.exception
    assert app.dataframe[0].value["amount"].tolist() == ["10", "20", ""]
    assert any("Rate limit reached" in error.value for error in app.error)
    provider.extract.side_effect = None
    provider.extract.return_value = [{"amount": "30"}]
    next(button for button in app.button if "remaining pages" in button.label).click().run()
    assert app.dataframe[0].value["amount"].tolist() == ["10", "20", "30"]
    assert provider.extract.call_count == 3


def test_empty_page_can_be_retried_and_preview_has_all_pages(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "mock-key")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *_: False)
    provider = Mock()
    provider.extract.side_effect = [[], [{"amount": "45"}], [{"amount": "20"}]]
    monkeypatch.setattr("src.extraction.configured_provider", lambda: provider)
    with io.BytesIO() as output:
        image = Image.new("RGB", (40, 60), "white")
        image.save(output, format="PDF", save_all=True, append_images=[image])
        pdf = output.getvalue()
    app = AppTest.from_file(str(APP_PATH), default_timeout=15).run()
    app.file_uploader[0].set_value([("statement.pdf", pdf, "application/pdf")]).run()
    assert [element.value for element in app.text] == ["statement.pdf (page 1 of 2)", "statement.pdf (page 2 of 2)"]
    next(button for button in app.button if "remaining pages" in button.label).click().run()
    assert not app.exception
    assert app.dataframe[0].value["amount"].tolist() == ["", "45"]
    assert any("No transactions detected" in error.value for error in app.error)
    assert any("1 of 2 pages extracted" in caption.value for caption in app.caption)
    next(button for button in app.button if "remaining pages" in button.label).click().run()
    assert app.dataframe[0].value["amount"].tolist() == ["20", "45"]
    assert provider.extract.call_count == 3


def test_batch_extracts_pages_whose_draft_rows_were_deleted(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "mock-key")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *_: False)
    provider = Mock()
    provider.extract.side_effect = [[{"amount": "10"}], [{"amount": "20"}]]
    monkeypatch.setattr("src.extraction.configured_provider", lambda: provider)
    with io.BytesIO() as output:
        image = Image.new("RGB", (40, 60), "white")
        image.save(output, format="PDF", save_all=True, append_images=[image])
        pdf = output.getvalue()
    app = AppTest.from_file(str(APP_PATH), default_timeout=15).run()
    app.file_uploader[0].set_value([("statement.pdf", pdf, "application/pdf")]).run()
    app.session_state["review_1"] = {"edited_rows": {}, "added_rows": [], "deleted_rows": [0, 1]}
    app.run()
    next(button for button in app.button if "remaining pages" in button.label).click().run()
    assert not app.exception
    assert app.dataframe[0].value["amount"].tolist() == ["10", "20"]
    assert provider.extract.call_count == 2
