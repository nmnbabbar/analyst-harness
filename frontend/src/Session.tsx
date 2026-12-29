import { useEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ChartNoAxesColumn } from "lucide-react";
import { Unauthorized, type Api } from "./api";

export default function Session({
  api,
  children,
}: {
  api: Api;
  children: ReactNode;
}) {
  const cache = useQueryClient();
  const [state, setState] = useState<
    "checking" | "login" | "ready" | "offline"
  >("checking");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const logout = () => {
      cache.clear();
      setError("");
      setState("login");
    };
    window.addEventListener("analyst:logout", logout);
    return () => window.removeEventListener("analyst:logout", logout);
  }, [cache]);
  useEffect(() => {
    if (state !== "checking") return;
    const controller = new AbortController();
    api
      .request("auth/me", { signal: controller.signal })
      .then(() => setState("ready"))
      .catch((err) => {
        if (controller.signal.aborted) return;
        if (err instanceof Unauthorized) setState("login");
        else {
          setError(err.message);
          setState("offline");
        }
      });
    return () => controller.abort();
  }, [api, state]);
  if (state === "ready") return children;
  return (
    <div className="grid min-h-dvh place-items-center bg-[#f4f7f5] p-5">
      <section className="w-full max-w-md rounded-2xl border border-[#dbe3de] bg-white p-8 shadow-sm">
        <div className="mb-6 flex items-center gap-2 font-semibold text-[#116952]">
          <ChartNoAxesColumn /> Analyst
        </div>
        {state === "checking" ? (
          <p role="status">Checking the connection…</p>
        ) : (
          <>
            <h1 className="mb-3 text-2xl font-semibold">
              {state === "offline"
                ? "Backend unavailable"
                : "Sign in to your workspace"}
            </h1>
            {error && (
              <p className="mb-4 text-red-800" role="alert">
                {error}
              </p>
            )}
            {state === "offline" ? (
              <button
                onClick={() => {
                  setError("");
                  setState("checking");
                }}
              >
                Retry connection
              </button>
            ) : (
              <form
                onSubmit={async (event) => {
                  event.preventDefault();
                  const form = event.currentTarget;
                  const token = new FormData(form).get("token");
                  form.reset();
                  setError("");
                  setBusy(true);
                  try {
                    await api.request("auth/login", {
                      method: "POST",
                      headers: { "Content-Type": "application/json" },
                      body: JSON.stringify({ token }),
                    });
                    await api.request("auth/me");
                    setState("ready");
                  } catch (err) {
                    setError((err as Error).message);
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                <p className="mb-6 text-sm text-slate-600">
                  This browser will remember your session for seven days.
                </p>
                <label className="block text-sm font-medium">
                  Operator token
                  <input
                    className="mt-2 w-full rounded-lg border border-slate-300 p-3"
                    type="password"
                    name="token"
                    required
                    autoComplete="off"
                  />
                </label>
                <button
                  className="my-4 w-full justify-center bg-[#116952] p-3 text-white enabled:hover:bg-[#0a503c]"
                  disabled={busy}
                >
                  {busy ? "Signing in…" : "Sign in"}
                </button>
                <p className="text-xs leading-5 text-slate-600">
                  Default token file on Windows
                  <br />
                  <code className="break-all">
                    %LOCALAPPDATA%\AnalystHarness\api-token
                  </code>
                </p>
              </form>
            )}
          </>
        )}
      </section>
    </div>
  );
}
