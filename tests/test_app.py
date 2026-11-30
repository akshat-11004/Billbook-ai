import io
from pathlib import Path
from unittest.mock import Mock

from PIL import Image
from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_manual_mode_reaches_reviewed_csv_without_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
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
            0: {"amount": "1250.50", "document_date": "2026-11-25", "reviewed": True}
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
    monkeypatch.setenv("OPENAI_API_KEY", "mock-key")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *_: False)
    provider = Mock()
    provider.extract.return_value = {
        "amount": "999",
        "counterparty": "Example shop",
        "direction": "money in",
    }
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
        button for button in app.button if button.label.endswith("with OpenAI")
    ).click().run()
    assert not app.exception
    assert app.dataframe[0].value["amount"].tolist() == ["", "25"]
    assert app.dataframe[0].value["counterparty"].tolist() == ["", "Example shop"]
    assert app.dataframe[0].value["direction"].tolist() == ["unknown", "money in"]
    provider.extract.assert_called_once_with(app.session_state.pages["2"].image)
