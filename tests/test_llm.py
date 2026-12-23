"""Requests go through the real OpenAI library to a pretend server, so their format is really tested."""

import json

import httpx2
import openai
import pytest
from openai.lib._pydantic import to_strict_json_schema

from insighthub import schemas
from insighthub.config import MODEL_PRICES, estimated_cost
from insighthub.llm import LLM, LLMError

DRAFTS = [
    schemas.PlanDraft, schemas.TriageDraft, schemas.StoryDraft, schemas.ImmigrationStoryDraft,
    schemas.CrossMarketDraft, schemas.CheckDraft, schemas.ReportDraft,
]  # fmt: skip


def model_with(answer) -> LLM:
    def server(request):
        return answer(json.loads(request.content))

    client = openai.OpenAI(api_key="test", http_client=httpx2.Client(transport=httpx2.MockTransport(server)), max_retries=0)
    return LLM("test", "gpt-6-luna", "gpt-6.2-sol", client=client)


def reply(body, text, status="completed"):
    message = {
        "type": "message",
        "id": "m",
        "role": "assistant",
        "status": status,
        "content": [{"type": "output_text", "text": text, "annotations": []}],
    }
    usage = {
        "input_tokens": 1000,
        "output_tokens": 200,
        "total_tokens": 1200,
        "input_tokens_details": {"cached_tokens": 0},
        "output_tokens_details": {"reasoning_tokens": 0},
    }
    return httpx2.Response(200, json={
        "id": "r", "object": "response", "created_at": 1, "model": body["model"], "status": status, "parallel_tool_calls": True,
        "tool_choice": "auto", "tools": [], "output": [message], "usage": usage,
    })  # fmt: skip


def test_request_is_structured_not_stored_and_counted():
    seen = {}

    def server(body):
        seen.update(body)
        return reply(body, schemas.CheckDraft(checks=[]).model_dump_json())

    model = model_with(server)
    assert model.ask(schemas.CheckDraft, "rules", "content", lead=True).checks == []
    assert seen["model"] == "gpt-6.2-sol" and seen["store"] is False
    assert seen["text"]["format"]["type"] == "json_schema" and seen["text"]["format"]["strict"] is True
    assert model.usage == {"gpt-6.2-sol": {"input": 1000, "output": 200, "calls": 1}}
    assert estimated_cost(model.usage) == pytest.approx(0.004)
    assert estimated_cost({"some-new-model": {"input": 1, "output": 1}}) is None


@pytest.mark.parametrize("draft", DRAFTS)
def test_every_draft_obeys_the_strict_schema_rules(draft):
    unsupported = {
        "default",
        "pattern",
        "format",
        "minimum",
        "maximum",
        "minItems",
        "maxItems",
        "minLength",
        "maxLength",
        "allOf",
        "oneOf",
    }

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
                assert not unsupported & set(node)
                for value in node["properties"].values():
                    assert not unsupported & set(value)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(to_strict_json_schema(draft))


@pytest.mark.parametrize(
    ("status", "code", "message", "keeps_working"),
    [
        (401, "invalid_api_key", "refused the key", False),
        (404, "model_not_found", "cannot use the model", False),
        (429, "insufficient_quota", "no credit left", False),
        (429, "rate_limit_exceeded", "limiting requests", True),
        (500, "server_error", "had a problem", True),
    ],
)
def test_openai_errors_become_plain_messages(status, code, message, keeps_working):
    model = model_with(
        lambda body: httpx2.Response(status, json={"error": {"message": "x", "code": code, "type": "t", "param": None}})
    )
    with pytest.raises(LLMError, match=message):
        model.ask(schemas.CheckDraft, "r", "c")
    assert model.usable is keeps_working


def test_a_cut_off_answer_is_an_error_not_a_crash():
    model = model_with(lambda body: reply(body, '{"checks": [{"claim": "C1", "ver', status="incomplete"))
    with pytest.raises(LLMError, match="cut off"):
        model.ask(schemas.CheckDraft, "r", "c")


def test_default_models_are_ones_openai_still_offers(settings):
    assert settings.fast_model in MODEL_PRICES and settings.lead_model in MODEL_PRICES
