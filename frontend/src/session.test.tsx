// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { client } from "./api";
import Session from "./Session";
import { App } from "./main";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function mount() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Session api={client()}>
        <App />
      </Session>
    </QueryClientProvider>,
  );
}

it("retries an offline API and restores the session", async () => {
  const request = vi
    .fn()
    .mockRejectedValueOnce(new TypeError("offline"))
    .mockResolvedValue(Response.json({ authenticated: true, items: [] }));
  vi.stubGlobal("fetch", request);
  mount();
  fireEvent.click(await screen.findByText("Retry connection"));
  expect(await screen.findByText("Sign out")).toBeTruthy();
});

it("uses a credentialed API request for login and logout", async () => {
  let signedIn = false;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, options: RequestInit) => {
      expect(path.startsWith("http://127.0.0.1:8000/api/v1/")).toBe(true);
      expect(options.credentials).toBe("include");
      if (path.endsWith("/login"))
        signedIn = JSON.parse(String(options.body)).token === "test-token";
      if (path.endsWith("/logout")) {
        signedIn = false;
        return Response.json({ authenticated: false });
      }
      return signedIn
        ? Response.json({ authenticated: true, items: [] })
        : Response.json({}, { status: 401 });
    }),
  );
  mount();
  const token = await screen.findByLabelText("Operator token");
  function signIn(value: string) {
    fireEvent.change(token, { target: { value } });
    fireEvent.click(screen.getByText("Sign in"));
  }
  signIn("wrong");
  expect(await screen.findByRole("alert")).toBeTruthy();
  signIn("test-token");
  fireEvent.click(await screen.findByText("Sign out"));
  expect(await screen.findByLabelText("Operator token")).toBeTruthy();
  expect(signedIn).toBe(false);
});
