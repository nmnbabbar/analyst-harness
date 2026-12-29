import { useState, useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { LoaderCircle, Workflow } from "lucide-react";
import { type Api, type RunEvent, events } from "./api";

export function useProgress(
  api: Api,
  run: string,
  enabled: boolean,
  current?: string,
  gmail = false,
  live = false,
) {
  const [rows, setRows] = useState<RunEvent[]>([]);
  const [connection, setConnection] = useState("Loading trace…");
  const [label, show] = useState("Starting analysis");
  const query = useQueryClient();
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    const cursor = { id: 0 };
    setRows([]);
    let timer: number;
    let refresh: number;
    let last = "";
    async function follow() {
      try {
        await events(api, run, controller.signal, cursor, show, (row) => {
          if (controller.signal.aborted || current) return;
          last = row.event;
          setConnection("");
          setRows((prev) => [...prev, row]);
          if (live || gmail) {
            window.clearTimeout(refresh);
            refresh = window.setTimeout(() => {
              void query.invalidateQueries({ queryKey: ["trace", run] });
            }, 250);
          }
        });
        if (controller.signal.aborted) return;
        setConnection(cursor.id ? "" : "No events were recorded for this run.");
        if (!current) {
          if (
            !gmail ||
            [
              "delivery.sent",
              "delivery.verified",
              "delivery.already_sent",
            ].includes(last)
          )
            return;
        }
      } catch {
        if (controller.signal.aborted) return;
        setConnection("Trace unavailable. Reconnecting…");
        show("Reconnecting…");
      }
      if (current)
        await query.invalidateQueries({ queryKey: ["chat", current] });
      if (!controller.signal.aborted)
        timer = window.setTimeout(follow, current ? 1800 : 5000);
    }
    follow();
    return () => {
      controller.abort();
      clearTimeout(timer);
      clearTimeout(refresh);
    };
  }, [api, run, current, query, enabled, gmail, live]);
  return { label, rows, connection };
}

export default function Progress({
  api,
  run,
  current,
  state,
}: {
  api: Api;
  run: string;
  current: string;
  state: string;
}) {
  const active = state === "queued" || state === "running";
  const { label } = useProgress(api, run, active, current);
  return (
    <div className="traceBar">
      {active && (
        <div role="status" className="flex items-center gap-2">
          <LoaderCircle className="animate-spin text-emerald-700" />
          {label}
        </div>
      )}
      <a className="toolButton" href={"/trace/" + run}>
        <Workflow />
        View Trace
      </a>
    </div>
  );
}
