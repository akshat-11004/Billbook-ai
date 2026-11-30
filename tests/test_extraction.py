from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.extraction import (
    ExtractedFields,
    ExtractionError,
    OpenAIExtractor,
    configured_provider,
)


def test_no_api_key_does_not_create_client(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    constructor = Mock()
    monkeypatch.setattr("src.extraction.OpenAI", constructor)
    assert configured_provider() is None
    constructor.assert_not_called()


def test_extraction_normalizes_mock_response_without_inventing_values():
    client = Mock()
    fields = dict.fromkeys(ExtractedFields.model_fields) | {
        "document_type": " BILL ",
        "amount": "1,200.50",
        "currency": "inr",
        "document_date": "sometime in November",
        "transaction_reference": "001234",
    }
    client.responses.parse.return_value = SimpleNamespace(
        status="completed", output_parsed=ExtractedFields(**fields)
    )
    draft = OpenAIExtractor(client).extract(b"fake image bytes")
    assert draft == dict.fromkeys(ExtractedFields.model_fields, "") | {
        "transaction_reference": "001234",
        "payment_status": "unknown",
        "direction": "unknown",
        "amount": "1200.5",
        "document_type": "bill",
        "currency": "INR",
        "category": "unknown",
    }
    request = client.responses.parse.call_args.kwargs
    assert request["store"] is False
    assert request["text_format"] is ExtractedFields
    assert request["input"][0]["content"][0]["image_url"].startswith(
        "data:image/jpeg;base64,"
    )


@pytest.mark.parametrize("status", ["completed", "incomplete"])
def test_no_draft_gets_a_friendly_error(status):
    client = Mock()
    client.responses.parse.return_value = SimpleNamespace(
        status=status, output_parsed=None
    )
    with pytest.raises(ExtractionError, match="no complete draft"):
        OpenAIExtractor(client).extract(b"fake image bytes")
