"""`task: "review_reply"`: the request contract (CRM-5 `review-reply-task`, R-102).

Strict at every level, like `customer_message`: this runtime fixes the
contract and the gateway mirrors `tests/fixtures/review-reply.*.json`. An
unknown key in any object is refused, and every bound is a refusal, never a
cut: a review cut short is a different review.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.howto_generation.contracts import ReviewReplyRequest
from app.howto_generation.model import FakeChatModel
from app.howto_generation.server import app, get_chat_model

#: The writing brief's voice lines, as the gateway's `knowledgeFor` gives them.
VOICE: list[dict[str, str]] = [
    {"field": "voice", "value": "Plain and warm, like a neighbour.", "source": "brief"},
    {"field": "never", "value": "Never promise a same-day repair.", "source": "brief"},
]


def payload(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "task": "review_reply",
        "request_id": "3c9e2a1f-5b7d-4e8a-9c0b-1d2e3f4a5b6c",
        "organization_id": "org-1",
        "stars": 5,
        "review_text": "Dana and the team had my brakes done by lunch. Friendly and honest.",
        "reviewer_first_name": "Marcus",
        "business_name": "Ridgeway Auto Care",
        "location_name": "Store 101",
        "services": ["Front brake pads and rotors"],
        "tone": "neutral",
        "voice": copy.deepcopy(VOICE),
    }
    body.update(overrides)
    return body


def request(**overrides: Any) -> ReviewReplyRequest:
    return ReviewReplyRequest.model_validate(payload(**overrides))


class TestTheRequest:
    def test_a_matched_review_parses(self) -> None:
        req = request()
        assert (req.stars, req.tone, req.reviewer_first_name) == (5, "neutral", "Marcus")
        assert req.services == ["Front brake pads and rotors"]
        assert [v.field for v in req.voice] == ["voice", "never"]

    def test_an_unmatched_star_only_review_with_no_name_or_voice_parses(self) -> None:
        req = request(review_text="", reviewer_first_name=None, services=[], voice=[])
        assert (req.review_text, req.reviewer_first_name, req.services, req.voice) == ("", None, [], [])

    def test_the_onboarding_voice_parses(self) -> None:
        voice = [
            {"field": "tone", "value": "neutral", "source": "onboarding_profile"},
            {"field": "words_to_avoid", "value": "cheap", "source": "onboarding_profile"},
        ]
        assert [v.source for v in request(voice=voice).voice] == ["onboarding_profile"] * 2

    @pytest.mark.parametrize("stars", [1, 2, 3, 4, 5])
    def test_every_star_rating_parses(self, stars: int) -> None:
        assert request(stars=stars).stars == stars

    @pytest.mark.parametrize(
        "field",
        [
            "task", "request_id", "organization_id", "stars", "review_text",
            "reviewer_first_name", "business_name", "location_name", "services", "tone", "voice",
        ],
    )
    def test_every_key_is_required(self, field: str) -> None:
        body = payload()
        del body[field]
        with pytest.raises(ValidationError):
            ReviewReplyRequest.model_validate(body)

    def test_another_task_is_not_a_review_reply(self) -> None:
        with pytest.raises(ValidationError):
            request(task="customer_message")


class TestUnknownKeysAreRefused:
    @pytest.mark.parametrize("key", ["price", "pack", "note", "channel", "reply"])
    def test_at_the_top_level(self, key: str) -> None:
        with pytest.raises(ValidationError, match=key):
            ReviewReplyRequest.model_validate({**payload(), key: "x"})

    def test_in_a_voice_line(self) -> None:
        voice = copy.deepcopy(VOICE)
        voice[0]["cite"] = "brief-v3"
        with pytest.raises(ValidationError, match="cite"):
            request(voice=voice)


class TestBoundsAreRefusalsNotCuts:
    def test_a_review_up_to_4096_characters_parses_and_one_more_is_refused(self) -> None:
        assert len(request(review_text="é" * 4096).review_text) == 4096
        with pytest.raises(ValidationError):
            request(review_text="e" * 4097)

    @pytest.mark.parametrize("stars", [0, 6, -1, "5", 4.0, True, None])
    def test_stars_are_an_integer_from_one_to_five(self, stars: Any) -> None:
        with pytest.raises(ValidationError):
            request(stars=stars)

    def test_five_services_parse_and_a_sixth_is_refused(self) -> None:
        assert len(request(services=["Oil change"] * 5).services) == 5
        with pytest.raises(ValidationError):
            request(services=["Oil change"] * 6)

    @pytest.mark.parametrize("service", ["", "x" * 121, 7, "Oil\nchange", "Oil\u2028change"])
    def test_a_service_is_one_to_120_characters(self, service: Any) -> None:
        assert request(services=["x" * 120]).services == ["x" * 120]
        with pytest.raises(ValidationError):
            request(services=[service])

    def test_twelve_voice_lines_parse_and_a_thirteenth_is_refused(self) -> None:
        line = {"field": "voice", "value": "Plain.", "source": "brief"}
        assert len(request(voice=[line] * 12).voice) == 12
        with pytest.raises(ValidationError):
            request(voice=[line] * 13)

    @pytest.mark.parametrize(
        "line",
        [
            {"field": "voice", "value": "Plain.", "source": "knowledge"},
            {"field": "voice", "value": "Plain.", "source": "review"},
            {"field": "Voice", "value": "Plain.", "source": "brief"},
            {"field": "voice\nforged", "value": "Plain.", "source": "brief"},
            {"field": "voice", "value": "", "source": "brief"},
            {"field": "voice", "value": "x" * 1001, "source": "brief"},
            {"field": "voice", "value": "Plain."},
        ],
    )
    def test_a_malformed_voice_line_is_refused(self, line: dict[str, Any]) -> None:
        with pytest.raises(ValidationError):
            request(voice=[line])

    @pytest.mark.parametrize(
        "field,limit", [("reviewer_first_name", 80), ("business_name", 200), ("location_name", 200)]
    )
    def test_a_name_is_one_line_of_bounded_length(self, field: str, limit: int) -> None:
        assert getattr(request(**{field: "x" * limit}), field) == "x" * limit
        for bad in ("", "x" * (limit + 1), "Store\n101"):
            with pytest.raises(ValidationError):
                request(**{field: bad})

    @pytest.mark.parametrize(
        "invisible",
        [
            "\x7f", "\x85", "\x9f",  # DEL and C1 controls
            "\u2028", "\u2029",  # line and paragraph separators
            "\u202a", "\u202b", "\u202c", "\u202d", "\u202e",  # bidi embeddings and overrides
            "\u2066", "\u2067", "\u2068", "\u2069",  # bidi isolates
        ],
    )
    def test_a_name_holds_no_control_separator_or_bidi_character(self, invisible: str) -> None:
        with pytest.raises(ValidationError):
            request(reviewer_first_name=f"Mar{invisible}cus")

    def test_a_name_may_hold_letters_beyond_ascii(self) -> None:
        assert request(reviewer_first_name="Zoë-Anaïs").reviewer_first_name == "Zoë-Anaïs"

    @pytest.mark.parametrize("field", ["business_name", "location_name"])
    def test_the_business_and_location_names_are_never_null(self, field: str) -> None:
        with pytest.raises(ValidationError):
            request(**{field: None})

    @pytest.mark.parametrize("tone", ["friendly", "", None])
    def test_an_unknown_tone_is_refused(self, tone: Any) -> None:
        with pytest.raises(ValidationError):
            request(tone=tone)

    @pytest.mark.parametrize("field", ["request_id", "organization_id"])
    def test_ids_are_ids(self, field: str) -> None:
        with pytest.raises(ValidationError):
            request(**{field: "org-1\nforged"})


class TestOnTheWire:
    @pytest.mark.parametrize(
        "body",
        [
            {**payload(), "price": "$289"},
            payload(review_text="e" * 4097),
            payload(stars=6),
            payload(services=["Oil change"] * 6),
            payload(voice=[{**VOICE[0], "cite": "x"}]),
        ],
    )
    def test_an_invalid_request_is_a_typed_refusal_and_never_reaches_the_model(
        self, body: dict[str, Any]
    ) -> None:
        model = FakeChatModel()
        app.dependency_overrides[get_chat_model] = lambda: model
        try:
            with TestClient(app) as c:
                response = c.post("/invocations", json=body)
        finally:
            app.dependency_overrides.clear()
        assert response.status_code == 200
        answer = response.json()
        assert answer["error_code"] == "INVALID_REQUEST"
        assert set(answer) == {"error_code", "message"}
        assert model.review_reply_calls == []
