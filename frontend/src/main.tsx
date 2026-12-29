import { useState } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { client, type Chat } from "./api";

import Session from "./Session";
import Sidebar from "./Sidebar";
import Workspace from "./Workspace";
import RunTrace from "./RunTrace";
import "@fontsource-variable/inter";
import "./style.css";
import "./history.css";

const api = client();
const cache = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
});
export function App() {
  const [expanded, toggle] = useState(() => window.innerWidth >= 800);
  const [current, select] = useState(
    () => new URLSearchParams(location.search).get("conversation") ?? "",
  );
  const [match, setMatch] = useState<number>();
  const [draft, reset] = useState(0);
  const [busy, setBusy] = useState(false);
  function go(chat?: Chat) {
    select(chat?.id ?? "");
    setMatch(chat?.snippet ? chat.match_id : undefined);
    reset((n) => n + 1);
    if (window.innerWidth < 800) toggle(false);
  }
  const trace = /^\/trace\/([a-zA-Z0-9-]+)\/?$/.exec(location.pathname);
  if (trace) return <RunTrace api={api} run={trace[1]} />;
  return (
    <div className="shell">
      <Sidebar {...{ api, expanded, toggle, current, go, busy }} />
      <main>
        <Workspace
          key={draft}
          openSidebar={expanded ? undefined : () => toggle(true)}
          {...{ api, current, select, busy, setBusy, match }}
        />
      </main>
    </div>
  );
}
const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <QueryClientProvider client={cache}>
      <Session api={api}>
        <App />
      </Session>
    </QueryClientProvider>,
  );
}
