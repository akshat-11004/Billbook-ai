from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.extraction import (
    ExtractedFields,
    ExtractionError,
    GroqExtractor,
    configured_provider,
)


def test_no_api_key_does_not_create_client(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    constructor = Mock()
    monkeypatch.setattr("src.extraction.Groq", constructor)
    assert configured_provider() is None
    constructor.assert_not_called()


def test_provider_uses_groq_sdk_base_url(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    constructor = Mock()
    monkeypatch.setattr("src.extraction.Groq", constructor)
    configured_provider()
    assert constructor.call_args.kwargs["base_url"] == "https://api.groq.com"


def test_extraction_normalizes_mock_response_without_inventing_values():
    client = Mock()
    fields = dict.fromkeys(ExtractedFields.model_fields) | {
        "document_type": " BILL ",
        "amount": "1,200.50",
        "currency": "inr",
        "document_date": "sometime in November",
        "transaction_reference": "001234",
    }
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=__import__("json").dumps({"transactions": [fields]})))]
    )
    draft, = GroqExtractor(client).extract(b"fake image bytes")
    assert draft == dict.fromkeys(ExtractedFields.model_fields, "") | {
        "transaction_reference": "001234",
        "payment_status": "unknown",
        "direction": "unknown",
        "amount": "1200.5",
        "document_type": "bill",
        "currency": "INR",
        "category": "unknown",
    }
    request = client.chat.completions.create.call_args.kwargs
    assert request["response_format"] == {"type": "json_object"}
    assert request["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")



@pytest.mark.parametrize("choices", [[], [SimpleNamespace(finish_reason="length")]])
def test_no_draft_gets_a_friendly_error(choices):
    client = Mock()
    client.chat.completions.create.return_value = SimpleNamespace(choices=choices)
    with pytest.raises(ExtractionError, match="no complete draft"):
        GroqExtractor(client).extract(b"fake image bytes")


def test_malformed_response_gets_a_friendly_error():
    client = Mock()
    client.chat.completions.create.return_value = SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="{}"))])
    with pytest.raises(ExtractionError, match="invalid draft"):
        GroqExtractor(client).extract(b"fake image bytes")
