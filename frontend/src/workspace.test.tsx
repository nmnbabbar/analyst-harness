// @vitest-environment jsdom
import { it, expect, vi, afterEach } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App } from "./main";
import Results, { Card } from "./Results";
import { client, send, events, type Output, type Evidence } from "./api";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
const api = client();
const item: Output = {
  name: "total",
  artifact_id: "approved",
  check_id: "check",
  candidate: false,
  columns: ["sum_count"],
  rows: 1,
  preview: [{ sum_count: 131 }],
  type: "parquet",
};
const evidence: Evidence = {
  verdict: "pass",
  approved_id: "approved",
  check_id: "check",
  rule: { kind: "sum", column: "count" },
  facts: { value: "131", rows: 9, included: 9 },
};

it("uploads the dropped file, streams progress, answers a clarification and shows the checked result", async () => {
  const payloads: unknown[] = [];
  const mock = vi.fn(async (path: string, init: RequestInit) => {
    expect(init.headers).toMatchObject({ "X-Analyst-Workspace": "1" });
    expect(init.headers).not.toHaveProperty("Authorization");
    if (path.endsWith("/search"))
      return Response.json({ items: [], before: null });
    if (path.endsWith("/conversations")) return Response.json({ id: "chat" });
    if (path.endsWith("/attachments")) {
      expect(((init.body as FormData).get("file") as File).name).toBe(
        "tickets.csv",
      );
      return Response.json({ id: "file" });
    }
    if (path.endsWith("/messages")) {
      payloads.push(JSON.parse(String(init.body)));
      return Response.json({ run_id: "run" });
    }
    if (path.endsWith("/events"))
      return new Response("id: 1\nevent: inspect.started\ndata: {}\n\n");
    if (path.endsWith("/results"))
      return Response.json({ outputs: [item], checks: [evidence] });
    if (path.endsWith("/chat")) {
      const count = mock.mock.calls.filter(([url]) =>
        url.endsWith("/events"),
      ).length;
      const state =
        count === 0
          ? "queued"
          : payloads.length === 1
            ? "waiting"
            : "completed";
      const messages = ["total?", "Which column?", "count"]
        .slice(0, state === "queued" ? 1 : state === "waiting" ? 2 : 3)
        .map((content, id) => ({
          content,
          id,
          role: ["request", "clarification", "answer"][id],
          run_id: "run",
          state,
        }));
      return Response.json({ messages });
    }
    throw Error(path);
  });
  vi.stubGlobal("fetch", mock);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <App />
    </QueryClientProvider>,
  );
  fireEvent.drop(window, {
    dataTransfer: { files: [new File(["count\n131"], "tickets.csv")] },
  });
  expect(screen.getByText("tickets.csv")).toBeTruthy();
  function ask(value: string) {
    fireEvent.change(screen.getByLabelText("Question"), { target: { value } });
    fireEvent.click(screen.getByLabelText("Send"));
  }
  ask("total?");
  await screen.findByText("Which column?");
  expect(screen.queryByLabelText("Files")).toBeNull();
  ask("count");
  await screen.findByText("Calculation verified");
  expect(screen.getByText("131")).toBeTruthy();
  expect(payloads).toEqual([
    { text: "total?", attachment_ids: ["file"], allow_code: false },
    { text: "count", answer_to: "run" },
  ]);
});
it("explains plan failures and shows the run ID without raw diagnostics", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ error: "invalid_plan" })),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Results api={api} run="failed-run" failed />
    </QueryClientProvider>,
  );
  const message = (await screen.findByRole("alert")).textContent;
  expect(message).toContain("exact column names");
  expect(message).toContain("failed-run");
  expect(message).not.toContain("invalid_plan");
});

it.each([
  ["execution_error", "failed in the sandbox"],
  ["flag_mismatch", "spike flags failed verification"],
])("explains a failed repair for %s", async (error, explanation) => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ error, repaired: true })),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Results api={api} run="failed-run" failed />
    </QueryClientProvider>,
  );
  const message = (await screen.findByRole("alert")).textContent;
  expect(message).toContain("one repair attempt");
  expect(message).toContain(explanation);
  expect(message).not.toContain(error);
});

it("rejects unsupported drops without uploading", () => {
  const mock = vi.fn(async (_path: string) =>
    Response.json({ items: [], before: null }),
  );
  vi.stubGlobal("fetch", mock);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <App />
    </QueryClientProvider>,
  );
  fireEvent.drop(window, {
    dataTransfer: { files: [new File(["bad"], "sheet.xls")] },
  });
  expect(screen.getByRole("alert").textContent).toContain("CSV or XLSX");
  expect(mock.mock.calls.every(([path]) => path.endsWith("/search"))).toBe(
    true,
  );
});
it("limits the displayed columns and switches chart type", async () => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
      unobserve() {}
    },
  );
  render(
    <Card
      api={api}
      item={{
        ...item,
        rows: 20,
        columns: ["day", "count", "hidden"],
        preview: [
          { day: "A", count: 9 },
          { day: "B", count: 10 },
        ],
      }}
      checks={[]}
    />,
  );
  expect(screen.getByText(/2 of 20 rows/)).toBeTruthy();
  expect(screen.queryByText("hidden")).toBeNull();
  fireEvent.click(await screen.findByText("Line chart", {}, { timeout: 5000 }));
  expect(screen.getByText("Bar chart")).toBeTruthy();
  fireEvent.click(screen.getByText("Hide chart"));
  expect(screen.queryByLabelText("Chart measure")).toBeNull();
});
it("reuses previous inputs on a follow-up", async () => {
  const mock = vi.fn(async (_url: string, _init: RequestInit) =>
    Response.json({ run_id: "next" }),
  );
  vi.stubGlobal("fetch", mock);
  await send(api, "chat", "Again", [], {}, undefined, "previous");
  expect(JSON.parse(String(mock.mock.calls[0][1].body))).toEqual({
    text: "Again",
    attachment_ids: [],
    parent_run_id: "previous",
  });
});
it("never publishes candidates or labels unrelated evidence as verified", () => {
  const view = render(
    <Card api={api} item={{ ...item, candidate: true }} checks={[evidence]} />,
  );
  expect(screen.queryByText("131")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
  view.rerender(
    <Card
      api={api}
      item={item}
      checks={[{ ...evidence, approved_id: "other" }]}
    />,
  );
  expect(screen.queryByText("Calculation verified")).toBeNull();
  expect(screen.getByText("File verified")).toBeTruthy();
});
it("downloads Excel directly from FastAPI", async () => {
  const mock = vi.fn(
    async (_url: string, _init: RequestInit) => new Response("workbook"),
  );
  vi.stubGlobal("fetch", mock);
  vi.stubGlobal("URL", {
    createObjectURL: () => "blob:book",
    revokeObjectURL: vi.fn(),
  });
  const click = vi
    .spyOn(HTMLAnchorElement.prototype, "click")
    .mockImplementation(() => {});
  render(<Card api={api} item={{ ...item, type: "xlsx" }} checks={[]} />);
  fireEvent.click(screen.getByText("Download Excel workbook"));
  await waitFor(() => expect(click).toHaveBeenCalledOnce());
  expect(mock.mock.calls[0]).toEqual([
    "http://127.0.0.1:8000/api/v1/artifacts/approved/download",
    { credentials: "include", headers: { "X-Analyst-Workspace": "1" } },
  ]);
});
it("handles fragmented SSE frames and resumes from the last complete event", async () => {
  const stream = new ReadableStream({
    start(c) {
      for (const part of [
        "id: 8\nevent: che",
        "ck.started\ndata: {}\n",
        "\nid: 9\n",
      ])
        c.enqueue(new TextEncoder().encode(part));
      c.close();
    },
  });
  const mock = vi.fn(
    async (_url: string, _init: RequestInit) => new Response(stream),
  );
  vi.stubGlobal("fetch", mock);
  const show = vi.fn(),
    cursor = { id: 7 };
  await events(api, "run", new AbortController().signal, cursor, show);
  expect(mock.mock.calls[0][1].headers).toMatchObject({ "Last-Event-ID": "7" });
  expect(cursor.id).toBe(8);
  expect(show).toHaveBeenCalledWith("Checking the result");
});
