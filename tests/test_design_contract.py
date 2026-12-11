"""`task: "design"`: the request contract (Phase MS-4 `design-drafting`).

Strict at every level, like `review_reply`: this runtime fixes the contract
and the gateway mirrors `tests/fixtures/design.*.json`. An unknown key in any
object is refused, and every bound is a refusal before any work, never a cut:
the gateway sends the rules, the worked examples and the site's parts, and a
super user's ask, and none of it is read past its cap.

The rules and examples here are COPIES of the gateway's
(`tests/fixtures/design/`), for the tests only; the prompt always uses what
the request carries.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.howto_generation.contracts import (
    MAX_DESIGN_ABOUT_BYTES,
    MAX_DESIGN_ASK_CHARS,
    MAX_DESIGN_CSS_BYTES,
    MAX_DESIGN_EXAMPLES,
    MAX_DESIGN_HTML_BYTES,
    MAX_DESIGN_JS_BYTES,
    MAX_DESIGN_PARTS,
    MAX_DESIGN_REASONS,
    MAX_DESIGN_RULES_BYTES,
    DesignRequest,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "design"

#: Each worked example and the part it designs: the gateway's own `TARGETS`
#: (`rules/examples.spec.ts`).
EXAMPLE_TARGETS: dict[str, tuple[str, str | None]] = {
    "history-timeline": ("section", "custom_code"),
    "rearranged-layout": ("layout", None),
    "redesigned-header": ("header", None),
    "restyled-split-hero": ("section", "hero_split"),
    "scroll-3d-hero": ("section", "custom_code"),
}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def example(name: str) -> dict[str, Any]:
    folder = FIXTURES / "examples" / name
    part, template = EXAMPLE_TARGETS[name]
    script = folder / "script.js"
    return {
        "name": name,
        "part": part,
        "template": template,
        "about": _read(folder / "about.md"),
        "html": _read(folder / "index.html"),
        "css": _read(folder / "style.css"),
        "js": _read(script) if script.exists() else None,
    }


def examples() -> list[dict[str, Any]]:
    return [example(name) for name in sorted(EXAMPLE_TARGETS)]


def rules() -> str:
    return _read(FIXTURES / "CLAUDE.md")


def text(key: str, *, required: bool = False) -> dict[str, Any]:
    return {"key": key, "kind": "text", "required": required}


def link(key: str, *, required: bool = False) -> dict[str, Any]:
    return {"key": key, "kind": "link", "required": required}


LINK_ENTRY = [text("label", required=True), link("link", required=True)]

#: `hero_split`'s fields as its type has them.
HERO_SPLIT_FIELDS: list[dict[str, Any]] = [
    text("eyebrow"),
    text("headline", required=True),
    text("subhead"),
    {"key": "bullets", "kind": "group", "required": False, "fields": [text("text")]},
    link("primaryHref"),
    text("primaryLabel"),
    link("secondaryHref"),
    text("secondaryLabel"),
    {"key": "image", "kind": "image", "required": True},
    {"key": "variant", "kind": "setting", "required": False},
]
HEADER_FIELDS: list[dict[str, Any]] = [
    text("phone"),
    link("buttonLabel"),
    {"key": "utilityLinks", "kind": "group", "required": False, "fields": LINK_ENTRY},
]
FOOTER_FIELDS: list[dict[str, Any]] = [
    text("text"),
    text("copyright"),
    {"key": "links", "kind": "group", "required": True, "fields": LINK_ENTRY},
    {
        "key": "social",
        "kind": "group",
        "required": False,
        "fields": [text("network", required=True), link("link", required=True)],
    },
]

HERO_ID = "7d1c2b3a-0000-4000-8000-000000000001"
FAQ_ID = "7d1c2b3a-0000-4000-8000-000000000002"
HOME = "5a5a5a5a-0000-4000-8000-000000000001"
ABOUT = "5a5a5a5a-0000-4000-8000-000000000002"


def hero_part(**overrides: Any) -> dict[str, Any]:
    part: dict[str, Any] = {
        "part": "section",
        "section_id": HERO_ID,
        "template": "hero_split",
        "name": "Split hero",
        "fields": copy.deepcopy(HERO_SPLIT_FIELDS),
        "enhancers": [],
        "records": False,
        "current": {
            "html": '<div class="hero"><h1 data-mw-field="headline" data-mw-kind="text"></h1>'
            '<img data-mw-field="image" data-mw-kind="image" alt=""></div>',
            "css": ".hero { display: grid; }",
            "js": None,
        },
    }
    part.update(overrides)
    return part


def site_parts() -> list[dict[str, Any]]:
    """The layout, header, footer and a hero, each with its current design."""
    current = {"html": "<div></div>", "css": "", "js": None}
    return [
        {"part": "layout", "fields": [], "current": copy.deepcopy(current)},
        {
            "part": "header",
            "fields": copy.deepcopy(HEADER_FIELDS),
            "enhancers": ["header", "announcement"],
            "current": copy.deepcopy(current),
        },
        {"part": "footer", "fields": copy.deepcopy(FOOTER_FIELDS), "current": copy.deepcopy(current)},
        hero_part(),
    ]


def pages() -> list[dict[str, Any]]:
    return [
        {
            "id": HOME,
            "title": "Home",
            "path": "/",
            "sections": [
                {"id": HERO_ID, "template": "hero_split", "name": "Split hero"},
                {"id": FAQ_ID, "template": "faq", "name": "FAQ"},
            ],
        },
        {"id": ABOUT, "title": "About us", "path": "/about", "sections": []},
    ]


def payload(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "task": "design",
        "request_id": "9b8a7c6d-1111-4222-8333-444455556666",
        "organization_id": "org-1",
        "ask": "Redo our header: logo on the left, the menu in the middle.",
        "rules": rules(),
        "examples": examples(),
        "parts": site_parts(),
        "pages": pages(),
        "theme": {"--mw-brand": "#1d4ed8", "--mw-text": "#111827"},
        "media": [
            {"id": "a1b2c3d4-0000-4000-8000-00000000000a", "kind": "image", "alt": "The clinic's front desk", "name": "desk.jpg"}
        ],
        "previous": [],
        "waiting": [],
    }
    body.update(overrides)
    return body


def request(**overrides: Any) -> DesignRequest:
    return DesignRequest.model_validate(payload(**overrides))


def _refused(body: dict[str, Any], needle: str) -> None:
    with pytest.raises(ValidationError) as exc:
        DesignRequest.model_validate(body)
    assert needle in str(exc.value), str(exc.value)


class TestTheRequest:
    def test_a_whole_site_request_with_every_worked_example_parses(self) -> None:
        req = request()
        assert [p.part for p in req.parts] == ["layout", "header", "footer", "section"]
        assert [e.name for e in req.examples] == sorted(EXAMPLE_TARGETS)
        assert req.parts[3].fields[3].fields[0].key == "text"
        assert req.theme["--mw-brand"] == "#1d4ed8"

    @pytest.mark.parametrize(
        "kind", ["text", "longtext", "image", "video", "model", "link", "date", "icon", "group", "setting"]
    )
    def test_every_field_kind_parses(self, kind: str) -> None:
        field = {"key": "k", "kind": kind, "required": False}
        assert request(parts=[hero_part(fields=[field])]).parts[0].fields[0].kind == kind

    def test_an_unknown_field_kind_is_refused(self) -> None:
        _refused(payload(parts=[hero_part(fields=[{"key": "k", "kind": "colour"}])]), "kind")

    def test_an_ask_for_a_new_section_alone_parses_with_no_part_in_scope(self) -> None:
        assert request(parts=[]).parts == []

    def test_nothing_in_scope_is_refused(self) -> None:
        _refused(payload(parts=[], pages=[]), "nothing in scope")

    def test_an_unknown_key_is_refused_at_every_level(self) -> None:
        for mutate in (
            lambda b: b.update(extra=1),
            lambda b: b["parts"][3].update(extra=1),
            lambda b: b["parts"][3]["fields"][0].update(extra=1),
            lambda b: b["parts"][3]["current"].update(extra=1),
            lambda b: b["examples"][0].update(extra=1),
            lambda b: b["pages"][0]["sections"][0].update(extra=1),
            lambda b: b["media"][0].update(extra=1),
        ):
            body = payload()
            mutate(body)
            _refused(body, "Extra inputs are not permitted")

    def test_a_section_part_needs_its_id_and_type_and_a_site_part_takes_neither(self) -> None:
        _refused(payload(parts=[hero_part(section_id=None)]), "section_id")
        _refused(payload(parts=[hero_part(template=None)]), "template")
        header = {"part": "header", "section_id": HERO_ID, "fields": [], "current": {"html": "", "css": ""}}
        _refused(payload(parts=[header]), "section_id")

    def test_a_part_named_twice_is_refused(self) -> None:
        _refused(payload(parts=[hero_part(), hero_part()]), "more than once")
        layout = {"part": "layout", "fields": [], "current": {"html": "<div></div>", "css": ""}}
        _refused(payload(parts=[layout, copy.deepcopy(layout)]), "more than once")

    def test_a_section_whose_id_is_header_is_not_the_header(self) -> None:
        # The scope key is (part, section_id): a section id never stands in
        # for a site part, so both are in scope at once.
        header = site_parts()[1]
        req = request(parts=[header, hero_part(section_id="header")])
        assert [(p.part, p.section_id) for p in req.parts] == [("header", None), ("section", "header")]
        waiting = {"part": "header", "html": "<div></div>", "css": "", "description": "d"}
        _refused(payload(parts=[hero_part(section_id="header")], waiting=[waiting]), "not in scope")

    def test_a_part_comes_with_its_current_design(self) -> None:
        part = hero_part()
        del part["current"]
        _refused(payload(parts=[part]), "current")

    def test_an_example_for_a_section_names_its_type(self) -> None:
        broken = examples()
        broken[0]["template"] = None
        _refused(payload(examples=broken), "template")

    def test_a_theme_name_that_is_not_a_theme_property_is_refused(self) -> None:
        _refused(payload(theme={"color": "red"}), "theme")

    def test_a_field_nested_deeper_than_a_list_in_a_list_is_refused(self) -> None:
        deep = {
            "key": "a",
            "kind": "group",
            "fields": [{"key": "b", "kind": "group", "fields": [{"key": "c", "kind": "group", "fields": [text("d")]}]}],
        }
        _refused(payload(parts=[hero_part(fields=[deep])]), "nested")


class TestTheWaitingDraft:
    def _draft(self, **overrides: Any) -> dict[str, Any]:
        draft: dict[str, Any] = {
            "part": "section",
            "section_id": HERO_ID,
            "new_section": None,
            "html": "<div></div>",
            "css": "",
            "js": None,
            "description": "A bolder hero.",
        }
        draft.update(overrides)
        return draft

    def test_a_waiting_draft_of_a_part_in_scope_parses(self) -> None:
        reasons = [
            {"part": HERO_ID, "file": "index.html", "line": 3, "rule": "written-link", "message": "An href is written."}
        ]
        req = request(waiting=[self._draft()], previous=reasons)
        assert req.waiting[0].section_id == HERO_ID
        assert req.previous[0].rule == "written-link"

    def test_a_waiting_new_section_on_a_known_page_parses(self) -> None:
        new = {"page_id": ABOUT, "position": 0, "name": "Our story"}
        req = request(waiting=[self._draft(section_id=None, new_section=new)])
        assert req.waiting[0].new_section is not None

    def test_a_waiting_draft_of_a_part_not_in_scope_is_refused(self) -> None:
        _refused(payload(waiting=[self._draft(section_id=FAQ_ID)]), "not in scope")
        _refused(payload(parts=[hero_part()], waiting=[self._draft(part="header", section_id=None)]), "not in scope")
        new = {"page_id": "5a5a5a5a-0000-4000-8000-0000000000ff", "position": 0, "name": "X"}
        _refused(payload(waiting=[self._draft(section_id=None, new_section=new)]), "not in scope")

    def test_a_section_draft_names_its_section_or_a_new_one_never_both(self) -> None:
        new = {"page_id": ABOUT, "position": 0, "name": "Our story"}
        _refused(payload(waiting=[self._draft(new_section=new)]), "exactly one")
        _refused(payload(waiting=[self._draft(section_id=None)]), "exactly one")


#: Every cap the request holds, with a body over it and the words its refusal
#: names. Each is one parametrised case, so dropping any one cap reddens the
#: case named after it.
def _over_caps() -> list[Any]:
    one_part = [hero_part()]

    def big_part(file: str, limit: int) -> list[dict[str, Any]]:
        part = hero_part()
        part["current"][file] = "a" * (limit + 1)
        return [part]

    def multibyte_part() -> list[dict[str, Any]]:
        # Under the cap in characters, over it in UTF-8 bytes: the gateway's
        # limits are bytes.
        part = hero_part()
        part["current"]["html"] = "é" * (MAX_DESIGN_HTML_BYTES // 2 + 1)
        return [part]

    def big_example(file: str, limit: int) -> list[dict[str, Any]]:
        out = examples()
        out[0][file] = "a" * (limit + 1)
        return out

    reason = {"part": HERO_ID, "file": "index.html", "line": 1, "rule": "written-link", "message": "m"}
    return [
        pytest.param({"ask": "a" * (MAX_DESIGN_ASK_CHARS + 1)}, id="ask"),
        pytest.param({"ask": ""}, id="ask-empty"),
        pytest.param({"rules": "a" * (MAX_DESIGN_RULES_BYTES + 1)}, id="rules"),
        pytest.param(
            {"examples": [dict(e, name=f"{e['name']}-{i}") for i in range(3) for e in examples()]},
            id="examples-count",
        ),
        pytest.param({"examples": big_example("about", MAX_DESIGN_ABOUT_BYTES)}, id="example-about"),
        pytest.param({"examples": big_example("html", MAX_DESIGN_HTML_BYTES)}, id="example-html"),
        pytest.param({"examples": big_example("css", MAX_DESIGN_CSS_BYTES)}, id="example-css"),
        pytest.param({"examples": big_example("js", MAX_DESIGN_JS_BYTES)}, id="example-js"),
        pytest.param(
            {"parts": [hero_part(section_id=f"s-{i}") for i in range(MAX_DESIGN_PARTS + 1)]}, id="parts-count"
        ),
        pytest.param({"parts": big_part("html", MAX_DESIGN_HTML_BYTES)}, id="part-html"),
        pytest.param({"parts": multibyte_part()}, id="part-html-bytes"),
        pytest.param({"parts": big_part("css", MAX_DESIGN_CSS_BYTES)}, id="part-css"),
        pytest.param({"parts": big_part("js", MAX_DESIGN_JS_BYTES)}, id="part-js"),
        pytest.param({"parts": [hero_part(fields=[text(f"f{i}") for i in range(61)])]}, id="fields-count"),
        pytest.param(
            {
                "parts": [
                    hero_part(
                        fields=[
                            {"key": f"g{g}", "kind": "group", "fields": [text(f"f{i}") for i in range(50)]}
                            for g in range(10)
                        ]
                    )
                ]
            },
            id="fields-total",
        ),
        pytest.param({"parts": [hero_part(name="n" * 201)]}, id="part-name"),
        pytest.param({"parts": one_part, "previous": [reason] * (MAX_DESIGN_REASONS + 1)}, id="reasons-count"),
        pytest.param({"previous": [dict(reason, message="m" * 1001)]}, id="reason-message"),
        pytest.param(
            {"pages": [dict(pages()[1], id=f"p-{i}") for i in range(101)] + pages()[:1]}, id="pages-count"
        ),
        pytest.param({"media": [{"id": f"m-{i}", "kind": "image"} for i in range(41)]}, id="media-count"),
        pytest.param({"media": [{"id": "m-1", "kind": "image", "alt": "a" * 1001}]}, id="media-alt"),
        pytest.param({"theme": {f"--mw-x{i}": "1" for i in range(301)}}, id="theme-count"),
        pytest.param({"theme": {"--mw-brand": "a" * 201}}, id="theme-value"),
        pytest.param(
            {"waiting": [{"part": "layout", "html": "a" * (MAX_DESIGN_HTML_BYTES + 1), "css": "", "description": "d"}]},
            id="waiting-html",
        ),
    ]


class TestEveryBoundIsARefusal:
    @pytest.mark.parametrize("overrides", _over_caps())
    def test_over_the_cap_is_refused(self, overrides: dict[str, Any]) -> None:
        with pytest.raises(ValidationError):
            DesignRequest.model_validate(payload(**overrides))

    @staticmethod
    def _fields(total: int) -> list[dict[str, Any]]:
        """`total` fields across two levels: ten lists of 49 entry fields
        (500), then top-level text fields for the rest."""
        groups = [{"key": f"g{g}", "kind": "group", "fields": [text(f"f{i}") for i in range(49)]} for g in range(10)]
        return groups + [text(f"t{i}") for i in range(total - 500)]

    def test_exactly_the_field_cap_across_all_levels_parses(self) -> None:
        assert len(request(parts=[hero_part(fields=self._fields(500))]).parts[0].fields) == 10

    def test_one_field_over_the_cap_across_all_levels_is_refused(self) -> None:
        _refused(payload(parts=[hero_part(fields=self._fields(501))]), "500 fields")

    def test_at_each_byte_cap_parses(self) -> None:
        part = hero_part()
        part["current"] = {
            "html": "a" * MAX_DESIGN_HTML_BYTES,
            "css": "a" * MAX_DESIGN_CSS_BYTES,
            "js": "a" * MAX_DESIGN_JS_BYTES,
        }
        ex = examples()
        ex[0]["about"] = "a" * MAX_DESIGN_ABOUT_BYTES
        req = request(
            parts=[part],
            examples=ex[:MAX_DESIGN_EXAMPLES],
            rules="a" * MAX_DESIGN_RULES_BYTES,
            ask="a" * MAX_DESIGN_ASK_CHARS,
        )
        assert req.parts[0].current is not None
