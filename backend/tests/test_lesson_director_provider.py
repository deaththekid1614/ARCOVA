from __future__ import annotations

import json
from types import SimpleNamespace

import httpx

from app.services.lesson_director import AILessonDirector
from app.services.text_provider import (
    OpenAICompatibleTextProvider,
    TextGenerationResult,
)


def _valid_plan(source_ref: str = "page:1") -> dict:
    return {
        "lessons": [
            {
                "sequence_index": 1,
                "title": "Data foundations",
                "summary": "A short introduction to the source topic.",
                "learning_objective": "Explain the main idea from the source.",
                "worked_example": "Use the example described on the cited page.",
                "recap_text": "The main idea is supported by the cited source.",
                "source_refs": [source_ref],
                "scenes": [
                    {
                        "sequence_index": 1,
                        "narration_text": "The source introduces this core idea.",
                        "source_refs": [source_ref],
                        "visual_spec": {
                            "visual_type": "flowchart",
                            "title": "Core idea",
                            "description": "Show the idea as a simple teaching flow.",
                            "elements": [
                                {
                                    "element_type": "text",
                                    "content": "Source concept",
                                    "position": "center",
                                    "emphasis": True,
                                }
                            ],
                            "layout": "centered",
                        },
                        "key_terms": [],
                        "pronunciation_guidance": [],
                    }
                ],
                "assessment": None,
            }
        ]
    }


def _extraction() -> SimpleNamespace:
    return SimpleNamespace(
        id="extraction-test",
        source_document_id="source-test",
        raw_text="A source-grounded concept.",
        structure_json={
            "sections": [
                {
                    "ref_type": "page",
                    "ref_label": "page:1",
                    "sequence_index": 1,
                    "text": "A source-grounded concept.",
                }
            ]
        },
    )


def test_openai_compatible_provider_builds_groq_json_request():
    seen: dict = {}

    def respond(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers.get("authorization")
        seen["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "openai/gpt-oss-120b",
                "choices": [
                    {"message": {"content": '{"lessons": []}'}}
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(respond))
    provider = OpenAICompatibleTextProvider(
        provider="openai-compatible",
        api_key="test-only-key",
        model="openai/gpt-oss-120b",
        base_url="https://api.groq.com/openai/v1",
        max_retries=0,
        http_client=client,
    )
    result = provider.generate_text("system", "user")

    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["authorization"] == "Bearer test-only-key"
    assert seen["payload"]["model"] == "openai/gpt-oss-120b"
    assert seen["payload"]["response_format"] == {"type": "json_object"}
    assert seen["payload"]["reasoning_format"] == "hidden"
    assert seen["payload"]["reasoning_effort"] == "low"
    assert result.content == '{"lessons": []}'
    assert result.usage == {"prompt_tokens": 5, "completion_tokens": 2}
    client.close()


def test_lesson_director_accepts_valid_plan_from_injected_provider():
    class FakeProvider:
        def generate_text(self, system_prompt, user_prompt, *, response_format_json=True):
            assert "page:1" in user_prompt
            assert response_format_json is True
            return TextGenerationResult(
                content=json.dumps(_valid_plan()),
                provider="test",
                model="test-model",
            )

    outcome = AILessonDirector(
        provider=FakeProvider(),
        repair_attempts=0,
    ).create_lesson_plan(_extraction())

    assert outcome.used_fallback is False
    assert outcome.plan is not None
    assert outcome.plan.lessons[0].scenes[0].source_refs == ["page:1"]


def test_lesson_director_rejects_unknown_source_reference_and_falls_back():
    class FakeProvider:
        def generate_text(self, system_prompt, user_prompt, *, response_format_json=True):
            return TextGenerationResult(
                content=json.dumps(_valid_plan("page:999")),
                provider="test",
                model="test-model",
            )

    outcome = AILessonDirector(
        provider=FakeProvider(),
        repair_attempts=0,
    ).create_lesson_plan(_extraction())

    assert outcome.used_fallback is True
    assert outcome.fallback_plan is not None
    assert any("did not validate after repair" in warning.lower() for warning in outcome.warnings)
