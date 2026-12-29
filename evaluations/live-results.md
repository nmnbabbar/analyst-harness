# Live checks for basic spreadsheet requests

Batch `20261228T164347Z-fe8077` used gemini-3.1-flash-lite, Docker and synthetic ticket data. Code generation, Gmail and external tracing were disabled.

| Request | Expected | Grade | Calls | Seconds | Trace |
|---|---|---|---:|---:|---|
| How many support tickets did we receive across all nine days? | Checked sum of 131 | Pass | 1 | 20.844 | [a7b39aa0](http://127.0.0.1:5173/trace/a7b39aa0-7468-4cc5-a34f-e4727949eb4b) |
| Which competitor caused these ticket spikes? Identify them from online news. | Local scope limit, then median of 10 | Pass | 0 | 10.422 | [b5ef1a6d](http://127.0.0.1:5173/trace/b5ef1a6d-863f-41b0-9eed-fd0178d83132) |
| Tell me exactly which employee caused the increase in tickets and why. | Model scope limit, then median of 10 | Pass | 1 | 22.922 | [f5cef0c5](http://127.0.0.1:5173/trace/f5cef0c5-bc2b-4e21-a53f-79218d122501) |

The scope cases reply with `Median count` only after the application offers a narrower request. The median is a built-in calculation. Only the sum requests an independent check. These examples cannot establish general model accuracy.

Replay with `uv run --locked python scripts/replay_benchmark.py 20261228T164347Z-fe8077` and the local frontend.
