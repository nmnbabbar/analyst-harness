import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { Api, Result, Step } from "./api";
import type { TraceStep } from "./trace";
import TraceCode from "./TraceCode";
import Results from "./Results";

type Attempt = {
  attempt_id: string;
  file_type: string;
  status: string;
  duration_ms: number | null;
  error_code?: string;
  input_ids: string[];
  candidate_id?: string;
  approved_id?: string;
  verdict?: string;
  reason?: string;
  version?: number;
};
type Plan = {
  objective: string;
  assumptions: string[];
  steps: (Step & { inputs: string[] })[];
};
export type Overview = {
  conversation_id: string;
  channel: string;
  state: string;
  messages: Record<string, string>;
  files: {
    alias: string;
    file_type: string;
    size_bytes: number;
    artifact_id: string;
    sheets?: { sheet: string; rows: number; columns: string[] }[];
  }[];
  input_version: number | null;
  allow_code: number;
  repaired: boolean;
  image: string;
  plans: Plan[];
  attempts: Attempt[];
  rule?: { kind: string; column?: string };
  replies: { kind: string; status: string }[];
  validation_errors: { call: number; reason: string }[];
};
export function duration(ms?: number | null) {
  if (ms == null || ms < 0) return "Unavailable";
  return ms < 1000 ? ms + " ms" : (ms / 1000).toFixed(2) + " s";
}
function Fields({
  items,
}: {
  items: Record<string, string | number | undefined>;
}) {
  return (
    <dl className="fields">
      {Object.entries(items).map(
        ([label, value]) =>
          value != null && (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ),
      )}
    </dl>
  );
}
function PlanView({ plan }: { plan: Plan }) {
  return (
    <>
      <h3>Accepted plan</h3>
      <p>{plan.objective}</p>
      {plan.assumptions?.map((a, i) => (
        <p key={i}>Assumption · {a}</p>
      ))}
      <ol className="tools">
        {plan.steps.map((s, i) => (
          <li key={i}>
            <b>
              {i + 1}. {s.tool}
            </b>
            <span>
              {s.inputs.join(", ")} → {s.output}
            </span>
          </li>
        ))}
      </ol>
      <details>
        <summary>View plan JSON</summary>
        <pre>{JSON.stringify(plan, null, 2)}</pre>
      </details>
    </>
  );
}
export default function TraceInspector({
  api,
  run,
  info,
  step,
  links,
  choose,
}: {
  api: Api;
  run: string;
  info: Overview;
  step: TraceStep;
  links: { id: string; index: number }[];
  choose: (index: number) => void;
}) {
  const path = "analyses/" + run + "/trace";
  const [showScripts, setShowScripts] = useState(false);
  const a = info.attempts.find((item) => item.attempt_id === step.attempt);
  const plan = step.revision != null ? info.plans[step.revision] : undefined;
  const tool = step.index != null ? plan?.steps[step.index] : undefined;
  const files = info.files;
  const result = useQuery({
    queryKey: ["results", run],
    queryFn: () => api.json<Result>("analyses/" + run + "/results"),
    enabled:
      info.state === "completed" &&
      (["execute", "check"].includes(step.stage) ||
        step.event === "analysis.completed"),
    staleTime: Infinity,
  });
  const output =
    ["execute", "check"].includes(step.stage) &&
    result.data?.outputs.find(
      (o) => o.artifact_id === (a?.approved_id || a?.candidate_id),
    );
  const facts = result.data?.checks?.find(
    (c) => c.approved_id && c.approved_id === a?.approved_id,
  )?.facts;
  const scripts = info.attempts.filter((x) =>
    ["py", "sql"].includes(x.file_type),
  );
  const showFiles =
    step.stage === "inspect" ||
    ["analysis.queued", "analysis.staged"].includes(step.event);
  const decision = ["route", "plan"].includes(step.stage);
  const rule = info.rule;
  const messages = info.messages;
  const final = step.event === "analysis.completed";
  return (
    <>
      <p className="narrative">{step.detail}</p>
      {showFiles && (
        <>
          <Fields
            items={{
              Channel: info.channel,
              "Input version": info.input_version ?? "Pending",
              "Generated code": info.allow_code ? "Allowed" : "Disabled",
            }}
          />
          {files.map((f) => (
            <section className="sheet" key={f.alias}>
              <strong>
                {f.alias}.{f.file_type}
              </strong>{" "}
              · {f.size_bytes.toLocaleString()} bytes
              {f.sheets?.map((s) => (
                <div key={s.sheet}>
                  <p>
                    {s.sheet} · {s.rows.toLocaleString()} rows ·{" "}
                    {s.columns.length} columns
                  </p>
                  <div className="columns">
                    {s.columns.map((col, i) => (
                      <code key={i}>{col}</code>
                    ))}
                  </div>
                </div>
              ))}
            </section>
          ))}
        </>
      )}
      {decision && (
        <>
          <Fields
            items={{
              "Generated code": info.allow_code ? "Allowed" : "Disabled",
              "Independent check": rule?.kind ?? "None requested",
            }}
          />
          {plan ? (
            <PlanView plan={plan} />
          ) : (
            step.stage === "plan" &&
            info.plans.length > 0 &&
            step.status === "Done" &&
            info.plans.map((p, i) => <PlanView key={i} plan={p} />)
          )}
          {!!info.validation_errors.length && (
            <>
              <h3>Plan validation history</h3>
              {info.validation_errors.map((e, i) => (
                <p key={i}>
                  Call {e.call} · {e.reason.replaceAll("_", " ")}
                </p>
              ))}
            </>
          )}
        </>
      )}
      {step.status === "Waiting" && (
        <Fields
          items={{
            Question: messages.clarification ?? messages.version_question,
            Answer: messages.answer ?? messages.version_answer,
          }}
        />
      )}
      {step.stage === "prepare" && (
        <>
          {tool && (
            <>
              <Fields
                items={{
                  Tool: tool.tool,
                  Inputs: tool.inputs.join(", "),
                  Output: tool.output,
                }}
              />
              <details>
                <summary>Tool arguments</summary>
                <pre>{JSON.stringify(tool.args, null, 2)}</pre>
              </details>
            </>
          )}
          {a && scripts.includes(a) ? (
            <TraceCode api={api} path={path} id={a.attempt_id} />
          ) : (
            !step.attempt &&
            step.status !== "Running" &&
            scripts.length > 0 && (
              <p>
                There is no exact link for this step. Open the saved scripts
                below.
              </p>
            )
          )}
        </>
      )}
      {step.stage === "execute" && (
        <>
          {a && (
            <Fields
              items={{
                Tool: step.tool ?? undefined,
                Attempt: a.attempt_id.slice(0, 8),
                Execution: a.status,
                "Attempt time": duration(a.duration_ms),
                Inputs: a.input_ids
                  .map(
                    (id) =>
                      files.find((f) => f.artifact_id === id)?.alias ??
                      id.slice(0, 8),
                  )
                  .join(", "),
                Output: a.candidate_id?.slice(0, 8),
                Error: a.error_code?.replaceAll("_", " "),
              }}
            />
          )}
          <h3>Current Docker configuration</h3>
          <Fields
            items={{
              Image: info.image,
              Network: "Disabled",
              Filesystem: "Read-only root and inputs",
              User: "Non-root",
              Limits: "1 CPU · 1 GiB · 64 processes",
              Timeout: "30 seconds per execution",
            }}
          />
        </>
      )}
      {step.stage === "check" && (
        <>
          <h3>Independent verification</h3>
          <p>
            {rule?.kind === "spikes"
              ? "A day qualifies only if its count exceeds three times the median of the previous seven days."
              : rule
                ? "The verifier recalculates the " +
                  rule.kind +
                  " of " +
                  rule.column +
                  " from the source."
                : "The verifier checks the candidate against the original data."}
          </p>
          <Fields
            items={{
              Rule: step.rule ?? rule?.kind,
              Version: a?.version,
              Verdict: a?.verdict,
              Reason: a?.reason?.replaceAll("_", " "),
              Candidate: a?.candidate_id?.slice(0, 8),
              "Approved table": a?.approved_id?.slice(0, 8),
              Rows: facts?.rows,
              "Eligible days": facts?.eligible,
              Alerts: facts?.alerts,
              Value: facts?.value,
            }}
          />
          {a?.verdict === "reject" && (
            <p>
              The verifier withheld this result. The export could not use it.
            </p>
          )}
        </>
      )}
      {output && (
        <Fields
          items={{
            "Saved output": output.name + " · " + output.type,
            Release: output.candidate
              ? "Held for review"
              : output.check_id
                ? "Independently checked"
                : "File validated",
          }}
        />
      )}
      {(step.stage === "delivery" || final) && info.channel === "gmail" && (
        <>
          <h3>Recorded Gmail replies</h3>
          {info.replies.length ? (
            info.replies.map((r) => (
              <p key={r.kind}>
                {r.kind.replaceAll("_", " ")} · {r.status}
              </p>
            ))
          ) : (
            <p>No reply recorded.</p>
          )}
        </>
      )}
      {final && (
        <>
          <h3>Saved results</h3>
          {result.data?.outputs.map((o) => {
            const link = links.find((l) => l.id === o.attempt_id);
            return (
              link && (
                <button
                  className="outputLink"
                  key={o.artifact_id}
                  onClick={() => choose(link.index)}
                >
                  {o.name} · View execution in step {link.index + 1} →
                </button>
              )
            );
          })}
          <Results api={api} run={run} failed={false} />
        </>
      )}
      {step.event === "analysis.failed" && (
        <Results api={api} run={run} failed />
      )}
      {scripts.length > 0 &&
        !step.attempt &&
        ["analysis", "prepare"].includes(step.stage) && (
          <details onToggle={(e) => setShowScripts(e.currentTarget.open)}>
            <summary>Saved scripts for this run ({scripts.length})</summary>
            {showScripts &&
              scripts.map((s, i) => (
                <SavedScript
                  key={s.attempt_id}
                  api={api}
                  path={path}
                  a={s}
                  index={i}
                />
              ))}
          </details>
        )}
    </>
  );
}
function SavedScript({
  api,
  path,
  a,
  index,
}: {
  api: Api;
  path: string;
  a: Attempt;
  index: number;
}) {
  return (
    <div>
      <h3>
        Script {index + 1} · {a.verdict ?? a.status}
      </h3>
      <TraceCode api={api} path={path} id={a.attempt_id} />
    </div>
  );
}
