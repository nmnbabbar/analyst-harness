import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  LoaderCircle,
  Pause,
  X,
  Workflow,
  CircleHelp,
} from "lucide-react";
import type { Api } from "./api";
import { timeline, type TraceStep } from "./trace";
import TraceInspector, { duration, type Overview } from "./TraceInspector";
import { useProgress } from "./Progress";
import "./trace.css";

function Marker({ status }: { status: TraceStep["status"] }) {
  const Icon =
    status === "Running"
      ? LoaderCircle
      : status === "Waiting"
        ? Pause
        : ["Rejected", "Interrupted", "Failed"].includes(status)
          ? X
          : ["Review", "Unknown"].includes(status)
            ? CircleHelp
            : Check;
  return (
    <span className="marker">
      <Icon className={status === "Running" ? "animate-spin" : ""} />
    </span>
  );
}

export default function RunTrace({ api, run }: { api: Api; run: string }) {
  const query = useQuery({
    queryKey: ["trace", run],
    queryFn: ({ signal }) =>
      api.json<Overview>("analyses/" + run + "/trace", { signal }),
    retry: false,
  });
  const info = query.data;
  const active = info?.state === "queued" || info?.state === "running";
  const live = useRef(false);
  if (active) live.current = true;
  const { rows, connection } = useProgress(
    api,
    run,
    !!info,
    undefined,
    info?.channel === "gmail",
    live.current,
  );
  const steps = timeline(rows);
  const [selected, select] = useState<number | null>(
    () => Number(location.hash.slice(1)) || null,
  );
  const index =
    selected == null
      ? live.current
        ? steps.length - 1
        : 0
      : Math.max(
          0,
          steps.findIndex((s) => s.id === selected),
        );
  const step = steps[index];
  const first = rows[0]?.recorded_ms;
  const last = rows.at(-1);
  const time =
    first != null && last?.recorded_ms != null
      ? duration(last.recorded_ms - first)
      : "Unavailable";
  const calls =
    first == null && !last?.model_calls ? "Unavailable" : last?.model_calls;
  const list = useRef<HTMLOListElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    list.current
      ?.querySelector('[aria-current="step"]')
      ?.scrollIntoView?.({ block: "nearest" });
    if (panel.current) panel.current.scrollTop = 0;
  }, [step?.id]);
  function choose(i: number) {
    select(steps[i].id);
    history.replaceState(null, "", "#" + steps[i].id);
  }
  if (!info)
    return (
      <div className="traceEmpty">
        <a href="/">← Workspace</a>
        <p>
          {query.isLoading
            ? "Reading trace…"
            : "Trace unavailable. Check the run link and your access."}
        </p>
        {query.isError && (
          <button onClick={() => query.refetch()}>Retry</button>
        )}
      </div>
    );
  const messages = info.messages;
  return (
    <main className="explorer">
      <div className="traceTop">
        <div>
          <a
            href={"/?conversation=" + encodeURIComponent(info.conversation_id)}
          >
            <ArrowLeft />
            Back to conversation
          </a>
          <span>
            <Workflow />
            Analysis trace
          </span>
          <code>Run {run.slice(0, 8)}</code>
        </div>
      </div>
      <section className="traceSummary">
        <h1>{messages.request ?? "Analysis"}</h1>
        <div className="stats">
          <b data-state={info.state}>{info.state}</b>
          <span>{info.channel === "gmail" ? "Gmail" : "Web"}</span>
          <span title="From the first event to the latest, including waits">
            {time} elapsed
          </span>
          <span>
            {calls ?? "—"} LLM {calls === 1 ? "call" : "calls"}
          </span>
          <span>{info.repaired ? "1 repair" : "0 repairs"}</span>
          {active && (
            <button
              onClick={() => {
                select(null);
                history.replaceState(null, "", location.pathname);
              }}
            >
              {selected == null ? "Following live" : "Follow live"}
            </button>
          )}
        </div>
      </section>
      <div className="story">
        <section className="flow">
          <div className="flowHead">
            Execution story <small>{steps.length} steps</small>
          </div>
          {connection && <p role="status">{connection}</p>}
          {rows.length > 0 && first == null && (
            <p>Some details are unavailable for this older run.</p>
          )}
          <ol ref={list} aria-label="Execution steps">
            {steps.map((s, i) => (
              <li key={s.id} data-status={s.status}>
                <button
                  onClick={() => choose(i)}
                  aria-current={index === i ? "step" : undefined}
                >
                  <Marker status={s.status} />
                  <span>
                    {s.title}
                    <small>
                      {s.status}
                      {s.tool && " · " + s.tool}
                    </small>
                  </span>
                  {s.duration != null && <time>{duration(s.duration)}</time>}
                </button>
              </li>
            ))}
          </ol>
        </section>
        <section className="inspector">
          {step ? (
            <>
              <div className="stepBody" ref={panel}>
                <div className="eyebrow">
                  Step {index + 1} of {steps.length}
                </div>
                <div className="stepTitle" data-status={step.status}>
                  <h2>{step.title}</h2>
                  <b>{step.status}</b>
                </div>
                <TraceInspector
                  key={step.id}
                  api={api}
                  run={run}
                  info={info}
                  step={step}
                  links={steps.flatMap((s, i) =>
                    s.stage === "execute" && s.attempt
                      ? [{ id: s.attempt, index: i }]
                      : [],
                  )}
                  choose={choose}
                />
              </div>
              <div className="stepActions">
                <button disabled={index <= 0} onClick={() => choose(index - 1)}>
                  <ArrowLeft />
                  Previous step
                </button>
                <button
                  disabled={index >= steps.length - 1}
                  onClick={() => choose(index + 1)}
                >
                  Next step
                  <ArrowRight />
                </button>
              </div>
            </>
          ) : (
            <div className="stepBody">
              <h2>Run overview</h2>
              <p>
                {info.channel === "gmail" ? "Gmail" : "Web"} ·{" "}
                {info.files.length} input files
              </p>
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
