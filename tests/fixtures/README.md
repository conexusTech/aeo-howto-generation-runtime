# Test fixtures

- `campaign-email.request.json` is a **copy** of aeo-backend's
  `src/backend/campaigns/drafting/__fixtures__/campaign-email.request.json`, the
  request the gateway's `RuntimeCampaignDrafter` spec sends. Tests read this
  copy, never the other repo. `scripts/record_campaign_stub_fixtures.py`
  refreshes it from aeo-backend when that checkout sits beside this one.
- `campaign-email.stub.*.json` are the stub's answers recorded by that script,
  identical to the copies it writes into aeo-backend's `__fixtures__/`.
  `tests/test_campaign_email_fixtures.py` replays them; re-record after any
  change to the stub.
- `talk-track.request.json` is the `talk_track` contract's request, **owned
  here** (decision TT-2) and written by hand. It carries no customer value
  (TT-1). The gateway copies it, and the three recordings below, into its own
  `__fixtures__/`; nothing here reads the gateway's copy.
- `talk-track.{stub,success,model-output-invalid}.json` are
  `{"request", "response"}` pairs recorded from the real handler by
  `scripts/record_talk_track_stub_fixtures.py` (into this directory only): the
  stub's answer, a scripted model's answer with usage, and the refusal a model
  that never called the tool gets, with the usage it spent.
  `tests/test_talk_track_fixtures.py` runs the script's `--check`, so the files
  must stay byte-equal to what the handler answers; re-record after any change
  to the stub, the handler or the response shape.
- `customer-message.{sms,email}.json` are the `customer_message` contract,
  **owned here** like the talk track's: each a hand-written request (one per
  channel, the pack as the gateway's `packFacts` lays it out, a note as its
  `note` section) and the stub's answer to it.
  `customer-message.success.json` is a scripted model's answer to the email
  request, with usage; `customer-message.model-output-invalid.json` the
  refusal a model that never called the tool gets on the text request, with
  the usage it spent. Every answer is recorded from the real handler by
  `scripts/record_customer_message_stub_fixtures.py` (into this directory
  only); `tests/test_customer_message_fixtures.py` runs its `--check`, so
  re-record after any change to the stub, the handler or the response shape.
  `customer-message.knowledge.json` is a hand-written email request carrying
  the business's writing brief (`brief`, source `brief`) and its knowledge on
  file (`knowledge`, source `knowledge`), with no `voice` section since the
  brief replaces it and one pinned `offers_note` line, and a scripted model's
  answer stating the warranty exactly as its `policy` fact states it and
  nothing from the note. **That answer is hand-written, like
  `success`'s, never a model's output: no recording here is a real model
  call.** The gateway copies all five into its own `__fixtures__/`.
- `review-reply.*.json` are the `review_reply` contract, **owned here** like
  the customer message's: five `{"request", "response"}` pairs, every request
  written by hand, every answer recorded from the real handler by
  `scripts/record_review_reply_stub_fixtures.py` (into this directory only).
  `five-star-matched` and `one-star-matched` are a scripted model's replies,
  with usage; `three-star-unmatched` and `empty-text` (a star-only rating with
  no name) the stub's; `model-output-invalid` the refusal of an HTML answer on
  the five-star request, with the usage it spent.
  **The scripted replies are hand-written, never a model's output: no
  recording here is a real model call.** The one-star review claims a free oil
  change was promised; its reply promises nothing.
  `tests/test_review_reply_fixtures.py` runs the script's `--check`; re-record
  after any change to the stub, the handler or the response shape. The
  gateway copies all five into its own `__fixtures__/`.
- `design/` holds **copies** of aeo-backend's design rules
  (`src/backend/sites/designs/rules/CLAUDE.md`) and its five worked examples
  (`rules/examples/`), for the tests only: the runtime keeps no copy, and the
  prompt always uses the rules and examples the request carries. Re-copy them
  when the gateway's change.
- `design.{example-header,new-section,unmatched,model-output-invalid,decline,deadline,page-scope,more-than-six,anchors,initial-content,new-sections-unavailable}.json`
  are the `design` contract, **owned here**: `{"request", "response"}` pairs,
  the requests built from those copies by `tests/test_design_contract.py`, the
  answers recorded from the real handler by
  `scripts/record_design_stub_fixtures.py` (the stub's three, the refusal a
  scripted plan choosing a part not in scope gets, with its usage, and a
  scripted decline: no part, one note, its usage, and a draft stopped at its
  deadline, `TIMED_OUT` with every call's usage, the stopped call's output
  estimated (`usage.estimated` true); one page in scope; eight
  parts in scope, six drafted with `needs_more` and the note that say so; two new sections
  anchored to each other; a new section with its starting content, a line
  not in the ask dropped with its note; and an
  ask for a new section where none can go, refused before any call). The
  scripted plans and parts are hand-written, never a model's output.
  Contract design-4.
  `tests/test_design_fixtures.py` runs the script's `--check`; re-record after
  any change to the stub, the handler, the response shape or the copies.
