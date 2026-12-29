// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App } from "./main";
import { timeline } from "./trace";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  history.replaceState({}, "", "/");
});
const frame = (id: number, event: string, data: object = {}) =>
  "id: " +
  id +
  "\nevent: " +
  event +
  "\ndata: " +
  JSON.stringify({ recorded_ms: id * 100, model_calls: 0, ...data }) +
  "\n\n";
function page(stream: () => Response, extra: object = {}) {
  const requests: string[] = [];
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    requests.push(path);
    expect(init.method ?? "GET").toBe("GET");
    if (path.endsWith("/trace"))
      return Response.json({
        state: "completed",
        channel: "web",
        conversation_id: "chat",
        files: [],
        attempts: [],
        replies: [],
        messages: { request: "Find ticket spikes" },
        plans: [],
        validation_errors: [],
        ...extra,
      });
    if (path.endsWith("/events")) return stream();
    if (path.endsWith("/scripts/second"))
      return Response.json({
        language: "py",
        source: "import pandas\n# <img src=test>",
        diff: ["---", "+++", "@@", "-x >= limit", "+x > limit"],
      });
    if (path.endsWith("/results"))
      return Response.json({
        outputs: [
          {
            name: "daily",
            attempt_id: "second",
            artifact_id: "a",
            candidate: true,
          },
        ],
      });
    throw Error(path);
  });
  history.replaceState({}, "", "/trace/run");
  render(
    <QueryClientProvider client={new QueryClient()}>
      <App />
    </QueryClientProvider>,
  );
  return requests;
}
it("follows a live run on the dedicated page and keeps both attempts", async () => {
  let send!: (s: string) => void;
  const stream = new ReadableStream({
    start(c) {
      send = (s) => c.enqueue(new TextEncoder().encode(s));
    },
  });
  const requests = page(() => new Response(stream), {
    state: "running",
    repaired: true,
    attempts: [{ attempt_id: "second", file_type: "py" }],
  });
  send(
    frame(1, "analysis.queued") +
      frame(2, "check.started", { rule: "spikes", model_calls: 2 }),
  );
  await screen.findByText("2 LLM calls");
  send(
    frame(3, "check.ready", {
      reason: "flag_mismatch",
      retry: 1,
      duration_ms: 411,
    }) +
      frame(4, "prepare.started", { tool: "run_python", retry: 1 }) +
      frame(5, "prepare.executing", {
        attempt_id: "second",
        duration_ms: 400,
      }) +
      frame(6, "check.started", { rule: "spikes" }) +
      frame(7, "check.completed", { duration_ms: 23 }) +
      frame(8, "analysis.completed", { model_calls: 3 }),
  );
  await screen.findByText("3 LLM calls");
  expect(screen.getAllByRole("listitem").map((s) => s.dataset.status)).toEqual([
    "Done",
    "Rejected",
    "Done",
    "Passed",
    "Done",
  ]);
  fireEvent.click(screen.getByText("411 ms"));
  expect(await screen.findByText(/strict threshold/)).toBeTruthy();
  expect(requests.some((p) => p.includes("scripts/"))).toBe(false);
  fireEvent.click(screen.getByText("Next step"));
  expect(await screen.findByText("-x >= limit")).toBeTruthy();
  expect(screen.getByText("+x > limit")).toBeTruthy();
  expect(location.hash).toBe("#4");
  expect(document.querySelector("img")).toBeNull();
  expect(screen.getByText("700 ms elapsed")).toBeTruthy();
  expect(requests.filter((s) => s.endsWith("/events"))).toHaveLength(1);
});
it("links a result to its own execution and keeps unverified files withheld", async () => {
  page(
    () =>
      new Response(
        frame(1, "execute.started", {
          attempt_id: "second",
          tool: "run_python",
        }) +
          frame(2, "execute.completed") +
          frame(3, "analysis.completed"),
      ),
  );
  fireEvent.click(await screen.findByText("Analysis complete"));
  expect(await screen.findByText(/cannot be previewed/)).toBeTruthy();
  fireEvent.click(await screen.findByText(/View execution in step 1/));
  expect(location.hash).toBe("#1");
  expect(screen.getByText("Current Docker configuration")).toBeTruthy();
});
it("opens saved Gmail history and links back to its conversation", async () => {
  const requests = page(
    () =>
      new Response(
        frame(1, "analysis.queued") +
          frame(2, "route.local", { reason: "local_match" }) +
          frame(3, "analysis.completed") +
          frame(4, "delivery.sent"),
      ),
    { channel: "gmail", replies: [{ kind: "result", status: "sent" }] },
  );
  await screen.findByText("0 LLM calls");
  expect(
    screen
      .getByRole("link", { name: /Back to conversation/ })
      .getAttribute("href"),
  ).toBe("/?conversation=chat");
  fireEvent.click(screen.getByText("Local routing"));
  expect(screen.getByText(/No model was needed/)).toBeTruthy();
  fireEvent.click(screen.getByText("Gmail reply sent"));
  expect(screen.getByText("result · sent")).toBeTruthy();
  expect(
    requests.every((p) => p.endsWith("/trace") || p.endsWith("/events")),
  ).toBeTruthy();
});
it("keeps interrupted steps separate from a resumed execution", () => {
  const rows = [
    "inspect.started",
    "recovery.checkpoint",
    "analysis.queued",
    "inspect.started",
    "inspect.planning",
  ].map((event, id) => ({ id, event }));
  expect(timeline(rows).map((s) => s.status)).toEqual([
    "Interrupted",
    "Done",
    "Done",
    "Done",
  ]);
});
it("shows unavailable measurements and verdicts for older history", async () => {
  expect(
    timeline([
      { id: 1, event: "check.started" },
      { id: 2, event: "check.planning" },
    ])[0].status,
  ).toBe("Unknown");
  page(
    () => new Response(frame(1, "analysis.completed", { recorded_ms: null })),
  );
  await waitFor(() => expect(screen.getByText(/older run/)).toBeTruthy());
  expect(screen.getByText("Unavailable elapsed")).toBeTruthy();
});
it("shows schema and a validated plan with tool arguments", async () => {
  page(
    () =>
      new Response(
        frame(1, "inspect.started") +
          frame(2, "inspect.planning") +
          frame(3, "route.local", { revision: 0 }) +
          frame(4, "prepare.started", {
            tool: "chart",
            revision: 0,
            step_index: 0,
          }) +
          frame(5, "prepare.executing"),
      ),
    {
      files: [
        {
          alias: "data0",
          size_bytes: 20,
          file_type: "csv",
          sheets: [{ sheet: "data", rows: 9, columns: ["date", "count"] }],
        },
      ],
      plans: [
        {
          objective: "Plot tickets",
          steps: [
            {
              tool: "chart",
              args: { kind: "line" },
              inputs: ["data0"],
              output: "chart",
            },
          ],
        },
      ],
    },
  );
  await screen.findByText("date");
  fireEvent.click(screen.getByText("Next step"));
  expect(screen.getByText("Plot tickets")).toBeTruthy();
  fireEvent.click(screen.getByText("Next step"));
  expect(screen.getByText(/"kind": "line"/)).toBeTruthy();
});
