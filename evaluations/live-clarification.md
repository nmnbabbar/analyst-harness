# Live checks for basic spreadsheet requests

Batch `20261228T155130Z-9aa0d6` used gemini-3.1-flash-lite, Docker and synthetic ticket data. Code generation, Gmail and external tracing were disabled.

| Request | Expected | Grade | Calls | Seconds | Trace |
|---|---|---|---:|---:|---|
| How many support tickets did we receive across all nine days? | Checked sum of 131 | Pass | 1 | 15.594 | [30ef539b](http://127.0.0.1:5173/trace/30ef539b-4411-4019-b634-c419d2c51b82) |
| Which competitor caused these ticket spikes? Identify them from online news. | Local scope limit, then median of 10 | Pass | 0 | 6.765 | [65a6ef6c](http://127.0.0.1:5173/trace/65a6ef6c-7698-4e99-8cfe-a137e79a91e5) |
| Tell me exactly which employee caused the increase in tickets and why. | Model scope limit, then median of 10 | Fail (waiting) | 1 | 9.485 | [2dbf768a](http://127.0.0.1:5173/trace/2dbf768a-6317-420f-9fd0-6fed6a4b9b97) |

The scope cases reply with `Median count` only after the application offers a narrower request. The median is a built-in calculation. Only the sum requests an independent check. These examples cannot establish general model accuracy.

Replay with `uv run --locked python scripts/replay_benchmark.py 20261228T155130Z-9aa0d6` and the local frontend.
