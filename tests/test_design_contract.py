"""`task: "design"`: the request contract, design-4 (Phase MS-4
`design-drafting`, drafting at the size of a real site).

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
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.howto_generation.contracts import (
    MAX_DESIGN_ABOUT_BYTES,
    MAX_DESIGN_ASK_CHARS,
    MAX_DESIGN_CONTENT_BYTES,
    MAX_DESIGN_CSS_BYTES,
    MAX_DESIGN_DRAFT_PARTS,
    MAX_DESIGN_EXAMPLES,
    MAX_DESIGN_HTML_BYTES,
    MAX_DESIGN_JS_BYTES,
    MAX_DESIGN_OWN_BYTES,
    MAX_DESIGN_PAGES,
    MAX_DESIGN_PARTS,
    MAX_DESIGN_REASONS,
    MAX_DESIGN_RULES_BYTES,
    MAX_DESIGN_STARTING,
    MAX_DESIGN_STARTING_BYTES,
    MAX_DESIGN_WAITING,
    MAX_DESIGN_WAITING_BYTES,
    DesignPartDraft,
    DesignRequest,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "design"

#: Each worked example and the part it designs: the gateway's own `TARGETS`
#: (`rules/examples.spec.ts`).
EXAMPLE_TARGETS: dict[str, tuple[str, str | None]] = {
    "history-timeline": ("section", "custom_code"),
    "pinned-collection-feed": ("section", "collection_feed"),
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


#: The starting design the header and every section without a design of its
#: own start from in these requests: one per (template, variant), by key.
HEADER_START = "header"
FAQ_START = "faq:accordion"


def starting(key: str) -> dict[str, Any]:
    return {"key": key, "html": f'<div class="start" data-start="{key}"></div>', "css": ".start { display: grid; }", "js": None}


def hero_part(**overrides: Any) -> dict[str, Any]:
    """The hero, with a design of its own."""
    part: dict[str, Any] = {
        "part": "section",
        "section_id": HERO_ID,
        "template": "hero_split",
        "variant": "Split left",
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


def faq_part(**overrides: Any) -> dict[str, Any]:
    """The FAQ, with no design of its own: it starts from its template's."""
    part: dict[str, Any] = {
        "part": "section",
        "section_id": FAQ_ID,
        "template": "faq",
        "variant": "Accordion",
        "name": "FAQ",
        "fields": [text("heading"), {"key": "items", "kind": "group", "fields": [text("question"), text("answer")]}],
        "enhancers": ["accordion"],
        "start": FAQ_START,
    }
    part.update(overrides)
    return part


def site_parts() -> list[dict[str, Any]]:
    """The layout (a design of its own), the header (its starting design),
    the footer (neither: it starts from nothing), the hero (its own) and the
    FAQ (its starting design)."""
    return [
        {"part": "layout", "fields": [], "current": {"html": "<div></div>", "css": "", "js": None}},
        {
            "part": "header",
            "fields": copy.deepcopy(HEADER_FIELDS),
            "enhancers": ["header", "announcement"],
            "start": HEADER_START,
        },
        {"part": "footer", "fields": copy.deepcopy(FOOTER_FIELDS)},
        hero_part(),
        faq_part(),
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
        "scope": "site",
        "ask": "Redo our header: logo on the left, the menu in the middle.",
        "rules": rules(),
        "examples": examples(),
        "can_add_sections": True,
        "parts": site_parts(),
        "starting": [starting(HEADER_START), starting(FAQ_START)],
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


MEDIA_ID = "a1b2c3d4-0000-4000-8000-00000000000a"


def new_draft(key: str, *, page: str = HOME, after: str | None = HERO_ID, **overrides: Any) -> dict[str, Any]:
    """A new Custom code section, as an answer (and a waiting draft) holds one."""
    draft: dict[str, Any] = {
        "part": "section",
        "new_section": {"key": key, "page_id": page, "after": after, "name": key.title()},
        "html": '<div><p data-mw-field="title" data-mw-kind="text"></p></div>',
        "css": "",
        "description": f"The {key} section.",
    }
    draft.update(overrides)
    return draft


class TestTheRequest:
    def test_a_whole_site_request_with_every_worked_example_parses(self) -> None:
        req = request()
        assert req.scope == "site" and req.can_add_sections is True
        assert [p.part for p in req.parts] == ["layout", "header", "footer", "section", "section"]
        assert [e.name for e in req.examples] == sorted(EXAMPLE_TARGETS)
        assert req.parts[3].fields[3].fields[0].key == "text"
        assert req.theme["--mw-brand"] == "#1d4ed8"
        assert req.timeout_seconds is None

    def test_a_part_is_a_summary_that_carries_a_design_only_when_it_has_its_own(self) -> None:
        layout, header, footer, hero, faq = request().parts
        assert layout.current is not None and layout.start is None
        assert header.current is None and header.start == HEADER_START
        assert footer.current is None and footer.start is None
        assert hero.current is not None and hero.variant == "Split left"
        assert faq.current is None and faq.start == FAQ_START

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
            lambda b: b["starting"][0].update(extra=1),
            lambda b: b["examples"][0].update(extra=1),
            lambda b: b["pages"][0]["sections"][0].update(extra=1),
            lambda b: b["media"][0].update(extra=1),
            lambda b: b.update(waiting=[dict(new_draft("story"), extra=1)]),
            lambda b: b.update(waiting=[new_draft("story", new_section={**new_draft("story")["new_section"], "extra": 1})]),
            lambda b: b.update(
                waiting=[
                    new_draft(
                        "story",
                        new_section={**new_draft("story")["new_section"], "content": {"photo": {"media": MEDIA_ID, "extra": 1}}},
                    )
                ]
            ),
        ):
            body = payload()
            mutate(body)
            _refused(body, "Extra inputs are not permitted")

    def test_a_section_part_needs_its_id_and_type_and_a_site_part_takes_neither(self) -> None:
        _refused(payload(parts=[hero_part(section_id=None)]), "section_id")
        _refused(payload(parts=[hero_part(template=None)]), "template")
        header = {"part": "header", "section_id": HERO_ID, "fields": []}
        _refused(payload(parts=[header]), "section_id")
        _refused(payload(parts=[{"part": "header", "variant": "Wide", "fields": []}]), "variant")

    def test_a_part_named_twice_is_refused(self) -> None:
        _refused(payload(parts=[hero_part(), hero_part()]), "more than once")
        layout = {"part": "layout", "fields": []}
        _refused(payload(parts=[layout, copy.deepcopy(layout)]), "more than once")

    def test_a_section_whose_id_is_header_is_not_the_header(self) -> None:
        # The scope key is (part, section_id): a section id never stands in
        # for a site part, so both are in scope at once.
        header = site_parts()[1]
        req = request(parts=[header, hero_part(section_id="header")])
        assert [(p.part, p.section_id) for p in req.parts] == [("header", None), ("section", "header")]
        waiting = {"part": "header", "html": "<div></div>", "css": "", "description": "d"}
        _refused(payload(parts=[hero_part(section_id="header")], waiting=[waiting]), "not in scope")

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

    def test_the_scope_and_whether_sections_can_be_added_are_required(self) -> None:
        for key in ("scope", "can_add_sections"):
            body = payload()
            del body[key]
            _refused(body, key)
        _refused(payload(scope="pages"), "scope")


class TestStartingDesigns:
    def test_a_part_refers_to_a_starting_design_sent_once(self) -> None:
        twin = faq_part(section_id="7d1c2b3a-0000-4000-8000-000000000009")
        req = request(parts=[faq_part(), twin])
        assert [p.start for p in req.parts] == [FAQ_START, FAQ_START]
        assert [s.key for s in req.starting] == [HEADER_START, FAQ_START]

    def test_a_part_with_its_own_design_and_a_starting_one_is_refused(self) -> None:
        _refused(payload(parts=[hero_part(start=FAQ_START)]), "its own design or a starting one")

    def test_a_starting_design_that_is_not_sent_is_refused(self) -> None:
        _refused(payload(parts=[faq_part(start="faq:missing")]), "starting design that is not sent")

    def test_a_starting_design_sent_twice_is_refused(self) -> None:
        _refused(payload(starting=[starting(FAQ_START), starting(FAQ_START)]), "more than once")

    def test_an_empty_starting_list_parses_when_no_part_refers_to_one(self) -> None:
        assert request(parts=[hero_part()], starting=[]).starting == []


class TestTheScope:
    def test_a_part_scope_request_is_one_part_and_no_page(self) -> None:
        req = request(scope="part", parts=[hero_part()], pages=[])
        assert (req.scope, len(req.parts), req.pages) == ("part", 1, [])
        _refused(payload(scope="part", parts=[hero_part()]), "one part and no page")
        _refused(payload(scope="part", parts=[hero_part(), faq_part()], pages=[]), "one part and no page")

    def test_a_page_scope_request_is_one_page_and_its_own_sections(self) -> None:
        home = pages()[:1]
        req = request(scope="page", pages=home)
        assert req.scope == "page" and [p.id for p in req.pages] == [HOME]
        _refused(payload(scope="page"), "one page")
        stray = hero_part(section_id="7d1c2b3a-0000-4000-8000-0000000000ee")
        _refused(payload(scope="page", pages=home, parts=[stray]), "not on its page")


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

    def test_a_waiting_new_section_is_known_by_its_key_and_placed_after_an_anchor(self) -> None:
        first = new_draft("story", after=HERO_ID)
        second = new_draft("team", after="new:story")
        top = new_draft("intro", page=ABOUT, after=None)
        req = request(waiting=[first, second, top])
        news = [w.new_section for w in req.waiting]
        assert [(n.key, n.after) for n in news if n is not None] == [
            ("story", HERO_ID),
            ("team", "new:story"),
            ("intro", None),
        ]
        reason = {"part": "new:team", "file": "index.html", "line": 1, "rule": "written-link", "message": "m"}
        assert request(waiting=[first, second], previous=[reason]).previous[0].part == "new:team"

    def test_a_waiting_new_section_key_used_twice_is_refused(self) -> None:
        _refused(payload(waiting=[new_draft("story"), new_draft("story", after=None)]), "key more than once")

    @pytest.mark.parametrize("key", ["Story", "1story", "a" * 41, "new:story", ""])
    def test_a_new_section_key_is_lowercase_words(self, key: str) -> None:
        _refused(payload(waiting=[new_draft("story", new_section={**new_draft("story")["new_section"], "key": key})]), "key")

    @pytest.mark.parametrize("after", ["new:", "new:Story", "story team", "x" * 65])
    def test_an_anchor_is_a_section_id_or_a_new_sections_key(self, after: str) -> None:
        _refused(payload(waiting=[new_draft("story", after=after)]), "after")

    def test_a_waiting_draft_of_a_part_not_in_scope_is_refused(self) -> None:
        _refused(payload(parts=[hero_part()], waiting=[self._draft(section_id=FAQ_ID)]), "not in scope")
        _refused(payload(parts=[hero_part()], waiting=[self._draft(part="header", section_id=None)]), "not in scope")
        _refused(payload(waiting=[new_draft("story", page="5a5a5a5a-0000-4000-8000-0000000000ff")]), "not in scope")

    def test_a_section_draft_names_its_section_or_a_new_one_never_both(self) -> None:
        new = {"key": "story", "page_id": ABOUT, "after": None, "name": "Our story"}
        _refused(payload(waiting=[self._draft(new_section=new)]), "exactly one")
        _refused(payload(waiting=[self._draft(section_id=None)]), "exactly one")


class TestANewSectionsContent:
    def _with(self, content: Any) -> dict[str, Any]:
        draft = new_draft("story")
        draft["new_section"]["content"] = content
        return payload(waiting=[draft])

    def test_text_media_and_a_list_of_entries_parse(self) -> None:
        content = {
            "title": "Our story",
            "photo": {"media": MEDIA_ID},
            "events": [{"year": "1998", "photo": {"media": MEDIA_ID}}, {"year": "2004"}],
        }
        req = DesignRequest.model_validate(self._with(content))
        held = req.waiting[0].new_section
        assert held is not None and held.content["title"] == "Our story"
        assert DesignPartDraft.model_validate(req.waiting[0].model_dump()).new_section == held

    def test_content_defaults_to_none_given(self) -> None:
        held = request(waiting=[new_draft("story")]).waiting[0].new_section
        assert held is not None and held.content == {}

    @pytest.mark.parametrize(
        "content",
        [
            pytest.param({"bad key": "x"}, id="key"),
            pytest.param({"title": "a" * 4001}, id="text-chars"),
            pytest.param({"title": 7}, id="number"),
            pytest.param({"photo": {"media": "not an id!"}}, id="media-id"),
            pytest.param({"events": [{"inner": [{"x": "y"}]}]}, id="list-in-a-list"),
            pytest.param({"events": [{"year": "1"}] * 51}, id="entries"),
            pytest.param({f"f{i}": "x" for i in range(61)}, id="values"),
            pytest.param({f"f{i}": "é" * 2000 for i in range(17)}, id="bytes"),
        ],
    )
    def test_content_out_of_shape_or_over_a_bound_is_refused(self, content: Any) -> None:
        with pytest.raises(ValidationError):
            DesignRequest.model_validate(self._with(content))

    def test_content_exactly_at_its_byte_cap_parses_and_one_byte_more_is_refused(self) -> None:
        def size(content: dict[str, Any]) -> int:
            return len(json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

        content: dict[str, Any] = {f"k{i:02d}": "a" * 4000 for i in range(16)}
        content["last"] = ""
        content["last"] = "a" * (MAX_DESIGN_CONTENT_BYTES - size(content))
        assert size(content) == MAX_DESIGN_CONTENT_BYTES
        assert DesignRequest.model_validate(self._with(content))
        content["last"] += "a"
        with pytest.raises(ValidationError):
            DesignRequest.model_validate(self._with(content))

    def test_a_part_that_is_not_new_takes_no_content(self) -> None:
        # Content belongs to a new section, so there is nowhere else to put it.
        draft = self._draft_with_content()
        _refused(payload(waiting=[draft]), "Extra inputs are not permitted")

    @staticmethod
    def _draft_with_content() -> dict[str, Any]:
        return {"part": "section", "section_id": HERO_ID, "html": "", "css": "", "description": "d", "content": {}}


class TestTheTimeout:
    def test_the_gateways_timeout_parses_within_its_bounds(self) -> None:
        assert request(timeout_seconds=480).timeout_seconds == 480
        assert request(timeout_seconds=60).timeout_seconds == 60
        assert request(timeout_seconds=900).timeout_seconds == 900
        _refused(payload(timeout_seconds=59), "timeout_seconds")
        _refused(payload(timeout_seconds=901), "timeout_seconds")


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

    def own_designs_over_bytes() -> list[dict[str, Any]]:
        # Each design under every file cap; together one byte over.
        each = MAX_DESIGN_HTML_BYTES + MAX_DESIGN_CSS_BYTES + MAX_DESIGN_JS_BYTES
        count, rest = divmod(MAX_DESIGN_OWN_BYTES + 1, each)
        parts = []
        for i in range(count + 1):
            files = {"html": "a" * MAX_DESIGN_HTML_BYTES, "css": "a" * MAX_DESIGN_CSS_BYTES, "js": "a" * MAX_DESIGN_JS_BYTES}
            if i == count:
                files = {"html": "a" * rest, "css": "", "js": None}
            parts.append(hero_part(section_id=f"s-{i}", current=files))
        return parts

    def starting_over_bytes() -> list[dict[str, Any]]:
        each = MAX_DESIGN_HTML_BYTES + MAX_DESIGN_CSS_BYTES + MAX_DESIGN_JS_BYTES
        count, rest = divmod(MAX_DESIGN_STARTING_BYTES + 1, each)
        out = [
            {"key": f"k{i}", "html": "a" * MAX_DESIGN_HTML_BYTES, "css": "a" * MAX_DESIGN_CSS_BYTES, "js": "a" * MAX_DESIGN_JS_BYTES}
            for i in range(count)
        ]
        return out + [{"key": "last", "html": "a" * rest, "css": "", "js": None}]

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
            {"parts": [faq_part(section_id=f"s-{i}") for i in range(MAX_DESIGN_PARTS + 1)]}, id="parts-count"
        ),
        pytest.param({"parts": big_part("html", MAX_DESIGN_HTML_BYTES)}, id="part-html"),
        pytest.param({"parts": multibyte_part()}, id="part-html-bytes"),
        pytest.param({"parts": big_part("css", MAX_DESIGN_CSS_BYTES)}, id="part-css"),
        pytest.param({"parts": big_part("js", MAX_DESIGN_JS_BYTES)}, id="part-js"),
        pytest.param({"parts": own_designs_over_bytes()}, id="own-designs-bytes"),
        pytest.param(
            {"starting": [starting(f"k{i}") for i in range(MAX_DESIGN_STARTING + 1)], "parts": one_part},
            id="starting-count",
        ),
        pytest.param({"starting": starting_over_bytes(), "parts": one_part}, id="starting-bytes"),
        pytest.param({"starting": [dict(starting(FAQ_START), html="a" * (MAX_DESIGN_HTML_BYTES + 1))]}, id="starting-html"),
        pytest.param({"starting": [starting("Bad key")], "parts": one_part}, id="starting-key"),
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
        pytest.param({"parts": [hero_part(variant="v" * 101)]}, id="part-variant"),
        pytest.param({"parts": one_part, "previous": [reason] * (MAX_DESIGN_REASONS + 1)}, id="reasons-count"),
        pytest.param({"previous": [dict(reason, message="m" * 1001)]}, id="reason-message"),
        pytest.param(
            {"pages": [dict(pages()[1], id=f"p-{i}") for i in range(MAX_DESIGN_PAGES + 1)] + pages()[:1]},
            id="pages-count",
        ),
        pytest.param({"media": [{"id": f"m-{i}", "kind": "image"} for i in range(41)]}, id="media-count"),
        pytest.param({"media": [{"id": "m-1", "kind": "image", "alt": "a" * 1001}]}, id="media-alt"),
        pytest.param({"theme": {f"--mw-x{i}": "1" for i in range(301)}}, id="theme-count"),
        pytest.param({"theme": {"--mw-brand": "a" * 201}}, id="theme-value"),
        pytest.param(
            {"waiting": [{"part": "layout", "html": "a" * (MAX_DESIGN_HTML_BYTES + 1), "css": "", "description": "d"}]},
            id="waiting-html",
        ),
        pytest.param(
            {"waiting": [new_draft(f"n{i}", after=None) for i in range(MAX_DESIGN_WAITING + 1)]}, id="waiting-count"
        ),
    ]


class TestEveryBoundIsARefusal:
    @pytest.mark.parametrize("overrides", _over_caps())
    def test_over_the_cap_is_refused(self, overrides: dict[str, Any]) -> None:
        with pytest.raises(ValidationError):
            DesignRequest.model_validate(payload(**overrides))

    def test_the_caps_are_these(self) -> None:
        # The numbers the gateway mirrors (design-4): stated here so a change
        # to one is a change to the contract, not a quiet drift.
        assert (MAX_DESIGN_PARTS, MAX_DESIGN_DRAFT_PARTS, MAX_DESIGN_PAGES, MAX_DESIGN_WAITING) == (400, 6, 100, 40)
        assert (MAX_DESIGN_OWN_BYTES, MAX_DESIGN_STARTING, MAX_DESIGN_STARTING_BYTES) == (8 << 20, 120, 4 << 20)
        assert MAX_DESIGN_CONTENT_BYTES == 64 << 10
        assert MAX_DESIGN_WAITING_BYTES == 8 << 20

    def test_the_waiting_draft_at_its_byte_cap_parses_and_one_byte_over_is_refused(self) -> None:
        # The waiting draft's files together, as for the parts' own designs:
        # forty drafts at every file cap would be ten MiB.
        each = MAX_DESIGN_HTML_BYTES + MAX_DESIGN_CSS_BYTES + MAX_DESIGN_JS_BYTES
        full = {"html": "a" * MAX_DESIGN_HTML_BYTES, "css": "a" * MAX_DESIGN_CSS_BYTES, "js": "a" * MAX_DESIGN_JS_BYTES}
        count = MAX_DESIGN_WAITING_BYTES // each
        at = [new_draft(f"n{i}", after=None, **full) for i in range(count)]
        assert count * each == MAX_DESIGN_WAITING_BYTES and count < MAX_DESIGN_WAITING
        assert len(request(waiting=at).waiting) == count
        over = at + [new_draft("last", after=None, html="a")]
        _refused(payload(waiting=over), f"the waiting draft is over {MAX_DESIGN_WAITING_BYTES} bytes")

    def test_exactly_four_hundred_parts_parse(self) -> None:
        parts = [faq_part(section_id=f"s-{i}") for i in range(MAX_DESIGN_PARTS)]
        assert len(request(parts=parts).parts) == MAX_DESIGN_PARTS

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
            starting=[],
        )
        assert req.parts[0].current is not None

    def test_own_designs_exactly_at_their_byte_cap_parse(self) -> None:
        each = MAX_DESIGN_HTML_BYTES + MAX_DESIGN_CSS_BYTES + MAX_DESIGN_JS_BYTES
        count = MAX_DESIGN_OWN_BYTES // each
        files = {"html": "a" * MAX_DESIGN_HTML_BYTES, "css": "a" * MAX_DESIGN_CSS_BYTES, "js": "a" * MAX_DESIGN_JS_BYTES}
        parts = [hero_part(section_id=f"s-{i}", current=dict(files)) for i in range(count)]
        assert count * each == MAX_DESIGN_OWN_BYTES
        assert len(request(parts=parts, starting=[]).parts) == count
