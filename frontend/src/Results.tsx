import { useQuery } from "@tanstack/react-query";
import { ShieldCheck, FileCheck2 } from "lucide-react";
import type { Api, Result, Output, Evidence, Step } from "./api";
import { Table, Preview } from "./Preview";
import { FileView, DownloadButton } from "./Downloads";
const clean = (text: string) => text.replaceAll("_", " ");
export function Card({
  api,
  item,
  checks,
  step,
}: {
  api: Api;
  item: Output;
  checks: Evidence[];
  step?: Step;
}) {
  if (item.candidate)
    return (
      <p>
        This generated output is unverified and cannot be previewed or
        downloaded.
      </p>
    );
  const evidence = checks.find(
    (c) =>
      c.verdict === "pass" &&
      c.check_id === item.check_id &&
      c.approved_id === item.artifact_id &&
      c.facts,
  );
  const facts = evidence?.facts;
  const rows = facts?.trend ?? item.preview ?? [];
  const scalar =
    item.type === "parquet" &&
    item.rows === 1 &&
    rows.length === 1 &&
    item.columns.length === 1;
  const rule = evidence?.rule;
  const args = step?.args;
  const summary =
    step?.tool === "aggregate" && args?.operation
      ? args.operation +
        " of " +
        args.column +
        (args.group_by?.length ? " by " + args.group_by.join(", ") : "")
      : undefined;
  return (
    <article>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <strong>{clean(item.name)}</strong>
        {facts ? (
          <span className="badge">
            <ShieldCheck />
            Calculation verified
          </span>
        ) : (
          <span
            className="badge plain"
            title="File integrity verified. No independent calculation check on this output."
          >
            <FileCheck2 />
            File verified
          </span>
        )}
      </div>
      {facts && rule ? (
        <>
          <div className="answer">
            {facts.value ?? facts.alerts + " spikes detected"}
          </div>
          <p>
            {rule.kind === "spikes"
              ? "Checked " +
                facts.eligible +
                " eligible days out of " +
                facts.rows +
                "."
              : (rule.kind === "count" ? "Nonblank count" : rule.kind) +
                " of " +
                rule.column +
                (rule.sheet ? " on " + rule.sheet : "")}
          </p>
          <details>
            <summary>Supporting evidence</summary>
            {facts.trend ? (
              <>
                <p>
                  A spike exceeds three times the median of the previous seven
                  days. The first seven days establish the baseline.
                </p>
                {!!facts.examples?.length && (
                  <Table rows={facts.examples} columns={item.columns} />
                )}
              </>
            ) : (
              <p>
                The independent check recalculated the {rule.kind} from the
                original column using {facts.included} of {facts.rows} rows,
                excluding blanks.
              </p>
            )}
          </details>
        </>
      ) : scalar ? (
        <>
          <div className="answer">
            {String(rows[0][item.columns[0]] ?? "—")}
          </div>
          <p>{summary ?? clean(item.columns[0])}</p>
        </>
      ) : (
        <p>{summary ?? describe(item, step)}</p>
      )}
      {rows.length > 0 && !scalar && (
        <Preview
          step={step}
          rows={rows}
          total={facts?.rows ?? item.rows}
          columns={item.columns}
        />
      )}
      <FileView api={api} item={item} />
    </article>
  );
}
function describe(item: Output, step?: Step) {
  const rows = item.rows ?? 0;
  switch (step?.tool) {
    case "chart":
      return (
        "Chart of " +
        step.args.y +
        " by " +
        step.args.x +
        ". The downloaded image covers all " +
        rows +
        " rows."
      );
    case "export_excel":
      return "The Excel workbook contains " + rows + " data rows.";
    case "detect_duplicates":
      return rows === 0
        ? "No repeated keys found."
        : rows + " rows share a key with another row.";
    case "profile_dataset":
      return "Missing and distinct values for " + rows + " columns.";
    case "normalize":
      return "The cleaned table contains " + rows + " rows.";
    default:
      return rows + " rows across " + item.columns.length + " columns.";
  }
}
const advice: Record<string, string> = {
  unsupported_request:
    "I can summarize or chart existing spreadsheet data. Start a new chat with one table and a request like “Sum amount” or “Plot amount by date as a line chart”. Use your own column names.",
  invalid_plan:
    "I couldn't make a valid plan. Try one operation at a time and use the exact column names from the file.",
  invalid_model_response:
    "I couldn't read the analysis plan. Try a simpler request.",
  missing_columns:
    "Those columns aren't in this file. Start a new chat with the matching file or use its exact headers.",
  still_ambiguous:
    "I couldn't resolve the clarification. Start a new chat with the exact column names and operation.",
  select_sheet:
    "I couldn't select one sheet. Upload the sheet you want as a separate CSV.",
  check_conflict:
    "The requested calculation and verification settings don't match the file. Check the operation, column and sheet.",
  chart_size: "Charts need 1 to 500 rows. Filter the file and try again.",
  invalid_arguments:
    "Check the column names and data types. Charts need numeric values and complete labels.",
  execution_error:
    "The calculation failed in the sandbox. Try a simpler calculation and check the column names and data types.",
  flag_mismatch:
    "The spike flags failed verification. Check that the request uses strictly more than three times the previous seven days’ median.",
  value_mismatch:
    "The result differed from the independent calculation. Check the selected operation and column.",
  policy_denied:
    "That operation isn't available with the current permissions. Try a built-in calculation.",
  model_rate_limited:
    "The model is busy. Try again later or use a starter prompt with one file.",
  model_unavailable:
    "The model is unavailable. Try again later or use a starter prompt with one file.",
  model_auth:
    "Check the server's Gemini credentials or use a starter prompt with one file.",
  model_call_limit:
    "This request reached the model call limit. Split it into smaller questions.",
  date_coverage: "Use at least eight consecutive days with one row per date.",
  empty_values:
    "The selected column has no populated values. Choose a different column.",
  invalid_daily_input: "Check for valid dates and nonnegative whole counts.",
};

function failureMessage(data?: Result) {
  const code = data?.error || data?.checks?.at(-1)?.reason;
  if (code && Object.hasOwn(advice, code)) return advice[code];
  if (code?.startsWith("inspection_"))
    return "I couldn't inspect the file. Check that it opens as CSV or XLSX and try again.";
  if (data?.checks?.at(-1)?.reason)
    return "Verification failed. Check the source values and the selected rule before retrying.";
  return "I couldn't finish this analysis. Check the file and try again. If this continues, share the run ID for troubleshooting.";
}

export default function Results({
  api,
  run,
  failed,
}: {
  api: Api;
  run: string;
  failed: boolean;
}) {
  const result = useQuery({
    queryKey: ["results", run],
    queryFn: () => api.json<Result>("analyses/" + run + "/results"),
  });
  if (result.isLoading) return <p>Reading results…</p>;
  const data = result.data;
  if (failed)
    return (
      <div className="reply" role="alert">
        <p>
          {data?.repaired && "The analysis stopped after one repair attempt. "}
          {failureMessage(data)}
        </p>
        <small className="break-all">Run ID {run}</small>
      </div>
    );
  if (!data)
    return (
      <button className="reply" onClick={() => result.refetch()}>
        Results unavailable. Retry
      </button>
    );
  return (
    <div className="reply">
      {data.outputs.map((item) => (
        <Card
          key={item.artifact_id}
          item={item}
          step={data.plans
            ?.flatMap((p) => p.steps)
            .findLast((s) => s.output === item.name)}
          api={api}
          checks={data.checks ?? []}
        />
      ))}
      {data.checks?.at(-1)?.verdict === "pass" && (
        <DownloadButton
          api={api}
          path={"analyses/" + run + "/report"}
          filename="analysis-report.html"
          label="Download evidence report"
        />
      )}
    </div>
  );
}
