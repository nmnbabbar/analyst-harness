import asyncio
import json
from unittest.mock import patch

import httpx
import pytest
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import SecretStr

from analyst.graph.planning import catalog
from analyst.models.base import ModelError
from analyst.models.gemini import Gemini


def call(handler, schema=None):
    async def invoke():
        def offline_chat(**options):
            options["client_args"]["transport"] = httpx.MockTransport(handler)
            return ChatGoogleGenerativeAI(**options)

        with patch("analyst.models.gemini.ChatGoogleGenerativeAI", offline_chat):
            async with Gemini(SecretStr("unit-test-key"), "gemini-test") as model:
                return await model.generate(
                    "Plan", {"request": "sum"}, schema or {"type": "object"}
                )

    return asyncio.run(invoke())


def test_key_only_in_header_and_no_thoughts():
    _, schema = catalog(False)

    def handle(request):
        assert request.headers["x-goog-api-key"] == "unit-test-key"
        assert "unit-test-key" not in str(request.url)
        assert b"unit-test-key" not in request.content
        assert (
            json.loads(request.content)["generationConfig"]["responseJsonSchema"]
            == schema
        )
        parts = [
            {"thought": True, "text": "private"},
            {"text": '{"question":"Which month?"}'},
        ]
        return httpx.Response(
            200,
            json={
                "candidates": [{"finishReason": "STOP", "content": {"parts": parts}}]
            },
        )

    assert call(handle, schema) == {"question": "Which month?"}


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (200, "invalid_model_response"),
        (302, "model_unavailable"),
        (403, "model_auth"),
        (429, "model_rate_limited"),
        (503, "model_unavailable"),
    ],
)
def test_no_provider_error_body(status, reason):
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(status, text="sensitive diagnostic")

    with pytest.raises(ModelError) as exc:
        call(handle)
    assert len(requests) == 1
    assert str(exc.value) == reason


def test_incomplete_reply_never_becomes_a_plan():
    def handle(request):
        candidate = {
            "finishReason": "MAX_TOKENS",
            "content": {"parts": [{"text": '{"question":"Which month?"}'}]},
        }
        return httpx.Response(200, json={"candidates": [candidate]})

    with pytest.raises(ModelError, match="model_incomplete"):
        call(handle)
