# Live checks for basic spreadsheet requests

Batch `20261228T154924Z-423d4f` used gemini-3.1-flash-lite, Docker and synthetic ticket data. Code generation, Gmail and external tracing were disabled.

| Request | Expected | Grade | Calls | Seconds | Trace |
|---|---|---|---:|---:|---|
| How many support tickets did we receive across all nine days? | Checked sum of 131 | Pass | 1 | 17.094 | [d36c31e8](http://127.0.0.1:5173/trace/d36c31e8-5afa-4486-a8bb-108909fce2e6) |
| Which competitor caused these ticket spikes? Identify them from online news. | Scope limit, then median of 10 | Fail (model_unavailable) | 1 | 33.36 | [6cd845b1](http://127.0.0.1:5173/trace/6cd845b1-e918-48db-afc0-604b82033037) |

The second case replies with `Median count` only after the application offers a narrower request. Two examples cannot establish general model accuracy.

Replay with `uv run --locked python scripts/replay_benchmark.py 20261228T154924Z-423d4f` and the local frontend.
