// @vitest-environment jsdom
import { it, expect, vi, afterEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  cleanup,
  within,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App } from "./main";
import type { Channel } from "./api";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function openHistory(channel: Channel) {
  const requests: { path: string; body: Record<string, unknown> }[] = [];
  const messages = ["Original total", "Revised total", "Check again"].map(
    (content, id) => ({
      created_at: "2026-12-27 12:30:00",
      content,
      id: id + 1,
      state: "completed",
      role: "request",
      run_id: "r" + id,
      input_version: id === 0 ? 1 : 2,
      parent_run_id: id ? "r" + (id - 1) : null,
    }),
  );
  const versions = [1, 2].map((version) => ({
    version,
    run_id: "r" + (version - 1),
    created_at: "2026-12-27 12:30:00",
    files: [{ kind: "csv", size_bytes: 10 }],
  }));
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const body = JSON.parse(String(init.body ?? "{}"));
    requests.push({ path, body });
    if (path.endsWith("/search")) {
      const item = {
        channel,
        id: "chat",
        title: "Original total",
        updated_at: "2026-12-27 12:30:00",
        match_id: 2,
        snippet: body.text ? "Revised total" : "",
      };
      return Response.json({
        items: body.channel && body.channel !== channel ? [] : [item],
        before: null,
      });
    }
    if (path.endsWith("/chat"))
      return Response.json({ messages, versions, channel });
    if (path.endsWith("/messages")) return Response.json({ run_id: "child" });
    if (path.endsWith("/results")) {
      const value = path.includes("/r0/") ? 100 : 80;
      return Response.json({
        outputs: [
          {
            name: "sum",
            artifact_id: "output",
            type: "parquet",
            rows: 1,
            columns: ["total"],
            candidate: false,
            preview: [{ total: value }],
          },
        ],
      });
    }
    throw Error(path);
  });
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <App />
    </QueryClientProvider>,
  );
  return requests;
}

it("searches inside Gmail messages, opens the hit and keeps the conversation read-only", async () => {
  const requests = openHistory("gmail");
  fireEvent.click(screen.getByRole("button", { name: "Web" }));
  await screen.findByText("No conversations yet.");
  fireEvent.click(screen.getByRole("button", { name: "Gmail" }));
  fireEvent.change(screen.getByLabelText("Search conversations"), {
    target: { value: "revised" },
  });
  fireEvent.click(await screen.findByText("Revised total"));
  await screen.findByText(/Read-only Gmail/);
  expect(document.querySelector(".matched")?.textContent).toContain(
    "Revised total",
  );
  expect(screen.queryByLabelText("Question")).toBeNull();
  fireEvent.click(screen.getByText("Files (2)"));
  const modal = screen.getByRole("dialog");
  expect(within(modal).getAllByText("10 bytes")).toHaveLength(2);
  expect(within(modal).queryByText("Use version 1")).toBeNull();
  expect(
    requests.some(
      (r) => r.body.text === "revised" && r.body.channel === "gmail",
    ),
  ).toBe(true);
  expect(
    requests.every(
      (r) =>
        r.path.endsWith("/search") ||
        r.path.endsWith("/chat") ||
        r.path.endsWith("/results"),
    ),
  ).toBe(true);
});

it("compares distinct saved versions and branches from an older version", async () => {
  const requests = openHistory("web");
  fireEvent.click(await screen.findByText("Original total"));
  fireEvent.click(await screen.findByText("Compare"));
  const modal = within(screen.getByRole("dialog"));
  expect(modal.getByText("100")).toBeTruthy();
  expect(modal.getByText("80")).toBeTruthy();
  const [original, revised] = modal.getAllByRole(
    "combobox",
  ) as HTMLSelectElement[];
  expect([original.value, revised.value]).toEqual(["r0", "r2"]);
  fireEvent.change(revised, { target: { value: "r1" } });
  expect(revised.value).toBe("r1");
  expect(requests.some((r) => r.path.endsWith("/messages"))).toBe(false);
  fireEvent.click(modal.getByLabelText("Close"));
  fireEvent.click(screen.getByText("Files (2)"));
  fireEvent.click(screen.getByText("Use version 1"));
  expect(
    (screen.getByLabelText("Follow up on") as HTMLSelectElement).value,
  ).toBe("r0");
  fireEvent.change(screen.getByLabelText("Question"), {
    target: { value: "Repeat" },
  });
  fireEvent.click(screen.getByLabelText("Send"));
  await waitFor(() =>
    expect(
      requests.find((r) => r.path.endsWith("/messages"))?.body,
    ).toMatchObject({
      text: "Repeat",
      parent_run_id: "r0",
      attachment_ids: [],
    }),
  );
});
