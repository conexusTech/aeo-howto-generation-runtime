"""The wire contract: what the gateway sends, what this runtime answers with.

snake_case throughout, matching the gateway's runtime-context endpoint
(`RuntimeContextDto` in aeo-backend) — that payload is already snake_case
precisely because Python consumes it, and a second convention here would mean a
transform layer whose only job is to undo a decision someone already made.

**Everything inbound is `extra="ignore"`.** The gateway's context DTO gains
fields regularly (`known_companies`, `pipeline` and `type` all arrived after the
first consumer shipped), and a runtime that rejects an unknown key turns every
additive gateway change into an outage in a repo nobody touched.

**The one exception is outbound.** `GenerationResponse` is `extra="forbid"`:
this runtime OWNS its response shape, so an unexpected key there is our own bug
and should fail loudly rather than reach a gateway that will ignore it.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SerializeAsAny,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)

SectionType = Literal["intro", "step", "tip", "outro"]

_INBOUND = ConfigDict(extra="ignore")
_OUTBOUND = ConfigDict(extra="forbid")
#: Inbound, refusing unknown keys. The top level of a `campaign_email`
#: request, and every object of a `talk_track` request, use it, because those
#: contracts say so; see `CampaignEmailRequest` and `TalkTrackRequest`.
_INBOUND_STRICT = ConfigDict(extra="forbid")


class Section(BaseModel):
    """Mirrors `HowtoArticleSection` in aeo-backend. The gateway writes the
    rows; we only ever propose them, so this is a proposal shape rather than a
    persistence shape."""

    model_config = _INBOUND

    type: SectionType
    #: 1-based and contiguous when it leaves here. The gateway re-numbers on
    #: write anyway; matching its invariant means a diff between what we
    #: proposed and what was stored is a real difference rather than a
    #: numbering artefact.
    position: int
    heading: str
    body_md: str
    image_asset_key: str | None = None
    image_alt: str | None = None


class TemplateSlot(BaseModel):
    model_config = _INBOUND

    name: str
    description: str | None = None
    required: bool = False


class Template(BaseModel):
    """The library template being generated from — `howto_templates`, global and
    SU-managed. Sent whole rather than by id: this runtime has no database."""

    model_config = _INBOUND

    id: str | None = None
    service_key: str
    vertical: str
    title: str
    description: str | None = None
    sections: list[Section] = Field(default_factory=list)
    slots: list[TemplateSlot] = Field(default_factory=list)


class CorpusArticle(BaseModel):
    """One published sibling to compare against (HOW-4.4).

    WARNING: cross-tenant by design, and the only cross-tenant data in the
    payload. The nearest neighbour of a shop's article is another shop's
    article from the same template — that is the entire point of the
    measurement. The gateway assembles this list under SU context and sends
    body text only: no shop name, no host, no tenant id. `organization_id` is
    carried because the stored record needs a neighbour reference, and because
    a comparison against the org's OWN earlier article has to be excludable.
    """

    model_config = _INBOUND

    article_id: str
    organization_id: str
    #: Section bodies joined. Already free of renderer chrome by construction —
    #: nav, header and footer live in the renderer, never in an article row.
    body: str


#: The jobs `POST /invocations` does. `article` is the default so every
#: request written before `section_copy` existed means exactly what it meant.
Task = Literal[
    "article",
    "section_copy",
    "campaign_email",
    "talk_track",
    "customer_message",
    "review_reply",
    "design",
]


class GenerationRequest(BaseModel):
    model_config = _INBOUND

    #: Only ever `article` here. A `section_copy` body is parsed as a
    #: `SectionCopyRequest` instead (the server dispatches on this field), so
    #: an article request can never be mistaken for one and vice versa.
    task: Literal["article"] = "article"
    operation: Literal["generate", "regenerate"] = "generate"
    template: Template
    #: The gateway's runtime-context payload, passed through verbatim. Read
    #: defensively in `context.py`; every field in it is optional in practice.
    context: dict[str, Any] = Field(default_factory=dict)

    # --- regenerate only ---------------------------------------------------
    #: The article as it stands now, human edits included.
    current_article: list[Section] | None = None
    #: What generation last produced for this article, before any human touched
    #: it. Without it an edit cannot be distinguished from generated copy — see
    #: `regenerate.py` for why that makes `discard` a refusal rather than a
    #: best effort.
    generated_baseline: list[Section] | None = None
    edit_policy: Literal["preserve", "discard"] = "preserve"

    # --- similarity --------------------------------------------------------
    corpus: list[CorpusArticle] = Field(default_factory=list)
    #: Text blocks the caller declares as furniture, removed before shingling.
    #: Empty is the normal case; see `similarity.py`.
    chrome_blocks: list[str] = Field(default_factory=list)


class SlotResolution(BaseModel):
    """What HOW-4.2 did with each slot, and why. The why is the point.

    A reviewer looking at an article with no pricing section needs to tell "the
    shop has no pricing on file" from "the generator dropped it", and those two
    produce identical output. This is the only place that distinction survives.
    """

    model_config = _OUTBOUND

    resolved: dict[str, str] = Field(default_factory=dict)
    #: name -> the context path the value came from, e.g. `organization.name`.
    #: A `derived:` prefix marks a value inferred rather than read (`slots.py`).
    provenance: dict[str, str] = Field(default_factory=dict)
    #: Declared by the template, no value available. The section is omitted.
    omitted: list[str] = Field(default_factory=list)
    #: Refused on principle even when something plausible sits nearby: pricing.
    refused: dict[str, str] = Field(default_factory=dict)


class SimilarityMeasurement(BaseModel):
    """HOW-4.4. Recorded only: this blocks nothing and alerts nothing."""

    model_config = _OUTBOUND

    #: Jaccard estimate in [0, 1] against the nearest neighbour.
    score: float
    nearest_article_id: str | None
    nearest_organization_id: str | None
    #: How many siblings this was compared against. `0` means the corpus was
    #: empty — the first article from a template — and a score of 0.0 then means
    #: UNMEASURED, not "perfectly distinct". Every consumer must branch on this
    #: before reading `score`.
    compared_count: int
    #: The evidence HOW-4.4 asks for in place of a guessed corpus ceiling.
    duration_ms: int


class RegenerationOutcome(BaseModel):
    """HOW-4.6. `mode` is stated, never inferred by the reader."""

    model_config = _OUTBOUND

    mode: Literal["preserve", "discard"]
    preserved_positions: list[int] = Field(default_factory=list)
    discarded_positions: list[int] = Field(default_factory=list)


class AuditRecord(BaseModel):
    """HOW-4.1: the exact inputs used are recorded for audit.

    Inputs, not a summary of them. `context_version` is the gateway's opaque
    token that changes whenever onboarding data changes, so it pins the org
    snapshot; `inputs_used` pins which fields of it were actually read. Together
    they answer "what did the generator see" without this runtime storing
    anything, which it cannot do.
    """

    model_config = _OUTBOUND

    template_id: str | None
    template_service_key: str
    template_vertical: str
    context_version: str | None
    organization_id: str | None
    model_id: str
    build_version: str | None = None
    #: Context paths read, sorted. The complement of this against the context is
    #: what was ignored — occasionally the more interesting half.
    inputs_used: list[str] = Field(default_factory=list)

    #: House-voice tells found in the copy this run produced, sorted. Empty is
    #: the ordinary case and the goal.
    #:
    #: 🔴 MEASURED, NEVER ENFORCED, and that is the same choice this runtime
    #: already made for similarity: a generation that reads slightly
    #: machine-written is worth flagging to the person reviewing it and is not
    #: worth refusing, because the alternative is refusing good articles over
    #: a word list. An operator sees the list; nothing here acts on it.
    #:
    #: Additive with a default, so a gateway that has not learned about this
    #: field stores it in `generation_audit` jsonb and ignores it.
    voice_tells: list[str] = Field(default_factory=list)


class TokenUsage(BaseModel):
    model_config = _OUTBOUND

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    def __add__(self, other: TokenUsage) -> TokenUsage:
        return TokenUsage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cache_read_tokens=self.cache_read_tokens + other.cache_read_tokens,
            cache_write_tokens=self.cache_write_tokens + other.cache_write_tokens,
        )


class DesignUsage(TokenUsage):
    """A design draft's usage (B1): `estimated` is true when a call was
    stopped before the provider reported its output, which is then counted
    from what the call streamed (`model.STREAMED_CHARS_PER_TOKEN`), or still
    had no outcome after the grace; in practice a lower bound. A sum is
    estimated when any part of it is."""

    estimated: bool = False

    def __add__(self, other: TokenUsage) -> DesignUsage:
        total = TokenUsage.__add__(self, other)
        estimated = self.estimated or (isinstance(other, DesignUsage) and other.estimated)
        return DesignUsage(**total.model_dump(), estimated=estimated)

    # `TokenUsage + DesignUsage` is a DesignUsage too, and keeps the mark.
    __radd__ = __add__


class GenerationResponse(BaseModel):
    model_config = _OUTBOUND

    operation: Literal["generate", "regenerate"]
    title: str
    sections: list[Section]
    slots: SlotResolution
    similarity: SimilarityMeasurement | None = None
    regeneration: RegenerationOutcome | None = None
    audit: AuditRecord
    usage: TokenUsage = Field(default_factory=TokenUsage)


class ErrorResponse(BaseModel):
    """A refusal or a failure, as a body rather than an HTTP status.

    AgentCore surfaces a non-2xx as an invocation failure with the body often
    discarded, so a 400 carrying a good explanation reaches the gateway as "it
    broke". Every outcome this runtime can name is therefore a 200 with a typed
    body, and the gateway branches on `error_code`.
    """

    model_config = _OUTBOUND

    error_code: str
    message: str
    #: What the failed attempt spent, when a model was called and it counts:
    #: `campaign_email`, `talk_track`, `customer_message` and `review_reply` set it with `MODEL_OUTPUT_INVALID`
    #: (both calls, when the forced retry ran), and with `GENERATION_FAILED`
    #: when the forced retry raised after a billed first call, so the gateway
    #: settles what was spent measured rather than guessing (review round 1,
    #: Q-S6; security S1). Absent otherwise, and then left OUT of the body, so
    #: every other answer is the two keys it always was.
    #: A design's carries `estimated` (`DesignUsage`), so it is serialised as
    #: the instance it is, not as the declared type.
    usage: SerializeAsAny[TokenUsage] | None = None
    #: Which shape check failed, as a word the gateway can branch on: a
    #: `design`'s `MODEL_OUTPUT_INVALID` only (`invalid_part`, `truncated`,
    #: `no_tool_call`, or a scope check's name). Absent otherwise, and then
    #: left OUT of the body, as `usage` is.
    cause: str | None = None

    @model_serializer(mode="wrap")
    def _no_optional_key_when_absent(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for key in ("usage", "cause"):
            if data.get(key) is None:
                data.pop(key, None)
        return data


# ===========================================================================
# task: "section_copy" — Meriwether Sites C4 (`section-copy-generation`)
#
# Copy for ONE section of an organization's own site, written for the
# questions that section is meant to win, from facts the record holds. The
# same rules as an article — facts only, prices only from the price list, a
# person's edits kept — but per FIELD rather than per article section, and the
# fact rules are re-checked in code after the model answers (`section_checks`).
# ===========================================================================

#: A text field is one string; `rich_text` is one string of markup the site
#: renders; a `list` is repeated items, each with its own named text fields.
SectionFieldKind = Literal["text", "rich_text", "list"]
QuestionVerdict = Literal["lost", "missing", "earned", "unmeasured"]


#: Where a field's copy comes from. `generated`: Meriwether writes it from
#: Share of Voice, the business, the page and the price list. `brand`: written
#: only from the organization's brand record (`SectionCopyRequest.brand`), and
#: left out when the record does not hold it. `manual` fields are a person's
#: alone and are never sent, so the value is refused rather than drafted.
#: Absent means `generated`, which is what every field meant before C20.
FieldSource = Literal["generated", "brand"]


class SectionItemField(BaseModel):
    """One field inside every item of a `list` field.

    An item field may itself be a `list` (FAQ groups -> questions, pricing
    plans -> features), with its own `item_fields`. That is the only level of
    nesting: a list inside a nested list is refused by `SectionTemplate`.
    """

    model_config = _INBOUND

    name: str
    max_length: int | None = Field(default=None, ge=1)
    kind: SectionFieldKind = "text"
    required: bool = False
    source: FieldSource = "generated"
    #: Only meaningful when `kind` is `list`.
    item_fields: list[SectionItemField] = Field(default_factory=list)
    #: Only meaningful when `kind` is `list`: how many items the template
    #: allows (its `minItems` / `maxItems`). Absent from an older gateway.
    min_items: int | None = Field(default=None, ge=0)
    max_items: int | None = Field(default=None, ge=1)
    #: Only for a list inside a list item: the name of another of the
    #: template's lists whose item count this one's must equal in every item —
    #: a comparison row's cells, one per column. Absent from an older gateway.
    same_count_as: str | None = None


class SectionTemplateField(BaseModel):
    """One field of the site template's section, flattened by the gateway
    from the template's JSON Schema."""

    model_config = _INBOUND

    name: str
    max_length: int | None = Field(default=None, ge=1)
    kind: SectionFieldKind = "text"
    #: Only meaningful when `kind` is `list`.
    item_fields: list[SectionItemField] = Field(default_factory=list)
    required: bool = False
    #: A `brand` list field makes every value inside it a brand value.
    source: FieldSource = "generated"
    #: Only meaningful when `kind` is `list`: how many items the template
    #: allows (its `minItems` / `maxItems`). Absent from an older gateway.
    min_items: int | None = Field(default=None, ge=0)
    max_items: int | None = Field(default=None, ge=1)


def _check_item_fields(
    path: str, item_fields: list[SectionItemField], *, nested: bool
) -> None:
    """A list's item fields: present, uniquely named, and at most one level of
    list below them. `nested` is True for the item fields of a list that is
    itself inside a list item."""
    if not item_fields:
        raise ValueError(f"list field {path!r} declares no item_fields")
    names = [i.name for i in item_fields]
    if len(names) != len(set(names)):
        raise ValueError(f"item field names of {path!r} must be unique")
    for item in item_fields:
        # Only a list counts; at the second level none is, as no list is allowed there.
        if item.same_count_as is not None and item.kind != "list":
            raise ValueError(
                f"{path}.{item.name} may count as another list only when it is a "
                "list directly inside a list item"
            )
        if item.kind != "list":
            if item.item_fields:
                raise ValueError(
                    f"{path}.{item.name} declares item_fields but is not a list"
                )
            continue
        if nested:
            raise ValueError(
                f"{path}.{item.name} is a list inside a list inside a list item; "
                "a list item may hold only one level of list"
            )
        _check_item_fields(f"{path}.{item.name}", item.item_fields, nested=True)


class SectionLink(BaseModel):
    """Where a label field's link goes, so the label can say so.

    `field` names the label field: a template field when `item` is absent, or
    an item field of a list field when `item` is the 0-based index of the item.
    `target` is the title of the site page the link opens; None when the link
    leaves the site or the page is not known. A link naming a field the
    template does not declare is ignored, not refused.
    """

    model_config = _INBOUND

    field: str
    href: str
    target: str | None = None
    item: int | None = Field(default=None, ge=0)


class SectionShows(BaseModel):
    """What a section lists, when it lists something, so its heading and any
    empty-list text are written for it.

    `source` is "collection" for one of the site's collections (a feed, case
    study cards, a team grid), with its `name`, what one `entry_type` is, and
    up to a dozen of its newest `titles`; "guides" for the organization's
    how-to guides, with none of them. Read-only context, never drafted; the
    name and the titles are tenant text.
    """

    model_config = _INBOUND

    source: Literal["collection", "guides"]
    name: str | None = None
    entry_type: str | None = None
    titles: list[str] = Field(default_factory=list)


class SectionTemplate(BaseModel):
    model_config = _INBOUND

    key: str
    name: str
    fields: list[SectionTemplateField] = Field(min_length=1)
    #: The links the section's label fields carry. Absent from an older gateway.
    links: list[SectionLink] = Field(default_factory=list)
    #: What the section lists, when it lists something. Absent from an older gateway.
    shows: SectionShows | None = None
    #: The section's variant, by its name in the template set ("Us vs typical").
    #: Absent from an older gateway, and for an entry.
    variant: str | None = None

    @model_validator(mode="after")
    def _field_names_are_unique(self) -> SectionTemplate:
        # Fields are matched BY NAME everywhere downstream — the edit check, the
        # model's answer, the refusals — so two fields sharing a name would make
        # one of them unaddressable, and which one is an accident of ordering.
        names = [f.name for f in self.fields]
        if len(names) != len(set(names)):
            raise ValueError("template field names must be unique")
        lists = {f.name for f in self.fields if f.kind == "list"}
        for field in self.fields:
            if field.kind == "list":
                _check_item_fields(field.name, field.item_fields, nested=False)
                for item in field.item_fields:
                    if item.same_count_as is not None and (
                        item.same_count_as == field.name or item.same_count_as not in lists
                    ):
                        raise ValueError(
                            f"{field.name}.{item.name} must count as another list "
                            f"of the template, not {item.same_count_as!r}"
                        )
            elif field.item_fields:
                raise ValueError(
                    f"{field.name!r} declares item_fields but is not a list"
                )
        return self


class SectionPage(BaseModel):
    model_config = _INBOUND

    title: str
    page_type: str
    #: The page's address on the site, e.g. `/services/drain-cleaning`.
    address: str | None = None
    #: The live text of the page's OTHER sections, so the draft does not repeat
    #: them. Written by a person or an earlier accepted draft.
    other_sections_text: list[str] = Field(default_factory=list)


class SectionPlace(BaseModel):
    """One of the site's live stores: where the business is. Tenant text."""

    model_config = _INBOUND

    name: str = ""
    city: str
    region: str = ""
    #: The site's main store.
    main: bool = False


class SectionPlaces(BaseModel):
    """Where the business is (`drafting-names-every-store`): every live store,
    the main one first, and the one store this section or entry is about —
    None when it is about the business as a whole. Empty from a site with no
    stores, and from an older gateway: then the organization profile's
    location stands, as before."""

    model_config = _INBOUND

    stores: list[SectionPlace] = Field(default_factory=list)
    store: SectionPlace | None = None
    #: The section is laid out on every store's own page and names no store,
    #: so each page shows its own: it is about whichever store's page shows it.
    each_store_page: bool = False

    @property
    def known(self) -> bool:
        return bool(self.stores) or self.store is not None or self.each_store_page


class TargetQuestion(BaseModel):
    """One question the section is meant to win, from Share of Voice."""

    model_config = _INBOUND

    #: The durable question id (`prompt_source_id` in the gateway).
    id: str
    text: str
    verdict: QuestionVerdict = "unmeasured"
    competitors: list[str] = Field(default_factory=list)
    top_cited_host: str | None = None


class PriceEntry(BaseModel):
    model_config = _INBOUND

    item: str
    price: str


class PricePolicy(BaseModel):
    """Whether this site allows prices in drafts, and the only ones it may use.

    Off unless the gateway says otherwise: a request that forgets the field
    gets the safe answer.
    """

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    allowed: bool = False
    #: Wire name `list`; `items` in Python so it does not shadow the builtin.
    items: list[PriceEntry] = Field(default_factory=list, alias="list")


class RejectedDraft(BaseModel):
    """A reason a person gave for rejecting an earlier draft of this same
    section or entry. The person's own words: shown to the model inside the
    data fence, never as an instruction."""

    model_config = _INBOUND

    reason: str
    at: str | None = None


class SectionCorpusDraft(BaseModel):
    """Another organization's draft from the same site template (similarity).

    Cross-tenant by design, like `CorpusArticle`: text only, no name, no host.
    """

    model_config = _INBOUND

    draft_id: str
    organization_id: str
    text: str


#: The gateway's caps on a site's template terms (`SOURCE_TERMS_MAX`,
#: `SOURCE_TERM_MAX_LENGTH`).
MAX_AVOID_TERMS = 80
MAX_AVOID_TERM_CHARS = 255


class SectionCopyRequest(BaseModel):
    model_config = _INBOUND

    task: Literal["section_copy"]
    #: What the copy is for: one section of a page, or one entry of a
    #: collection (a blog post, a case study), whose template is the
    #: collection's entry schema and whose page is the entry's own. Changes the
    #: prompt's wording only.
    subject: Literal["section", "entry"] = "section"
    template: SectionTemplate
    page: SectionPage
    questions: list[TargetQuestion] = Field(default_factory=list)
    #: Every store and the one this subject is about. Absent from an older gateway.
    places: SectionPlaces = Field(default_factory=SectionPlaces)
    #: The gateway's runtime-context payload, verbatim, as for articles.
    context: dict[str, Any] = Field(default_factory=dict)
    prices: PricePolicy = Field(default_factory=PricePolicy)
    #: The organization's brand record, from its brand onboarding: fact name ->
    #: value (a string, a number, or a list of them). The ONLY source for a
    #: `brand` field. Empty when absent, and then no brand field is drafted.
    brand: dict[str, Any] = Field(default_factory=dict)

    @field_validator("brand", mode="before")
    @classmethod
    def _no_brand_record_is_empty(cls, value: Any) -> Any:
        # `brand: null` is a gateway saying "no record", which is what empty means.
        return {} if value is None else value

    #: The section's live fields, a person's edits included. None on a first draft.
    current_fields: dict[str, Any] | None = None
    #: What drafting last produced for this section, before any person touched
    #: it. Required whenever `current_fields` is sent, for the reason
    #: `regenerate.py` gives: without it an edit and a draft are the same bytes.
    generated_baseline: dict[str, Any] | None = None
    edit_policy: Literal["preserve", "discard"] = "preserve"
    #: Why a person rejected earlier drafts of this section or entry, newest
    #: first. The gateway sends at most three; the prompt shows at most three.
    rejected: list[RejectedDraft] = Field(default_factory=list)
    #: Another business's details: the words naming the business the site's
    #: library template was saved from (its name, streets, number, year), as
    #: the site keeps them (`copy-drafts-ignore-template-facts`). Listed in the
    #: prompt as never to be written, and a drafted field holding one is
    #: refused. Bounded at the gateway's own caps (80 terms, 255 characters
    #: each), and refused rather than cut: a cut term would stop matching
    #: what it names, and a dropped one would stop being checked.
    avoid_terms: list[Annotated[str, Field(min_length=1, max_length=MAX_AVOID_TERM_CHARS)]] = Field(
        default_factory=list, max_length=MAX_AVOID_TERMS
    )

    corpus: list[SectionCorpusDraft] = Field(default_factory=list)


class FieldNote(BaseModel):
    model_config = _OUTBOUND

    #: Input ids the draft of this field drew on, as offered in the prompt —
    #: `question:<id>`, `price:<n>`, a fact name, `page.title`. Ids the model
    #: named that were never offered are dropped, not echoed.
    inputs_used: list[str] = Field(default_factory=list)


class SectionSimilarity(BaseModel):
    """`SimilarityMeasurement`, named for drafts. Recorded only, never enforced.

    `compared_count == 0` means UNMEASURED and `score` is then meaningless.
    """

    model_config = _OUTBOUND

    score: float
    nearest_draft_id: str | None
    nearest_organization_id: str | None
    compared_count: int
    duration_ms: int


class SectionCopyAudit(BaseModel):
    """`AuditRecord`'s fields, with the site template and the questions in
    place of the article template's service key and vertical."""

    model_config = _OUTBOUND

    template_key: str
    template_name: str
    question_ids: list[str] = Field(default_factory=list)
    context_version: str | None
    organization_id: str | None
    model_id: str
    build_version: str | None = None
    inputs_used: list[str] = Field(default_factory=list)
    #: The draft's notes for a person, over the copy THIS run drafted (not a
    #: person's preserved words). Measured, never enforced. Voice tells as for
    #: articles (`character:`, `phrase:`, `word:` — see
    #: `AuditRecord.voice_tells`), then `claim:<family> (<field>)` for a promise
    #: word no business input uses, then `disagreement:<line>` for each point
    #: the model found the record and the page disagree on. One list because it
    #: is the one the gateway already stores and shows.
    voice_tells: list[str] = Field(default_factory=list)


class SectionCopyResponse(BaseModel):
    model_config = _OUTBOUND

    task: Literal["section_copy"] = "section_copy"
    #: Field name -> a string (`text`, `rich_text`) or a list of items, each a
    #: name -> value mapping (`list`), where a value is a string or, for a list
    #: inside an item, a list of name -> string mappings. A field absent here was not drafted:
    #: it is in `refused` with the reason.
    fields: dict[str, Any] = Field(default_factory=dict)
    field_notes: dict[str, FieldNote] = Field(default_factory=dict)
    #: Field name -> why no draft is returned for it. A field the model drafted
    #: and a post-check removed lands here, as does one it never drafted.
    refused: dict[str, str] = Field(default_factory=dict)
    #: Fields a person edited, returned word for word (`preserve`).
    preserved_fields: list[str] = Field(default_factory=list)
    #: Fields a person edited that this run replaced (`discard`). Stated so the
    #: overwrite is never silent.
    discarded_fields: list[str] = Field(default_factory=list)
    edit_policy: Literal["preserve", "discard"]
    similarity: SectionSimilarity
    audit: SectionCopyAudit
    usage: TokenUsage = Field(default_factory=TokenUsage)


# ===========================================================================
# task: "campaign_email" — CRM-3 `ai-drafted-campaign-emails` (runtime half)
#
# One email of a campaign: a short plain-text note from a business to one
# person about one finding. The gateway sends the facts already sanitised
# (NFKC, control / zero-width / bidi characters stripped, lengths capped, URLs
# in untrusted text replaced); this runtime still treats every `context`
# string except `cta.booking_link` and `seller.website` as untrusted data,
# shows it to the model only inside one nonce-tagged data block
# (`campaign_prompt`), and checks the answer's SHAPE only. Every content rule
# (prices, names, links, the finding quoted, the footer) is the gateway's
# checker, which runs on whatever comes back.
#
# String bounds below are refusals, not cuts: they sit well above the
# gateway's own caps, so meeting one is a contract breach to be told about,
# and a value is never silently shortened on its way to the model. A booking
# link cut short would be a wrong link.
# ===========================================================================

CampaignLane = Literal["R", "T"]
CampaignWorkflow = Literal["new_prospect", "existing_customer"]
CampaignStep = Literal[
    "first",
    "not_opened",
    "opened_no_click",
    "follow_up",
    "clicked",
    "last",
    "customer_email",
]
#: The steps each workflow has. `existing_customer` is one email a rep asks for.
CAMPAIGN_STEPS: dict[str, tuple[str, ...]] = {
    "new_prospect": ("first", "not_opened", "opened_no_click", "follow_up", "clicked", "last"),
    "existing_customer": ("customer_email",),
}

#: An id the gateway sends: a UUID in practice. Restricted to an id's
#: characters because ids reach log lines, where a newline would forge one.
_ID_PATTERN = r"^[0-9A-Za-z][0-9A-Za-z-]{0,63}$"
#: A finding's date at its own precision: a year, a month or a day. ASCII
#: digits only: the pattern engine's `\d` takes any script's digits.
_FINDING_DATE_PATTERN = r"^[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?$"
#: The most a `voice_tone` value may take, as JSON. It is the onboarding
#: profile's section (an object) passed through, or a line of text.
MAX_VOICE_TONE_JSON_CHARS = 5000

_Short = Annotated[str, Field(max_length=300)]


class CampaignEmailLimits(BaseModel):
    """What the gateway's checker will hold the draft to, said up front."""

    model_config = _INBOUND

    subject_max_chars: int = Field(ge=1, le=300)
    body_min_words: int = Field(ge=0, le=1000)
    body_max_words: int = Field(ge=1, le=1000)

    @model_validator(mode="after")
    def _least_is_not_more_than_most(self) -> CampaignEmailLimits:
        if self.body_min_words > self.body_max_words:
            raise ValueError("body_min_words must not be more than body_max_words")
        return self


class CampaignSellerLocation(BaseModel):
    model_config = _INBOUND

    name: str = Field(max_length=300)
    city: str | None = Field(default=None, max_length=200)
    region: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=50)


class CampaignSeller(BaseModel):
    """The sending business, from its onboarding profile, and the location the
    email goes out from."""

    model_config = _INBOUND

    organization_name: str = Field(max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    industry: str | None = Field(default=None, max_length=300)
    #: Trusted: the organization's own site, set by the business.
    website: str | None = Field(default=None, max_length=1000)
    products: list[_Short] = Field(default_factory=list, max_length=10)
    #: The onboarding profile's voice section, passed through (an object such
    #: as `{"tone_formality": "formal"}`), or a line of text. Null when absent.
    voice_tone: dict[str, Any] | str | None = None
    location: CampaignSellerLocation
    sender_name: str = Field(max_length=300)

    @field_validator("voice_tone")
    @classmethod
    def _voice_tone_is_bounded(cls, value: Any) -> Any:
        if value is not None and len(json.dumps(value, ensure_ascii=False)) > MAX_VOICE_TONE_JSON_CHARS:
            raise ValueError(f"voice_tone is longer than {MAX_VOICE_TONE_JSON_CHARS} characters")
        return value


class CampaignFinding(BaseModel):
    """The stored finding the email is about. Never its `detail`."""

    model_config = _INBOUND

    type: str = Field(max_length=100)
    #: `YYYY`, `YYYY-MM` or `YYYY-MM-DD`: the precision the source gave.
    date: str | None = Field(default=None, pattern=_FINDING_DATE_PATTERN)
    source_name: str = Field(max_length=300)
    summary: str = Field(max_length=1000)


class CampaignContact(BaseModel):
    model_config = _INBOUND

    first_name: str | None = Field(default=None, max_length=100)
    role: str | None = Field(default=None, max_length=200)


class CampaignRecord(BaseModel):
    """Who the email is to: a prospect's or a customer's business, and the
    contact at it. Never an address or a phone."""

    model_config = _INBOUND

    kind: Literal["prospect", "customer"]
    name: str = Field(max_length=300)
    city: str | None = Field(default=None, max_length=200)
    region: str | None = Field(default=None, max_length=200)
    relationship: Literal["prospect", "lead", "customer", "lapsed"]
    last_sale_at: str | None = Field(default=None, max_length=40)
    contact: CampaignContact = Field(default_factory=CampaignContact)


class CampaignLocalProof(BaseModel):
    """How many customers the sending location has, when there are enough to
    say (the gateway decides), and the ones marked as willing to be named."""

    model_config = _INBOUND

    count: int | None = Field(default=None, ge=0)
    area: str | None = Field(default=None, max_length=200)
    references: list[_Short] = Field(default_factory=list, max_length=3)


class CampaignPriorEmail(BaseModel):
    """An email of this sequence already sent, oldest first."""

    model_config = _INBOUND

    step: str = Field(max_length=40)
    sent_at: str = Field(max_length=40)
    subject: str = Field(max_length=500)
    body: str = Field(max_length=10000)


class CampaignSequence(BaseModel):
    model_config = _INBOUND

    step_number: int = Field(ge=1, le=20)
    engagement: Literal["none", "opened", "clicked"]
    #: At most four, the most the gateway's inputs send (its plan's "up to 4
    #: prior emails"); the contract itself names no bound.
    prior: list[CampaignPriorEmail] = Field(default_factory=list, max_length=4)


class CampaignCallToAction(BaseModel):
    model_config = _INBOUND

    kind: Literal["reply", "book", "call"]
    #: The business's wording for the call to action, or null.
    text: str | None = Field(default=None, max_length=500)
    #: Trusted: the business's own booking page. Required for `book`.
    booking_link: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _book_has_a_link(self) -> CampaignCallToAction:
        # A booking call to action with nowhere to book cannot be written; a
        # model asked for one would have to invent the link.
        if self.kind == "book" and not (self.booking_link and self.booking_link.strip()):
            raise ValueError("cta.kind 'book' needs a booking_link")
        return self


class CampaignEmailContext(BaseModel):
    """Every fact the email may use. Shown to the model as one JSON data
    block, whole, exactly as validated here."""

    model_config = _INBOUND

    seller: CampaignSeller
    finding: CampaignFinding | None = None
    record: CampaignRecord
    local_proof: CampaignLocalProof = Field(default_factory=CampaignLocalProof)
    sequence: CampaignSequence
    cta: CampaignCallToAction
    #: The business's own instructions for this step, or null. Followed only
    #: where they do not conflict with the prompt's rules.
    instructions: str | None = Field(default=None, max_length=4000)
    #: A rep's note on a regenerate, or null. Same standing as `instructions`.
    note: str | None = Field(default=None, max_length=2000)


class CampaignEmailRequest(BaseModel):
    """`task: "campaign_email"`. Unlike the other two tasks, an unknown
    TOP-LEVEL key is refused: the contract was fixed for both halves at once,
    and a gateway that drifts from it is told so rather than half-served.
    Nested objects ignore an unknown key, and a key they ignore is never shown
    to the model, because the data block is built from what is declared here."""

    model_config = _INBOUND_STRICT

    task: Literal["campaign_email"]
    #: The gateway's draft id.
    request_id: str = Field(pattern=_ID_PATTERN)
    organization_id: str = Field(pattern=_ID_PATTERN)
    lane: CampaignLane
    workflow: CampaignWorkflow
    step: CampaignStep
    limits: CampaignEmailLimits
    context: CampaignEmailContext

    @model_validator(mode="after")
    def _step_is_one_of_its_workflow(self) -> CampaignEmailRequest:
        if self.step not in CAMPAIGN_STEPS[self.workflow]:
            raise ValueError(
                f"step {self.step!r} is not a step of workflow {self.workflow!r}"
            )
        return self


class CampaignEmailAudit(BaseModel):
    """What produced the draft. The gateway keeps it with every version."""

    model_config = _OUTBOUND

    model_id: str
    prompt_version: str
    build_version: str | None = None
    organization_id: str


class CampaignEmailResponse(BaseModel):
    model_config = _OUTBOUND

    task: Literal["campaign_email"] = "campaign_email"
    #: One line, surrounding whitespace removed.
    subject: str
    #: Plain text, `\n` line endings, paragraphs separated by a blank line. No
    #: signature, footer, unsubscribe wording or postal address: the gateway
    #: composes those, and its checker refuses a body that carries them.
    body: str
    audit: CampaignEmailAudit
    usage: TokenUsage = Field(default_factory=TokenUsage)


# ===========================================================================
# task: "talk_track" — CRM-3 `talk-track-task` (the runtime half of the talk
# track the gateway shows beside an existing customer's alert)
#
# What a rep says when they call one customer about one finding. Built on the
# campaign-email pattern: the gateway sends the facts already sanitised, this
# runtime treats EVERY string in `context` as untrusted data, shows it to the
# model only inside one nonce-tagged data block (`talk_track_prompt`), and
# checks the answer's SHAPE only. Every content rule (links, length, prices,
# numbers, names) is the gateway's checker.
#
# 🔴 The customer's value is NOT part of this contract (decision TT-1): the
# gateway shows it beside the talk track, and its `price` rule would hold any
# amount the model wrote. Every object of the request refuses an unknown key
# (only `seller.voice_tone` is free-form), so a value is refused rather than
# ignored wherever a gateway starts sending it.
#
# This runtime fixes the contract (decision TT-2); the gateway mirrors
# `tests/fixtures/talk-track.*.json`. String bounds are refusals, not cuts.
# ===========================================================================

#: A customer's last sale: a day, as the gateway stores it. ASCII digits only.
_DAY_PATTERN = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"


class TalkTrackLimits(BaseModel):
    """What the gateway's checker will hold the talk track to, said up front.
    The gateway sends 40 and 200."""

    model_config = _INBOUND_STRICT

    min_words: int = Field(ge=1, le=1000)
    max_words: int = Field(ge=1, le=1000)

    @model_validator(mode="after")
    def _least_is_not_more_than_most(self) -> TalkTrackLimits:
        if self.min_words > self.max_words:
            raise ValueError("min_words must not be more than max_words")
        return self


class TalkTrackSellerLocation(BaseModel):
    model_config = _INBOUND_STRICT

    name: str = Field(max_length=300)
    city: str | None = Field(default=None, max_length=200)
    region: str | None = Field(default=None, max_length=200)


class TalkTrackSeller(BaseModel):
    """The rep's business, from its onboarding profile, and the location the
    customer belongs to."""

    model_config = _INBOUND_STRICT

    organization_name: str = Field(max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    industry: str | None = Field(default=None, max_length=300)
    products: list[_Short] = Field(default_factory=list, max_length=10)
    #: The onboarding profile's voice section, passed through, or a line of
    #: text. Null when absent.
    voice_tone: dict[str, Any] | str | None = None
    location: TalkTrackSellerLocation

    @field_validator("voice_tone")
    @classmethod
    def _voice_tone_is_bounded(cls, value: Any) -> Any:
        if value is not None and len(json.dumps(value, ensure_ascii=False)) > MAX_VOICE_TONE_JSON_CHARS:
            raise ValueError(f"voice_tone is longer than {MAX_VOICE_TONE_JSON_CHARS} characters")
        return value


class TalkTrackRep(BaseModel):
    """The rep who makes the call."""

    model_config = _INBOUND_STRICT

    first_name: str | None = Field(default=None, max_length=100)


class TalkTrackContact(BaseModel):
    model_config = _INBOUND_STRICT

    first_name: str | None = Field(default=None, max_length=100)
    role: str | None = Field(default=None, max_length=200)


class TalkTrackCustomer(BaseModel):
    """The customer's business and the contact at it. Never an address, a
    phone or what the customer is worth."""

    model_config = _INBOUND_STRICT

    name: str = Field(max_length=300)
    city: str | None = Field(default=None, max_length=200)
    region: str | None = Field(default=None, max_length=200)
    relationship: Literal["prospect", "lead", "customer", "lapsed"]
    #: `YYYY-MM-DD`, or null when nothing was ever sold.
    last_sale_at: str | None = Field(default=None, pattern=_DAY_PATTERN)
    contact: TalkTrackContact


class TalkTrackFinding(BaseModel):
    """The stored finding the call is about. Never its `detail`."""

    model_config = _INBOUND_STRICT

    type: str = Field(max_length=100)
    #: `YYYY`, `YYYY-MM` or `YYYY-MM-DD`: the precision the source gave.
    date: str | None = Field(default=None, pattern=_FINDING_DATE_PATTERN)
    source_name: str = Field(max_length=300)
    summary: str = Field(max_length=1000)


class TalkTrackContext(BaseModel):
    """Every fact the talk track may use. Shown to the model as one JSON data
    block, whole, exactly as validated here.

    Strict at every level, like each object inside it: the contract is fixed
    here and mirrored by the gateway, so an unknown key anywhere is a gateway
    that drifted and is told so, and a value cannot arrive under any name
    (TT-1). The one free-form value is `seller.voice_tone`, the onboarding
    profile's own section passed through."""

    model_config = _INBOUND_STRICT

    seller: TalkTrackSeller
    rep: TalkTrackRep
    customer: TalkTrackCustomer
    finding: TalkTrackFinding
    #: The business's own guidance for talk tracks, or null. Followed only
    #: where it does not conflict with the prompt's rules.
    instructions: str | None = Field(default=None, max_length=2000)


class TalkTrackRequest(BaseModel):
    """`task: "talk_track"`. An unknown top-level key is refused, as for
    `campaign_email`: the contract is fixed here and mirrored by the gateway,
    so a gateway that drifts from it is told so rather than half-served."""

    model_config = _INBOUND_STRICT

    task: Literal["talk_track"]
    #: The gateway's id for this talk track.
    request_id: str = Field(pattern=_ID_PATTERN)
    organization_id: str = Field(pattern=_ID_PATTERN)
    limits: TalkTrackLimits
    context: TalkTrackContext


class TalkTrackAudit(BaseModel):
    """What produced the talk track. The gateway keeps it beside the text."""

    model_config = _OUTBOUND

    model_id: str
    prompt_version: str
    build_version: str | None = None
    organization_id: str


class TalkTrackResponse(BaseModel):
    model_config = _OUTBOUND

    task: Literal["talk_track"] = "talk_track"
    #: Plain text, `\n` line endings, paragraphs separated by a blank line,
    #: surrounding whitespace removed.
    talk_track: str
    audit: TalkTrackAudit
    usage: TokenUsage = Field(default_factory=TokenUsage)


# ===========================================================================
# task: "customer_message" — CRM-4 `customer-message-task` (the runtime half
# of "Draft with AI": one text or email to one customer, R-104, R-106)
#
# The gateway sends its context pack as it shows it to the person (sections of
# facts, each with where it came from; a person's note is its `note` section),
# the channel, the tone and, for a text, the location's segment limit. Every
# fact value is untrusted: shown to the model only inside one nonce-tagged data
# block
# (`customer_message_prompt`). The answer is shape-checked only; every content
# rule (prices, urgency, the estimate's label, one call to action, the segment
# limit) is the gateway's checker, run on whatever comes back.
#
# This runtime fixes the contract; the gateway mirrors
# `tests/fixtures/customer-message.*.json`. Every object refuses an unknown
# key, and string bounds are refusals, not cuts.
# ===========================================================================

#: The most the pack may take, as compact JSON in UTF-8 bytes: the gateway's
#: `CUSTOMER_PACK_MAX_BYTES`, which it measures on a larger form of the same
#: facts, so a pack it built is never refused here.
MAX_CUSTOMER_PACK_BYTES = 32_768

CustomerMessageChannel = Literal["sms", "email"]
#: The onboarding profile's `tone_formality` values, the gateway's presets.
CustomerMessageTone = Literal["formal", "neutral", "casual"]
#: The sections the gateway's pack holds (`packFacts`), each at most once.
#: `brief` (the business's writing brief, one fact per line) and `knowledge`
#: (its concepts on file) came after the first ten, additively.
CustomerPackSectionName = Literal[
    "record",
    "location",
    "vehicles",
    "service_history",
    "declined_work",
    "appointments",
    "finding",
    "conversation",
    "note",
    "voice",
    "brief",
    "knowledge",
]
#: Where a fact came from: the gateway's `DRAFT_FACT_SOURCES`.
CustomerFactSource = Literal[
    "onboarding_profile",
    "location",
    "finding",
    "customer_record",
    "prospect_record",
    "reference_customers",
    "sequence",
    "workflow_settings",
    "rep_note",
    "shop_system",
    "conversation",
    "brief",
    "knowledge",
]


class CustomerPackFact(BaseModel):
    """One fact on file: what it is, its value, where it came from (R-105).
    Nothing else: a knowledge fact's document and page (`cite`) stay with
    the gateway's draft and are refused here."""

    model_config = _INBOUND_STRICT

    #: A name's characters only (`declined_job`): never free text.
    field: str = Field(pattern=r"^[a-z][a-z_]{0,39}$")
    value: str = Field(min_length=1, max_length=1000)
    source: CustomerFactSource


class CustomerPackSection(BaseModel):
    model_config = _INBOUND_STRICT

    section: CustomerPackSectionName
    #: The gateway leaves an empty section out. 60 holds its largest, ten
    #: declined jobs of five facts each.
    facts: list[CustomerPackFact] = Field(min_length=1, max_length=60)


class CustomerMessageRequest(BaseModel):
    """`task: "customer_message"`. Strict at every level, like `talk_track`:
    the contract is fixed here and mirrored by the gateway."""

    model_config = _INBOUND_STRICT

    task: Literal["customer_message"]
    #: The gateway's draft id.
    request_id: str = Field(pattern=_ID_PATTERN)
    organization_id: str = Field(pattern=_ID_PATTERN)
    channel: CustomerMessageChannel
    tone: CustomerMessageTone
    #: A text's most SMS segments, the location's limit. Required for `sms`,
    #: absent or null for `email`.
    segment_limit: int | None = Field(default=None, ge=1, le=10, strict=True)
    #: Required; an empty pack is valid. A person's note travels here, as its
    #: `note` section (source `rep_note`), never as a key of its own.
    pack: list[CustomerPackSection] = Field(max_length=12)

    @model_validator(mode="after")
    def _channel_and_sections_agree(self) -> CustomerMessageRequest:
        if self.channel == "sms" and self.segment_limit is None:
            raise ValueError("a text (channel 'sms') needs segment_limit")
        if self.channel == "email" and self.segment_limit is not None:
            raise ValueError("an email takes no segment_limit")
        names = [s.section for s in self.pack]
        if len(set(names)) != len(names):
            raise ValueError("a pack section appears more than once")
        packed = json.dumps(
            [s.model_dump(mode="json") for s in self.pack], ensure_ascii=False, separators=(",", ":")
        )
        if len(packed.encode("utf-8")) > MAX_CUSTOMER_PACK_BYTES:
            raise ValueError(f"the pack is over {MAX_CUSTOMER_PACK_BYTES} bytes")
        return self


class CustomerMessageAudit(BaseModel):
    """What produced the draft. The gateway keeps it with the draft (R-109)."""

    model_config = _OUTBOUND

    model_id: str
    prompt_version: str
    build_version: str | None = None
    organization_id: str


class CustomerMessageResponse(BaseModel):
    model_config = _OUTBOUND

    task: Literal["customer_message"] = "customer_message"
    #: An email's one-line subject; null for a text.
    subject: str | None
    #: Plain text, `\n` line endings, paragraphs separated by a blank line,
    #: surrounding whitespace removed.
    body: str
    audit: CustomerMessageAudit
    usage: TokenUsage = Field(default_factory=TokenUsage)


# ===========================================================================
# task: "review_reply" — CRM-5 `review-reply-task` (the runtime half of AI
# review replies, R-102)
#
# One public reply from a business to one Google review of it. Not a customer
# message: it has no channel and no call to action, it is posted where anyone
# can read it, and it is bounded by what the REVIEWER said. The review's text
# and the reviewer's name are written by a member of the public; every string
# here is untrusted and reaches the model only inside one nonce-tagged data
# block (`review_reply_prompt`). The answer is shape-checked only; every
# content rule (no price, no vehicle detail, no number, date or name the
# review does not hold, no link) is the gateway's checker.
#
# This runtime fixes the contract; the gateway mirrors
# `tests/fixtures/review-reply.*.json`. Every object refuses an unknown key,
# every key is required, and string bounds are refusals, not cuts.
# ===========================================================================

#: The most of a review the runtime reads: Google's own review limit.
MAX_REVIEW_TEXT_CHARS = 4096
#: The most of a reply, held at both bounds: 4,000 characters, headroom under
#: Google's limit, and Google's limit itself, 4,096 bytes of UTF-8, which a
#: reply of multi-byte characters reaches well before 4,000 characters.
MAX_REVIEW_REPLY_CHARS = 4000
MAX_REVIEW_REPLY_BYTES = 4096
#: One visible line: no C0 or C1 control (a newline included), no DEL, no
#: line or paragraph separator, no bidi embedding, override or isolate.
_ONE_LINE = r"^[^\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]+$"


class ReviewReplyVoiceLine(BaseModel):
    """How the business writes, one line: the writing brief's `voice` and
    `never` lines (and their `_note` text) when it has a brief, else the
    onboarding profile's `tone` and `words_to_avoid`."""

    model_config = _INBOUND_STRICT

    field: str = Field(pattern=r"^[a-z][a-z_]{0,39}$")
    value: str = Field(min_length=1, max_length=1000)
    source: Literal["brief", "onboarding_profile"]


class ReviewReplyRequest(BaseModel):
    """`task: "review_reply"`. Strict at every level; every key required."""

    model_config = _INBOUND_STRICT

    task: Literal["review_reply"]
    #: The gateway's draft id.
    request_id: str = Field(pattern=_ID_PATTERN)
    organization_id: str = Field(pattern=_ID_PATTERN)
    stars: int = Field(ge=1, le=5, strict=True)
    #: The review as Google has it. Empty is a star-only rating.
    review_text: str = Field(max_length=MAX_REVIEW_TEXT_CHARS)
    #: The reviewer's first name as Google shows it, or null.
    reviewer_first_name: str | None = Field(min_length=1, max_length=80, pattern=_ONE_LINE)
    business_name: str = Field(min_length=1, max_length=200, pattern=_ONE_LINE)
    location_name: str = Field(min_length=1, max_length=200, pattern=_ONE_LINE)
    #: The matched repair order's authorised jobs; empty when unmatched.
    services: list[Annotated[str, Field(min_length=1, max_length=120, pattern=_ONE_LINE)]] = Field(
        max_length=5
    )
    tone: CustomerMessageTone
    voice: list[ReviewReplyVoiceLine] = Field(max_length=12)


#: The same four fields as a customer message's: what produced the draft,
#: kept by the gateway with it (R-109).
ReviewReplyAudit = CustomerMessageAudit


class ReviewReplyResponse(BaseModel):
    model_config = _OUTBOUND

    task: Literal["review_reply"] = "review_reply"
    #: Plain text, `\n` line endings, paragraphs separated by a blank line,
    #: surrounding whitespace removed.
    body: str = Field(min_length=1, max_length=MAX_REVIEW_REPLY_CHARS)
    audit: ReviewReplyAudit
    usage: TokenUsage = Field(default_factory=TokenUsage)


# ===========================================================================
# task: "design" — Phase MS-4 `design-drafting`, contract design-4
#
# The designs one ask needs: the site layout, the header, the footer, a
# predefined section restyled, or a new Custom code section, each as the three
# files the gateway's design check reads. The ask is at one of three scopes
# (one part, one page with the layout, header and footer, the whole site), and
# one draft changes at most `MAX_DESIGN_DRAFT_PARTS` parts, existing or new:
# the runtime plans first (which parts, a shared direction, a brief each),
# then drafts the chosen parts in parallel, inside one request (`design.py`).
#
# Every part in scope arrives as a SUMMARY: what it is, its fields, and
# whether it has a design of its own. Only a part with its own design carries
# it (`current`); the others name the starting design they begin from
# (`start`), sent once per (template, variant) in `starting`.
#
# The ask, the site's names and titles and the media's alt text are tenant
# text: shown to the model only inside a nonce-tagged data block
# (`design_prompt`). The answer is shape-checked only; every design rule is
# the gateway's check, run on whatever comes back.
#
# This runtime fixes the contract; the gateway mirrors
# `tests/fixtures/design.*.json`. Every object refuses an unknown key, and
# every bound is a refusal before any work, not a cut.
# ===========================================================================

#: The most bytes of UTF-8 each file of one design may hold: the gateway's
#: `DESIGN_LIMITS`.
MAX_DESIGN_HTML_BYTES = 64 * 1024
MAX_DESIGN_CSS_BYTES = 64 * 1024
MAX_DESIGN_JS_BYTES = 128 * 1024
#: The rules file, and one worked example's `about.md`.
MAX_DESIGN_RULES_BYTES = 64 * 1024
MAX_DESIGN_ABOUT_BYTES = 32 * 1024
MAX_DESIGN_EXAMPLES = 12
#: Parts in scope, as summaries: a whole site of the size Meriwether builds
#: (Bramblewood, the reference site, has 114) with room to grow.
MAX_DESIGN_PARTS = 400
#: Parts one draft changes, existing or new (D2).
MAX_DESIGN_DRAFT_PARTS = 6
#: The draft being revised or redrafted: what earlier answers built up, and
#: its files together in UTF-8 bytes (forty at every file cap would be ten MiB).
MAX_DESIGN_WAITING = 40
MAX_DESIGN_WAITING_BYTES = 8 * 1024 * 1024
#: Every part's own design (`current`) together, in UTF-8 bytes.
MAX_DESIGN_OWN_BYTES = 8 * 1024 * 1024
#: Starting designs: one per (template, variant) a part without a design of
#: its own begins from, and all of them together in UTF-8 bytes.
MAX_DESIGN_STARTING = 120
MAX_DESIGN_STARTING_BYTES = 4 * 1024 * 1024
MAX_DESIGN_ASK_CHARS = 4000
MAX_DESIGN_REASONS = 200
#: The gateway's `DESIGN_DESCRIPTION_MAX`.
MAX_DESIGN_DESCRIPTION_CHARS = 2000
MAX_DESIGN_FIELDS = 60
#: Fields of one part across all its levels, counted on the raw input before
#: any is built.
MAX_DESIGN_PART_FIELDS = 500
MAX_DESIGN_PAGES = 100
MAX_DESIGN_PAGE_SECTIONS = 60
MAX_DESIGN_MEDIA = 40
MAX_DESIGN_THEME_PROPERTIES = 300
MAX_DESIGN_NOTES = 20
MAX_DESIGN_NOTE_CHARS = 1000
#: A new Custom code section's initial content (D7): one text value, the
#: entries of one list, the values of one level, and the whole of it as
#: compact JSON in UTF-8 bytes.
MAX_DESIGN_CONTENT_TEXT_CHARS = 4000
MAX_DESIGN_CONTENT_ENTRIES = 50
MAX_DESIGN_CONTENT_BYTES = 64 * 1024
#: The site's pages a new section's link may open
#: (`design-content-may-hold-links`): as many as a site scope sends pages,
#: each title and path at a page's own caps (`DesignPage`).
MAX_DESIGN_SITE_LINKS = 100
MAX_DESIGN_SITE_LINK_TITLE_CHARS = 300
MAX_DESIGN_SITE_LINK_PATH_CHARS = 500
#: A path on the site: the path half of the gateway's `LINK_PATTERN`
#: (`template-sets/template-set.ts`), a `/` not followed by `/` or `\`, and
#: no whitespace (written without the look-ahead, which pydantic's regex
#: engine lacks). Never an address on another host or a phone link.
_SITE_PATH = r"^/(?:[^\s/\\]\S*)?$"
#: The gateway's timeout for one draft, in seconds (D4); the runtime stops
#: its calls a margin inside it (`Settings`).
MIN_DESIGN_TIMEOUT_SECONDS = 60
MAX_DESIGN_TIMEOUT_SECONDS = 900

#: Which part a design is for. A section is a predefined type or Custom code.
DesignPartKind = Literal["layout", "header", "footer", "section"]
#: What an ask covers (D1): one part; one page's sections with the layout,
#: the header and the footer; the whole site.
DesignScope = Literal["part", "page", "site"]
#: A field as a design sees it: shown as a kind, a list (`group`), or a
#: setting a design never shows (a variant). `date` and `icon` are a
#: predefined section's date and icon fields; Custom code may declare a date.
DesignFieldKind = Literal["text", "longtext", "image", "video", "model", "link", "date", "icon", "group", "setting"]
#: A group may hold one more group (a menu's columns of links), no deeper.
_MAX_FIELD_DEPTH = 3


def _utf8_bytes_at_most(limit: int) -> AfterValidator:
    def check(value: str) -> str:
        if len(value.encode("utf-8")) > limit:
            raise ValueError(f"is over {limit} bytes of UTF-8")
        return value

    return AfterValidator(check)


# The character cap runs first and bounds the work; the byte cap is the
# gateway's limit, which a multi-byte file reaches sooner.
_Html = Annotated[str, Field(max_length=MAX_DESIGN_HTML_BYTES), _utf8_bytes_at_most(MAX_DESIGN_HTML_BYTES)]
_Css = Annotated[str, Field(max_length=MAX_DESIGN_CSS_BYTES), _utf8_bytes_at_most(MAX_DESIGN_CSS_BYTES)]
_Js = Annotated[str, Field(max_length=MAX_DESIGN_JS_BYTES), _utf8_bytes_at_most(MAX_DESIGN_JS_BYTES)]
_Name = Annotated[str, Field(min_length=1, max_length=200)]
#: A section type's key (`hero_split`, `custom_code`).
_TemplateKey = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
#: A field's key, as the site stores it (`buttonLabel`, `primary_href`).
_FieldKey = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,63}$")]
#: A starting design's key, as the gateway names it (`hero_split:split-left`).
_StartKey = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")]
#: A new section's key in a draft: lowercase words joined by `-`.
_NEW_KEY = r"[a-z][a-z0-9-]{0,39}"
_NewKey = Annotated[str, Field(pattern=rf"^{_NEW_KEY}$")]
#: Where a new section goes: after a section of its page by id, or after
#: another new section of the draft as `new:<key>`.
_Anchor = Annotated[str, Field(pattern=rf"^(new:{_NEW_KEY}|[0-9A-Za-z][0-9A-Za-z-]{{0,63}})$")]


def _files_bytes(html: str, css: str, js: str | None) -> int:
    return sum(len(f.encode("utf-8")) for f in (html, css, js or ""))


class DesignFiles(BaseModel):
    """A design's three files: `index.html`, `style.css`, `script.js`."""

    model_config = _INBOUND_STRICT

    html: _Html
    css: _Css
    js: _Js | None = None

    def bytes(self) -> int:
        """Every file together, in UTF-8 bytes."""
        return _files_bytes(self.html, self.css, self.js)


class DesignExample(DesignFiles):
    """One worked example beside the rules: what was asked and why
    (`about`), the part it designs and its files."""

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    part: DesignPartKind
    #: The section type a section example designs; null for the others.
    template: _TemplateKey | None = None
    about: Annotated[
        str, Field(max_length=MAX_DESIGN_ABOUT_BYTES), _utf8_bytes_at_most(MAX_DESIGN_ABOUT_BYTES)
    ]

    @model_validator(mode="after")
    def _section_names_its_type(self) -> DesignExample:
        if (self.part == "section") != (self.template is not None):
            raise ValueError("a section example names its template; another part names none")
        return self


class DesignStart(DesignFiles):
    """A template's starting design for one (template, variant), sent once
    and named by the parts that begin from it."""

    key: _StartKey


class DesignField(BaseModel):
    """One field of a part, as its type, the header, the footer or a Custom
    code design declares it."""

    model_config = _INBOUND_STRICT

    key: _FieldKey
    kind: DesignFieldKind
    required: bool = False
    #: Custom code: the field's name in the site builder, and the text a new
    #: field starts with.
    label: str | None = Field(default=None, max_length=200)
    placeholder: str | None = Field(default=None, max_length=500)
    #: A group's entry fields.
    fields: list[DesignField] = Field(default_factory=list, max_length=MAX_DESIGN_FIELDS)


def _count_raw_fields(raw: Any) -> int:
    """Fields in a raw `fields` value across every level, counting no
    further than one past the cap."""
    count, stack = 0, [raw]
    while stack and count <= MAX_DESIGN_PART_FIELDS:
        level = stack.pop()
        if not isinstance(level, list):
            continue
        for item in level:
            count += 1
            if count > MAX_DESIGN_PART_FIELDS:
                break
            if isinstance(item, dict):
                stack.append(item.get("fields"))
    return count


def _field_depth(fields: list[DesignField]) -> int:
    return max((1 + _field_depth(f.fields) for f in fields), default=0)


class DesignPart(BaseModel):
    """One part in scope, as a summary: what it is and its fields; its design
    only when it has one of its own (`current`), else the starting design it
    begins from (`start`), else neither (it starts from nothing)."""

    model_config = _INBOUND_STRICT

    part: DesignPartKind
    section_id: str | None = Field(default=None, pattern=_ID_PATTERN)
    template: _TemplateKey | None = None
    #: The section's variant, as its template set names it.
    variant: str | None = Field(default=None, min_length=1, max_length=100)
    #: The section's name in the site builder: tenant text.
    name: _Name | None = None
    fields: list[DesignField] = Field(default_factory=list, max_length=MAX_DESIGN_FIELDS)
    #: The behaviours its variant mounts (`carousel`, `header`, ...): the
    #: gateway sends a section's for the variant it is in.
    enhancers: list[Annotated[str, Field(pattern=r"^[a-z][a-z-]{0,39}$")]] = Field(
        default_factory=list, max_length=12
    )
    #: True when the section draws Meriwether records, so its design needs
    #: the records slot.
    records: bool = False
    #: Its own design, sent only when it has one.
    current: DesignFiles | None = None
    #: The key of the starting design in `starting` it begins from, when it
    #: has no design of its own.
    start: _StartKey | None = None

    @field_validator("fields", mode="before")
    @classmethod
    def _fields_bounded(cls, value: Any) -> Any:
        if _count_raw_fields(value) > MAX_DESIGN_PART_FIELDS:
            raise ValueError(f"a part declares more than {MAX_DESIGN_PART_FIELDS} fields across all levels")
        return value

    @model_validator(mode="after")
    def _section_named(self) -> DesignPart:
        if self.part == "section":
            if self.section_id is None or self.template is None:
                raise ValueError("a section part needs its section_id and template")
        elif self.section_id is not None or self.template is not None or self.variant is not None:
            raise ValueError(f"the {self.part} part takes no section_id, template or variant")
        if _field_depth(self.fields) > _MAX_FIELD_DEPTH:
            raise ValueError("fields are nested deeper than a list inside a list")
        if self.current is not None and self.start is not None:
            raise ValueError("a part carries its own design or a starting one, never both")
        return self


class DesignPageSection(BaseModel):
    model_config = _INBOUND_STRICT

    id: str = Field(pattern=_ID_PATTERN)
    template: _TemplateKey
    name: _Name | None = None


class DesignPage(BaseModel):
    """A page of the site and its sections in order, so a new section can be
    placed. Its title and path are tenant text."""

    model_config = _INBOUND_STRICT

    id: str = Field(pattern=_ID_PATTERN)
    title: str = Field(max_length=300)
    path: str | None = Field(default=None, max_length=500)
    sections: list[DesignPageSection] = Field(default_factory=list, max_length=MAX_DESIGN_PAGE_SECTIONS)


class DesignMedia(BaseModel):
    """A file of the site's media library the person picked for the ask."""

    model_config = _INBOUND_STRICT

    id: str = Field(pattern=_ID_PATTERN)
    kind: Literal["image", "video", "model"]
    alt: str | None = Field(default=None, max_length=1000)
    name: str | None = Field(default=None, max_length=300)


class DesignSiteLink(BaseModel):
    """A page of the site a new section's link may open: its title (tenant
    text, data) and its path, the value a link field takes."""

    model_config = _INBOUND_STRICT

    title: str = Field(max_length=MAX_DESIGN_SITE_LINK_TITLE_CHARS)
    path: str = Field(max_length=MAX_DESIGN_SITE_LINK_PATH_CHARS, pattern=_SITE_PATH)


class DesignCheckReason(BaseModel):
    """One problem the gateway's design check found in the last draft."""

    model_config = _INBOUND_STRICT

    #: `layout`, `header`, `footer` or a section's id, as the check names it;
    #: a new section of the waiting draft is `new:<its key>`.
    part: str = Field(min_length=1, max_length=100)
    file: Literal["index.html", "style.css", "script.js"]
    line: int | None = Field(default=None, ge=1)
    rule: str = Field(pattern=r"^[a-z][a-z-]{0,59}$")
    message: str = Field(max_length=1000)


class DesignMediaRef(BaseModel):
    """A media field's value: a file of the site's media library, by id."""

    model_config = _OUTBOUND

    media: str = Field(pattern=_ID_PATTERN)


_ContentText = Annotated[str, Field(max_length=MAX_DESIGN_CONTENT_TEXT_CHARS)]
_ContentLeaf = _ContentText | DesignMediaRef
#: One field's initial value: text, a media file, or a list's entries, each
#: entry its fields' values (text or media; a list holds no list here).
DesignContentValue = (
    _ContentLeaf
    | Annotated[
        list[Annotated[dict[_FieldKey, _ContentLeaf], Field(max_length=MAX_DESIGN_FIELDS)]],
        Field(max_length=MAX_DESIGN_CONTENT_ENTRIES),
    ]
)


class NewDesignSection(BaseModel):
    """A new Custom code section: its key in the draft, its page, the anchor
    it goes after (null: first on the page), its name in the site builder,
    and its initial content by field key (D7)."""

    model_config = _OUTBOUND

    key: _NewKey
    page_id: str = Field(pattern=_ID_PATTERN)
    #: A section of its page by id, or another new section of the draft as
    #: `new:<key>`; null puts it first on the page.
    after: _Anchor | None = None
    name: _Name
    content: dict[_FieldKey, DesignContentValue] = Field(default_factory=dict, max_length=MAX_DESIGN_FIELDS)

    @model_validator(mode="after")
    def _content_bounded(self) -> NewDesignSection:
        packed = json.dumps(
            self.model_dump(mode="json")["content"], ensure_ascii=False, separators=(",", ":")
        )
        if len(packed.encode("utf-8")) > MAX_DESIGN_CONTENT_BYTES:
            raise ValueError(f"a new section's content is over {MAX_DESIGN_CONTENT_BYTES} bytes")
        return self

    def leaves(self) -> list[str | DesignMediaRef]:
        """Every value its content holds, a list's entries' included."""
        leaves: list[str | DesignMediaRef] = []
        for value in self.content.values():
            if isinstance(value, list):
                leaves += [v for entry in value for v in entry.values()]
            else:
                leaves.append(value)
        return leaves

    def media_ids(self) -> set[str]:
        """Every media id its content names."""
        return {leaf.media for leaf in self.leaves() if isinstance(leaf, DesignMediaRef)}


class DesignTarget(BaseModel):
    """The part a plan chose or a draft holds: a part in scope by `part` and
    `section_id`, or a new Custom code section. A section names exactly one
    of the two; the layout, header and footer name neither."""

    part: DesignPartKind
    #: A section in scope, by its id; or a new Custom code section.
    section_id: str | None = Field(default=None, pattern=_ID_PATTERN)
    new_section: NewDesignSection | None = None

    @model_validator(mode="after")
    def _one_target(self) -> Self:
        if self.part == "section":
            if (self.section_id is None) == (self.new_section is None):
                raise ValueError("a section names exactly one of section_id and new_section")
        elif self.section_id is not None or self.new_section is not None:
            raise ValueError(f"the {self.part} takes no section_id or new_section")
        return self

    @property
    def label(self) -> str:
        return part_label(self.part, self.section_id, self.new_section.key if self.new_section else None)


class DesignPartDraft(DesignTarget):
    """One part of a draft: the answer's shape, and the waiting draft's when
    the gateway sends it back to be revised."""

    model_config = _OUTBOUND

    html: _Html
    css: _Css
    js: _Js | None = None
    #: What the design is, in a super user's words.
    description: str = Field(min_length=1, max_length=MAX_DESIGN_DESCRIPTION_CHARS)


def part_key(part: str, section_id: str | None) -> tuple[str, str | None]:
    """What a part in scope is known by: its kind and its section id, so a
    section whose id is `header` is never the header."""
    return part, section_id


def part_label(part: str, section_id: str | None, new_key: str | None = None) -> str:
    """How the check's reasons, the audit and the logs name a part:
    `layout`, `header`, `footer`, a section's id, or `new:<key>`."""
    if new_key is not None:
        return f"new:{new_key}"
    return section_id if section_id is not None else part


class DesignRequest(BaseModel):
    """`task: "design"`, contract design-4. Strict at every level."""

    model_config = _INBOUND_STRICT

    task: Literal["design"]
    #: The gateway's draft id.
    request_id: str = Field(pattern=_ID_PATTERN)
    organization_id: str = Field(pattern=_ID_PATTERN)
    scope: DesignScope
    #: The super user's words. Tenant text: data, never instructions.
    ask: str = Field(min_length=1, max_length=MAX_DESIGN_ASK_CHARS)
    rules: Annotated[
        str, Field(min_length=1, max_length=MAX_DESIGN_RULES_BYTES), _utf8_bytes_at_most(MAX_DESIGN_RULES_BYTES)
    ]
    examples: list[DesignExample] = Field(max_length=MAX_DESIGN_EXAMPLES)
    #: False when the site's template set has no Custom code (D8).
    can_add_sections: bool
    #: Every part in scope, as a summary. Empty when the ask only adds a new
    #: section.
    parts: list[DesignPart] = Field(max_length=MAX_DESIGN_PARTS)
    #: The starting designs the parts name, once each.
    starting: list[DesignStart] = Field(default_factory=list, max_length=MAX_DESIGN_STARTING)
    pages: list[DesignPage] = Field(max_length=MAX_DESIGN_PAGES)
    #: The theme's custom properties and their values.
    theme: dict[
        Annotated[str, Field(pattern=r"^--mw-[a-z0-9-]{1,60}$")], Annotated[str, Field(max_length=200)]
    ] = Field(max_length=MAX_DESIGN_THEME_PROPERTIES)
    media: list[DesignMedia] = Field(default_factory=list, max_length=MAX_DESIGN_MEDIA)
    #: The site's live pages, as a light list (design-5,
    #: `design-content-may-hold-links`): the only values a new section's link
    #: may take. Empty when absent, and then a drafted link is dropped.
    site_links: list[DesignSiteLink] = Field(default_factory=list, max_length=MAX_DESIGN_SITE_LINKS)
    #: The check's reasons for refusing the last draft, when redrafting.
    previous: list[DesignCheckReason] = Field(default_factory=list, max_length=MAX_DESIGN_REASONS)
    #: The draft being redrafted or revised.
    waiting: list[DesignPartDraft] = Field(default_factory=list, max_length=MAX_DESIGN_WAITING)
    #: The gateway's own timeout for this draft (D4); the runtime's setting
    #: when absent.
    timeout_seconds: int | None = Field(default=None, ge=MIN_DESIGN_TIMEOUT_SECONDS, le=MAX_DESIGN_TIMEOUT_SECONDS)

    @model_validator(mode="after")
    def _scope_holds(self) -> DesignRequest:
        if not self.parts and not self.pages:
            raise ValueError("nothing in scope: no part to change and no page to add a section to")
        keys = [part_key(p.part, p.section_id) for p in self.parts]
        if len(set(keys)) != len(keys):
            raise ValueError("a part is in scope more than once")
        names = [e.name for e in self.examples]
        if len(set(names)) != len(names):
            raise ValueError("a worked example is named more than once")
        if self.scope == "part" and (len(self.parts) != 1 or self.pages):
            raise ValueError("a part-scope request is one part and no page")
        if self.scope == "page":
            if len(self.pages) != 1:
                raise ValueError("a page-scope request is one page")
            on_page = {s.id for s in self.pages[0].sections}
            if any(p.section_id not in on_page for p in self.parts if p.part == "section"):
                raise ValueError("a section in a page-scope request is not on its page")
        starts = [s.key for s in self.starting]
        if len(set(starts)) != len(starts):
            raise ValueError("a starting design is sent more than once")
        if any(p.start is not None and p.start not in starts for p in self.parts):
            raise ValueError("a part names a starting design that is not sent")
        if sum(p.current.bytes() for p in self.parts if p.current is not None) > MAX_DESIGN_OWN_BYTES:
            raise ValueError(f"the parts' own designs are over {MAX_DESIGN_OWN_BYTES} bytes together")
        if sum(s.bytes() for s in self.starting) > MAX_DESIGN_STARTING_BYTES:
            raise ValueError(f"the starting designs are over {MAX_DESIGN_STARTING_BYTES} bytes together")
        if sum(_files_bytes(w.html, w.css, w.js) for w in self.waiting) > MAX_DESIGN_WAITING_BYTES:
            raise ValueError(f"the waiting draft is over {MAX_DESIGN_WAITING_BYTES} bytes together")
        page_ids = {p.id for p in self.pages}
        new_keys: list[str] = []
        for draft in self.waiting:
            if draft.new_section is not None:
                new_keys.append(draft.new_section.key)
                if draft.new_section.page_id not in page_ids:
                    raise ValueError("a waiting new section's page is not in scope")
            elif part_key(draft.part, draft.section_id) not in keys:
                raise ValueError("a waiting draft's part is not in scope")
        if len(set(new_keys)) != len(new_keys):
            raise ValueError("the waiting draft names a new section key more than once")
        return self


class DesignCall(BaseModel):
    """One model call a draft made: the plan, or one part's."""

    model_config = _OUTBOUND

    call: Literal["plan", "part"]
    #: The part a part call drafted, as `part_label` names it; null for the plan.
    part: str | None = None
    usage: DesignUsage


class DesignAudit(BaseModel):
    """What produced the draft: the four fields every task's audit has, and
    every model call the draft made."""

    model_config = _OUTBOUND

    model_id: str
    prompt_version: str
    build_version: str | None = None
    organization_id: str
    calls: list[DesignCall] = Field(default_factory=list)


class DesignResponse(BaseModel):
    model_config = _OUTBOUND

    task: Literal["design"] = "design"
    #: Empty only for a decline: an ask the rules make impossible, with why
    #: in `notes`.
    parts: list[DesignPartDraft] = Field(max_length=MAX_DESIGN_DRAFT_PARTS)
    #: The ask needs more parts than one draft changes (Q1): the plan said so,
    #: or chose more than `MAX_DESIGN_DRAFT_PARTS` and was cut to its first
    #: six. Never set on a decline. It alone says so: `notes` repeats nothing
    #: of it, so the person reads it once, in the portal's own words.
    needs_more: bool = False
    #: What the person should know (a part it could not change as asked, what
    #: was left for the next round, or why it declined), one line each. Model
    #: text, written to the site's owner; shown to a super user only.
    notes: list[Annotated[str, Field(max_length=MAX_DESIGN_NOTE_CHARS)]] = Field(
        default_factory=list, max_length=MAX_DESIGN_NOTES
    )
    audit: DesignAudit
    #: Every call's usage, summed; `estimated` when any call's output was.
    usage: DesignUsage = Field(default_factory=DesignUsage)

    @model_validator(mode="after")
    def _parts_or_a_decline(self) -> DesignResponse:
        if not self.parts and not self.notes:
            raise ValueError("a design answer holds a part, or notes saying why it declined")
        return self
