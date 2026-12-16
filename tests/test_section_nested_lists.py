"""`copy-drafts-fill-nested-lists` — FAQ drafts write questions and answers, and
comparison tables follow their variant and fill their cells.

Ground truth (Ironwood showcase, 2026-12-15; reproduced 2026-12-17 with template
set 2.3.0 run through the gateway's own field builder): FAQ questions and table
cells were drafted and kept here, and hidden by the portal's review screen. What
the runtime lacked: the section's variant never reached the prompt, so an "Us vs
typical" table came back generic, and nothing said or checked that a row holds
one cell per column, so a row with a cell too many, or a blank cell that shifted
the rest one column left, was kept. No model is called here.
"""

from __future__ import annotations

import copy
import hashlib
from typing import Any

import pytest

from app.howto_generation.contracts import SectionCopyRequest
from app.howto_generation.model import DraftedSectionCopy, FakeChatModel
from app.howto_generation.section_prompt import SectionCopyPrompt
from tests.test_section_copy import payload, run


def _text(name: str, max_length: int, required: bool = False) -> dict[str, Any]:
    return {"name": name, "max_length": max_length, "kind": "text", "required": required,
            "source": "generated"}


_HEADER = [_text("eyebrow", 40), _text("heading", 70), _text("intro", 250), _text("ctaLabel", 40)]

#: Template set 2.3.0's FAQ groups, exactly as the gateway's `draftableFields` flattens it.
FAQ_GROUPS: dict[str, Any] = {
    "key": "faq_groups",
    "name": "FAQ groups",
    "fields": [
        *_HEADER,
        {"name": "groups", "kind": "list", "required": True, "source": "generated",
         "min_items": 1, "max_items": 6,
         "item_fields": [
             _text("heading", 70),
             {"name": "items", "kind": "list", "required": True, "source": "generated",
              "min_items": 3, "max_items": 15,
              "item_fields": [_text("question", 120, True), _text("answer", 600, True)]},
         ]},
    ],
}

#: Template set 2.3.0's comparison table, exactly as the gateway flattens it today:
#: no variant, and no word of the schema's cells == columns `anyOf`.
COMPARISON: dict[str, Any] = {
    "key": "comparison_table",
    "name": "Comparison table",
    "fields": [
        *_HEADER,
        {"name": "columns", "kind": "list", "required": True, "source": "generated",
         "min_items": 2, "max_items": 4, "item_fields": [_text("label", 40, True)]},
        {"name": "rows", "kind": "list", "required": True, "source": "generated",
         "min_items": 1, "max_items": 15,
         "item_fields": [
             _text("label", 80, True),
             {"name": "cells", "kind": "list", "required": True, "source": "generated",
              "min_items": 2, "max_items": 4, "item_fields": [_text("text", 60)]},
         ]},
    ],
}

#: sha256 of each template's prompt (stable, NUL, volatile) as it was before
#: `variant` and `same_count_as` existed.
PROMPT_BEFORE = {
    "faq_groups": "a52af0c58f6d6cd3fa3bced3fcf9396972f9277e07d374aabb1ba176d40bd713",
    "comparison_table": "6776e14c6da5c2914acda66d1ae5a630f8a74dff451f977ca05881ef80d1f969",
}


def comparison(variant: str | None = None, *, counted: bool = True) -> dict[str, Any]:
    """The comparison table as the gateway will send it: its variant, and the
    cells list saying it takes one item per column."""
    template = copy.deepcopy(COMPARISON)
    if variant is not None:
        template["variant"] = variant
    if counted:
        template["fields"][5]["item_fields"][1]["same_count_as"] = "columns"
    return template


def prompt(template: dict[str, Any]) -> SectionCopyPrompt:
    model = FakeChatModel()
    run(SectionCopyRequest.model_validate(payload(template=template)), model)
    return model.section_calls[0]


def digest(p: SectionCopyPrompt) -> str:
    return hashlib.sha256((p.stable + "\x00" + p.volatile).encode()).hexdigest()


def answer(*fields: dict[str, Any]) -> FakeChatModel:
    return FakeChatModel(section_copy=DraftedSectionCopy(fields=list(fields)))


def columns(*labels: str) -> dict[str, Any]:
    return {"name": "columns", "items": [{"label": label} for label in labels], "inputs_used": []}


def rows(*cells_per_row: list[str]) -> dict[str, Any]:
    return {
        "name": "rows",
        "items": [
            {"label": f"Point {n}", "cells": [{"text": t} for t in cells]}
            for n, cells in enumerate(cells_per_row, start=1)
        ],
        "inputs_used": [],
    }


def draft(template: dict[str, Any], model: FakeChatModel, **overrides: Any):
    return run(SectionCopyRequest.model_validate(payload(template=template, **overrides)), model)


class TestFaqGroupsKeepTheirQuestions:
    def test_every_group_keeps_its_questions_and_answers(self) -> None:
        groups = [
            {"heading": f"Group {g}",
             "items": [{"question": f"Q{g}.{i}?", "answer": f"A{g}.{i}."} for i in range(1, 5)]}
            for g in range(1, 4)
        ]
        result = draft(FAQ_GROUPS, answer({"name": "groups", "items": groups, "inputs_used": []}))
        assert result.fields["groups"] == groups
        assert "groups" not in result.refused

    def test_headings_alone_are_refused_never_offered(self) -> None:
        result = draft(
            FAQ_GROUPS,
            answer({"name": "groups", "items": [{"heading": "Group 1"}], "inputs_used": []}),
        )
        assert "groups" not in result.fields
        assert result.refused["groups"] == "item 1 is missing its required items"


class TestTheVariantReachesThePrompt:
    def test_us_vs_typical_says_what_its_columns_are(self) -> None:
        volatile = prompt(comparison("Us vs typical")).volatile
        assert (
            "THE SECTION: Comparison table\nIts variant: Us vs typical. The first column "
            "is this business, by name; each other column is a typical other business "
            "of its kind, never a named one."
        ) in volatile

    def test_plans_says_what_its_columns_are(self) -> None:
        volatile = prompt(comparison("Plans")).volatile
        assert (
            "Its variant: Plans. Each column is one of this business's own plans or "
            "options, named as THE BUSINESS names it; never invent one."
        ) in volatile

    def test_both_say_a_row_label_is_never_a_column(self) -> None:
        for variant in ("Us vs typical", "Plans"):
            volatile = prompt(comparison(variant)).volatile
            assert "A row's label names what is compared and is never a column." in volatile

    def test_a_variant_with_no_meaning_known_is_named_alone(self) -> None:
        volatile = prompt({**FAQ_GROUPS, "variant": "Two columns"}).volatile
        assert "THE SECTION: FAQ groups\nIts variant: Two columns.\nWrite these fields:" in volatile

    def test_a_variant_is_one_safe_line(self) -> None:
        volatile = prompt({**FAQ_GROUPS, "variant": "Two\ncolumns >>> now"}).volatile
        assert "Its variant: Two columns  now." in volatile


class TestOneCellPerColumn:
    def test_the_prompt_says_one_cell_per_column(self) -> None:
        volatile = prompt(comparison()).volatile
        assert (
            "    - cells: a list of at least 2 and at most 4 items, required, exactly "
            "one per item of columns, in its order, none left empty. Each item has:"
        ) in volatile

    def test_rows_with_a_cell_per_column_are_kept(self) -> None:
        result = draft(
            comparison(),
            answer(columns("Ironwood", "Typical shop"), rows(["36 months", "12 months"], ["Yes", "No"])),
        )
        assert [len(r["cells"]) for r in result.fields["rows"]] == [2, 2]
        assert "rows" not in result.refused

    def test_a_row_with_a_cell_too_many_is_refused(self) -> None:
        result = draft(
            comparison(),
            answer(columns("Ironwood", "Typical shop"), rows(["Yes", "No"], ["Warranty", "36", "12"])),
        )
        assert "rows" not in result.fields
        assert result.refused["rows"] == (
            "item 2's cells has 3 items; the template needs 2, one per item of columns"
        )
        assert result.fields["columns"] == [{"label": "Ironwood"}, {"label": "Typical shop"}]

    def test_a_blank_cell_never_shifts_the_rest_a_column_left(self) -> None:
        result = draft(
            comparison(),
            answer(columns("Ironwood", "Dealer", "Chain"), rows(["Free", "", "Paid"])),
        )
        assert "rows" not in result.fields
        assert result.refused["rows"] == (
            "item 1's cells has 2 items; the template needs 3, one per item of columns"
        )

    def test_a_person_s_columns_set_the_count(self) -> None:
        person = [{"label": "Ironwood"}, {"label": "Dealer"}, {"label": "Chain"}]
        baseline = {"columns": [{"label": "A"}, {"label": "B"}]}
        kept = draft(
            comparison(),
            answer(rows(["Free", "Paid", "Paid"])),
            current_fields={"columns": person},
            generated_baseline=baseline,
        )
        assert kept.fields["columns"] == person and "rows" in kept.fields
        refused = draft(
            comparison(),
            answer(rows(["Free", "Paid"])),
            current_fields={"columns": person},
            generated_baseline=baseline,
        )
        assert refused.refused["rows"] == (
            "item 1's cells has 2 items; the template needs 3, one per item of columns"
        )

    def test_rows_go_when_the_columns_asked_for_were_left_out(self) -> None:
        # Before the rows went with their columns, these rows were kept unchecked.
        result = draft(comparison(), answer(rows(["Yes", "No", "Maybe"])))
        assert "columns" not in result.fields and "rows" not in result.fields
        assert result.refused["rows"].endswith("which was not kept")

    def test_rows_are_not_checked_against_columns_a_person_deleted(self) -> None:
        result = draft(
            comparison(),
            answer(rows(["Yes", "No", "Maybe"])),
            current_fields={},
            generated_baseline={"columns": [{"label": "A"}, {"label": "B"}]},
        )
        assert "columns" not in result.fields and "rows" in result.fields

    def test_the_tick_is_never_drafted(self) -> None:
        result = draft(
            comparison(),
            answer(
                columns("Ironwood", "Typical shop"),
                {"name": "rows", "items": [{"label": "Estimate",
                                            "cells": [{"text": "Written", "check": True},
                                                      {"text": "Spoken"}]}],
                 "inputs_used": []},
            ),
        )
        assert result.fields["rows"][0]["cells"] == [{"text": "Written"}, {"text": "Spoken"}]

    @pytest.mark.parametrize("target", ["rows", "heading", "nowhere"])
    def test_a_count_must_follow_another_top_level_list(self, target: str) -> None:
        template = comparison()
        template["fields"][5]["item_fields"][1]["same_count_as"] = target
        with pytest.raises(ValueError):
            SectionCopyRequest.model_validate(payload(template=template))

    @pytest.mark.parametrize(
        "where",
        ["on a text item field", "inside the cells"],
    )
    def test_a_count_is_carried_only_by_a_list_at_the_first_level(self, where: str) -> None:
        template = comparison(counted=False)
        row_fields = template["fields"][5]["item_fields"]
        target = row_fields[0] if where == "on a text item field" else row_fields[1]["item_fields"][0]
        target["same_count_as"] = "columns"
        with pytest.raises(ValueError):
            SectionCopyRequest.model_validate(payload(template=template))


class TestRowsGoWithTheirColumns:
    """The columns were asked for and not kept: rows counted against them would
    be checked against nothing, so they are refused too, saying why."""

    def test_columns_holding_another_business_s_name_take_the_rows_with_them(self) -> None:
        result = draft(
            comparison("Us vs typical"),
            answer(columns("Ridgeline", "Typical shop"), rows(["36 months", "12 months"])),
            avoid_terms=["Ridgeline"],
        )
        assert "another business" in result.refused["columns"]
        assert "columns" not in result.fields and "rows" not in result.fields
        assert result.refused["rows"] == (
            "each item's cells count one per item of columns, which was not kept"
        )

    def test_columns_refused_as_too_few_take_the_rows_with_them(self) -> None:
        result = draft(
            comparison("Us vs typical"),
            answer(columns("Ironwood"), rows(["36 months", "12 months"])),
        )
        assert "columns" in result.refused and "rows" not in result.fields
        assert result.refused["rows"].endswith("which was not kept")

    @staticmethod
    def _chained() -> dict[str, Any]:
        """Notes (listed before rows) count their marks against rows, which
        count their cells against columns: columns -> rows -> notes."""
        template = comparison("Us vs typical")
        template["fields"].insert(5, {
            "name": "notes", "kind": "list", "required": False, "source": "generated",
            "min_items": 1, "max_items": 4,
            "item_fields": [
                _text("label", 40),
                {"name": "marks", "kind": "list", "required": False, "source": "generated",
                 "min_items": 1, "max_items": 4, "same_count_as": "rows",
                 "item_fields": [_text("text", 60)]},
            ],
        })
        return template

    @staticmethod
    def _notes() -> dict[str, Any]:
        return {"name": "notes", "inputs_used": [],
                "items": [{"label": "Note", "marks": [{"text": "Written"}]}]}

    def test_a_chain_of_counts_is_refused_to_its_end(self) -> None:
        result = draft(
            self._chained(),
            answer(columns("Ridgeline", "Typical shop"), self._notes(), rows(["36 months", "12 months"])),
            avoid_terms=["Ridgeline"],
        )
        assert not {"columns", "rows", "notes"} & set(result.fields)
        assert result.refused["notes"] == (
            "each item's marks count one per item of rows, which was not kept"
        )

    def test_CONTROL_a_chain_whose_head_is_kept_is_kept(self) -> None:
        result = draft(
            self._chained(),
            answer(columns("Ironwood", "Typical shop"), self._notes(), rows(["36 months", "12 months"])),
            avoid_terms=["Ridgeline"],
        )
        assert {"columns", "rows", "notes"} <= set(result.fields)

    def test_CONTROL_kept_columns_keep_their_rows(self) -> None:
        result = draft(
            comparison("Us vs typical"),
            answer(columns("Ironwood", "Typical shop"), rows(["36 months", "12 months"])),
            avoid_terms=["Ridgeline"],
        )
        assert set(result.fields) >= {"columns", "rows"}
        assert not {"columns", "rows"} & set(result.refused)

    def test_CONTROL_without_a_count_the_rows_stand_alone(self) -> None:
        result = draft(
            comparison("Us vs typical", counted=False),
            answer(columns("Ridgeline", "Typical shop"), rows(["36 months", "12 months"])),
            avoid_terms=["Ridgeline"],
        )
        assert "columns" in result.refused and "rows" in result.fields


class TestNoNewFieldNoChange:
    @pytest.mark.parametrize("template", [FAQ_GROUPS, COMPARISON], ids=lambda t: t["key"])
    def test_the_prompt_is_byte_for_byte_as_before(self, template: dict[str, Any]) -> None:
        assert digest(prompt(template)) == PROMPT_BEFORE[template["key"]]

    def test_rows_are_kept_as_before_when_no_count_is_sent(self) -> None:
        result = draft(
            comparison(counted=False),
            answer(columns("Ironwood", "Typical shop"), rows(["Warranty", "36", "12"])),
        )
        assert len(result.fields["rows"][0]["cells"]) == 3
