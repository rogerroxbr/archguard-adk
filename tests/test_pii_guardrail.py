"""P0 unit tests for deterministic PII & secret redaction (INV-1, OKR-3)."""

from types import SimpleNamespace

from google.adk.models import LlmRequest
from google.genai import types

from archguard.callbacks.pii_guardrail import redact_pii_before_model, redact_text


def test_redact_text_masks_cpf_api_keys_bearer_and_emails() -> None:
    raw = (
        "Author: maria.silva@corp-example.com.br, CPF 123.456.789-01 (alt 98765432100). "
        "Headers: Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.payload.sig "
        "OpenAI: sk-test1234567890abcdef1234 "
        "Google: AIzaSyDummyKey1234567890abcdef "
        "GitHub: ghp_1234567890abcdefghij1234567890 "
        "Generic: api_key=super_secret_value_123"
    )

    redacted = redact_text(raw)

    assert "123.456.789-01" not in redacted
    assert "98765432100" not in redacted
    assert "maria.silva@corp-example.com.br" not in redacted
    assert "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" not in redacted
    assert "sk-test1234567890abcdef1234" not in redacted
    assert "AIzaSyDummyKey1234567890abcdef" not in redacted
    assert "ghp_1234567890abcdefghij1234567890" not in redacted
    assert "super_secret_value_123" not in redacted

    assert "[REDACTED_CPF]" in redacted
    assert "[REDACTED_EMAIL]" in redacted
    assert "[REDACTED_BEARER_TOKEN]" in redacted
    assert "[REDACTED_API_KEY]" in redacted


def test_redact_pii_before_model_mutates_llm_request_and_returns_none() -> None:
    request = LlmRequest(
        model="gemini-2.5-flash",
        contents=[
            types.Content(
                role="user",
                parts=[
                    types.Part.from_text(
                        text="Contato: joao.pereira@empresa.com CPF 111.222.333-44"
                    ),
                    types.Part.from_text(text="Authorization: Bearer secret_bearer_token_98765"),
                ],
            )
        ],
        config=types.GenerateContentConfig(
            system_instruction="System prompt with sk-proj1234567890abcdef1234"
        ),
    )

    result = redact_pii_before_model(SimpleNamespace(), request)

    assert result is None
    part_0 = request.contents[0].parts[0].text
    part_1 = request.contents[0].parts[1].text
    assert part_0 is not None
    assert part_1 is not None
    assert "joao.pereira@empresa.com" not in part_0
    assert "111.222.333-44" not in part_0
    assert "secret_bearer_token_98765" not in part_1
    assert "sk-proj1234567890abcdef1234" not in str(request.config.system_instruction)


def test_redact_pii_before_model_handles_list_part_and_content_system_instruction() -> None:
    request_with_list = LlmRequest(
        model="gemini-2.5-flash",
        contents=[],
        config=types.GenerateContentConfig(
            system_instruction=[
                "Owner email: alice@corp-example.com",
                types.Part.from_text(text="CPF 123.456.789-01 Bearer tok_1234567890"),
            ]
        ),
    )

    assert redact_pii_before_model(SimpleNamespace(), request_with_list) is None
    sys_list = request_with_list.config.system_instruction
    assert isinstance(sys_list, list)
    assert "alice@corp-example.com" not in sys_list[0]
    assert "[REDACTED_EMAIL]" in sys_list[0]
    assert "123.456.789-01" not in sys_list[1].text
    assert "tok_1234567890" not in sys_list[1].text

    request_with_part = LlmRequest(
        model="gemini-2.5-flash",
        contents=[],
        config=types.GenerateContentConfig(
            system_instruction=types.Part.from_text(text="Admin: bob@corp-example.com")
        ),
    )
    assert redact_pii_before_model(SimpleNamespace(), request_with_part) is None
    assert "bob@corp-example.com" not in request_with_part.config.system_instruction.text
    assert "[REDACTED_EMAIL]" in request_with_part.config.system_instruction.text

    request_with_content = LlmRequest(
        model="gemini-2.5-flash",
        contents=[],
        config=types.GenerateContentConfig(
            system_instruction=types.Content(
                role="system",
                parts=[types.Part.from_text(text="Key sk-proj1234567890abcdef1234")],
            )
        ),
    )
    assert redact_pii_before_model(SimpleNamespace(), request_with_content) is None
    assert (
        "sk-proj1234567890abcdef1234"
        not in request_with_content.config.system_instruction.parts[0].text
    )
