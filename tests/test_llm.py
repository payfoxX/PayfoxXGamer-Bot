from unittest.mock import patch

import pytest

from src.llm import AIResearchError, match_feedback, web_research


def test_offline_feedback_uses_no_provider_and_states_research_limits():
    with patch("src.llm.requests.post") as post:
        answer = match_feedback("Check this match", None, None)

    post.assert_not_called()
    assert "cannot search Google automatically" in answer


def test_web_research_uses_openai_search_and_returns_citations():
    response = patch(
        "src.llm.requests.post",
    )
    with response as post:
        post.return_value.json.return_value = {
            "output": [
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": "The fixture is scheduled for Friday. [1]",
                            "annotations": [
                                {
                                    "type": "url_citation",
                                    "title": "Official fixtures",
                                    "url": "https://league.example/fixtures",
                                }
                            ],
                        }
                    ],
                }
            ]
        }

        answer, sources = web_research("Research the fixture", "test-key", None)

    request = post.call_args.kwargs
    assert request["json"]["model"] == "gpt-6.2-astra"
    assert request["json"]["tools"][0]["type"] == "web_search"
    assert request["json"]["store"] is False
    assert "scheduled for Friday" in answer
    assert sources == [
        {
            "label": "Official fixtures",
            "url": "https://league.example/fixtures",
        }
    ]


def test_web_research_uses_anthropic_search_tool_and_deduplicates_sources():
    with patch("src.llm.requests.post") as post:
        post.return_value.json.return_value = {
            "content": [
                {
                    "type": "web_search_tool_result",
                    "content": [
                        {
                            "type": "web_search_result",
                            "title": "League results",
                            "url": "https://league.example/results",
                        }
                    ],
                },
                {
                    "type": "text",
                    "text": "The result is verified. [1]",
                    "citations": [
                        {
                            "type": "web_search_result_location",
                            "title": "League results",
                            "url": "https://league.example/results",
                        }
                    ],
                },
            ]
        }

        answer, sources = web_research("Research the result", None, "test-key")

    request = post.call_args.kwargs
    assert request["headers"]["anthropic-version"] == "2026-10-21"
    assert request["json"]["tools"][0]["type"] == "web_search_20250305"
    assert request["json"]["tools"][0]["max_uses"] == 6
    assert "result is verified" in answer
    assert len(sources) == 1


def test_web_research_requires_a_configured_provider():
    with patch("src.llm.requests.post") as post:
        with pytest.raises(AIResearchError, match="not configured"):
            web_research("Research a fixture", None, None)

    post.assert_not_called()


def test_web_research_rejects_non_https_sources():
    with patch("src.llm.requests.post") as post:
        post.return_value.json.return_value = {
            "output": [
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": "This was not cited safely.",
                            "annotations": [
                                {
                                    "title": "Unsafe link",
                                    "url": "http://example.test/",
                                }
                            ],
                        }
                    ],
                }
            ]
        }

        answer, sources = web_research("Research a fixture", "test-key", None)

    assert answer == "This was not cited safely."
    assert sources == []
