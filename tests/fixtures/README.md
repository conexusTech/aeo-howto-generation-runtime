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
