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
