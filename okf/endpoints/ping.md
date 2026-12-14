---
type: API Route
title: GET /ping
description: AgentCore health probe. Answers whether the process is up and whether an invocation is running, and deliberately never touches the model.
resource: GET /ping
tags: [agentcore, health]
timestamp: 2026-12-14
---

# GET /ping

Returns `{"status": "Healthy", "time_of_last_update": <unix seconds>}`, or
`"HealthyBusy"` while any [POST /invocations](/endpoints/invocations.md) is still
running. Required by AgentCore.

🔴 **Busy is what keeps a long draft alive.** The runtime's sessions end after
300 idle seconds (`idleRuntimeSessionTimeout` in `scripts/provision.py`), and
AgentCore counts a session reporting `Healthy` as idle even while a request is
in flight. Until 2026-12-14 the probe always said `healthy`, and every design
draft longer than about 5 minutes died as "Runtime initialization time
exceeded". The timestamp moves only when the status changes: one that advanced
on every probe would stop an idle container from ever being released.

⚠️ **It does not construct the Bedrock client, and must not start.** Doing so
would turn a misconfigured model id, a missing region or an IAM denial into a
failing health check — so the container would be reported unhealthy and recycled
instead of accepting a request and returning one clear typed error naming the
actual problem. Liveness and model reachability are separate questions and this
answers only the first.

The same reasoning holds in the sibling runtime, where it is written down for
the same reason: the instinct to make a health check "more thorough" is strong
and the failure it produces is a restart loop with no diagnosis in it.
