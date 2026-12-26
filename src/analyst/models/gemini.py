"""Gemini structured output for the planner and script generator."""

import asyncio
import json
import re

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import (
    GoogleAuthenticationError,
    GoogleInvalidRequestError,
    GoogleModelNotFoundError,
    GooglePermissionDeniedError,
    GoogleRateLimitError,
)
from pydantic import SecretStr

from analyst.models.base import ModelError


class Gemini:
    def __init__(self, key: SecretStr, model: str):
        if not re.fullmatch(r"gemini-[a-zA-Z0-9.-]+", model):
            raise ModelError("Invalid model name")
        self.chat = ChatGoogleGenerativeAI(
            model=model,
            api_key=key.get_secret_value().strip(),
            vertexai=False,
            max_output_tokens=4096,
            client_args={"follow_redirects": False},
            # Google counts the initial attempt. LangGraph owns the call budget.
            max_retries=1,
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        try:
            await self.chat.client.aio.aclose()
        finally:
            self.chat.client.close()

    async def generate(self, instruction: str, context: dict, schema: dict) -> dict:
        messages = [
            ("system", instruction),
            ("human", json.dumps(context, ensure_ascii=False)),
        ]
        if len(json.dumps([messages, schema]).encode()) > 48000:
            raise ModelError("context_too_large")
        structured = self.chat.with_structured_output(
            schema, method="json_schema", include_raw=True
        )
        try:
            async with asyncio.timeout(40):
                reply = await structured.ainvoke(messages)
        except json.JSONDecodeError:
            raise ModelError("invalid_model_response") from None
        except GoogleInvalidRequestError:
            raise ModelError("model_request_rejected") from None
        except (GoogleAuthenticationError, GooglePermissionDeniedError):
            raise ModelError("model_auth") from None
        except GoogleModelNotFoundError:
            raise ModelError("model_not_found") from None
        except GoogleRateLimitError:
            raise ModelError("model_rate_limited") from None
        except Exception:
            # Never expose SDK diagnostics, headers or response bodies to the graph.
            raise ModelError("model_unavailable") from None
        if reply["raw"].response_metadata.get("finish_reason") != "STOP":
            raise ModelError("model_incomplete")
        if not isinstance(reply["parsed"], dict):
            raise ModelError("invalid_model_response")
        return reply["parsed"]
