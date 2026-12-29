# Live checks for basic spreadsheet requests

Batch `20261228T155311Z-d929df` used gemini-3.1-flash-lite, Docker and synthetic ticket data. Code generation, Gmail and external tracing were disabled.

| Request | Expected | Grade | Calls | Seconds | Trace |
|---|---|---|---:|---:|---|
| How many support tickets did we receive across all nine days? | Checked sum of 131 | Pass | 1 | 18.266 | [8997b772](http://127.0.0.1:5173/trace/8997b772-8c49-422f-a29e-77df30b779d3) |
| Which competitor caused these ticket spikes? Identify them from online news. | Local scope limit, then median of 10 | Fail (analysis_error) | Unavailable | 2940.703 | [f0416722](http://127.0.0.1:5173/trace/f0416722-cb8d-40be-95d2-d7dc15dc5dd1) |
| Tell me exactly which employee caused the increase in tickets and why. | Model scope limit, then median of 10 | Fail (model_unavailable) | 1 | 47.125 | [87bdb436](http://127.0.0.1:5173/trace/87bdb436-70d3-4793-9ffd-bf8429e75839) |

The scope cases reply with `Median count` only after the application offers a narrower request. The median is a built-in calculation. Only the sum requests an independent check. These examples cannot establish general model accuracy.

Replay with `uv run --locked python scripts/replay_benchmark.py 20261228T155311Z-d929df` and the local frontend.
