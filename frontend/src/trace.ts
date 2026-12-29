import type { RunEvent } from "./api";

export type TraceStep = {
  event: string;
  attempt?: string | null;
  repair?: boolean;
  revision?: number | null;
  index?: number | null;
  id: number;
  stage: string;
  title: string;
  status:
    | "Running"
    | "Done"
    | "Failed"
    | "Waiting"
    | "Interrupted"
    | "Unknown"
    | "Review"
    | "Passed"
    | "Rejected";
  detail: string;
  tool?: string | null;
  rule?: string | null;
  duration?: number | null;
};

const reasons: Record<string, string> = {
  local_match: "A built-in rule recognized this request. No model was needed.",
  no_local_match: "No local rule matched the request.",
  follow_up: "The planner needs context from an earlier request.",
  multiple_files: "The local planner handles one file at a time.",
  clarification: "The planner received a clarification.",
  revise_plan: "The previous attempt needs a revised plan.",
  flag_mismatch: "The flags differed from the strict threshold check.",
  value_mismatch: "The value differed from the independent calculation.",
  source_mismatch: "The output differed from the source records.",
  baseline_mismatch:
    "The baseline or threshold differed from the independent calculation.",
  execution_error: "The script or tool failed in the sandbox.",
  invalid_plan: "The proposed plan failed validation.",
  date_coverage: "The check needs consecutive dates.",
  timeout: "The sandbox reached its time limit.",
};

function start(row: RunEvent, stage: string): TraceStep {
  const language =
    row.tool === "run_python"
      ? "Python"
      : row.tool === "query_files"
        ? "SQL"
        : "";
  const titles: Record<string, string> = {
    inspect: "Inspect files",
    plan: row.retry ? "Revise plan with LLM" : "Plan with LLM",
    prepare: language
      ? (row.retry ? "Repair " : "Generate ") + language
      : "Prepare tool",
    execute: "Run in Docker",
    check: "Verify calculation",
  };
  return {
    id: row.id,
    event: row.event,
    attempt: row.attempt_id,
    repair: !!row.retry,
    revision: row.revision,
    index: row.step_index,
    stage,
    title: titles[stage],
    status: "Running",
    detail: "In progress.",
    tool: row.tool,
    rule: row.rule,
  };
}

function finish(step: TraceStep, row: RunEvent, outcome: string) {
  step.attempt ??= row.attempt_id;
  step.revision ??= row.revision;
  step.duration = row.duration_ms;
  if (
    row.recorded_ms == null &&
    ((outcome === "planning" && step.stage !== "inspect") ||
      (outcome === "ready" && step.stage === "check"))
  ) {
    step.status = "Unknown";
    step.detail =
      "This older event did not record a verdict or repair decision.";
  } else if (outcome === "failed" || row.retry) {
    step.status =
      step.stage === "check" && (row.retry || row.reason?.endsWith("_mismatch"))
        ? "Rejected"
        : "Failed";
    step.detail = row.reason
      ? (reasons[row.reason] ?? row.reason.replaceAll("_", " "))
      : "Step failed.";
    if (row.retry) step.detail += " One repair requested.";
  } else if (outcome === "waiting") {
    step.status = "Waiting";
    step.detail = "The agent requested clarification.";
  } else {
    step.status = step.stage === "check" ? "Passed" : "Done";
    const details: Record<string, string> = {
      inspect:
        "The sandbox read the file structure. The planner can use the column names without receiving the rows.",
      plan: "The agent checked the proposed tools, inputs and arguments before execution.",
      prepare:
        step.tool === "run_python" || step.tool === "query_files"
          ? step.repair
            ? "The agent used the failure code to generate a replacement script."
            : "The model generated a script for this step. The sandbox will run it with the selected inputs."
          : "The agent prepared the built-in tool with the selected inputs.",
      execute:
        outcome === "checking"
          ? "The script or tool ran successfully. The system held the output until a separate check could verify the calculation."
          : "The file passed format validation. This step does not verify the calculation.",
      check: "A separate calculation confirmed the result.",
    };
    step.detail = details[step.stage];
  }
}

// Only one graph node executes at a time. Keep each attempt in event order.
export function timeline(rows: RunEvent[]): TraceStep[] {
  const steps: TraceStep[] = [];
  let pending: TraceStep | undefined;
  for (const row of rows) {
    const [stage, outcome] = row.event.split(".");
    if (pending && stage !== "delivery") {
      if (pending.stage === stage && outcome !== "started") {
        finish(pending, row, outcome);
        pending = undefined;
        continue;
      }
      pending.status = "Interrupted";
      pending.detail = "No completion event was recorded.";
      pending = undefined;
    }
    if (outcome === "started" && stage !== "analysis") {
      pending = start(row, stage);
      steps.push(pending);
      continue;
    }
    function add(
      title: string,
      detail: string,
      status: TraceStep["status"] = "Done",
    ) {
      steps.push({
        id: row.id,
        event: row.event,
        revision: row.revision,
        stage,
        title,
        detail,
        status,
        duration: row.duration_ms,
      });
    }
    if (stage === "route") {
      const title =
        outcome === "local"
          ? "Local routing"
          : outcome === "model"
            ? "Route to LLM"
            : "Routing stopped";
      add(
        title,
        reasons[row.reason ?? ""] ??
          row.reason?.replaceAll("_", " ") ??
          "Routing unavailable.",
        outcome === "failed" ? "Failed" : "Done",
      );
    } else if (stage === "analysis") {
      switch (outcome) {
        case "queued":
          add(
            steps.length ? "Requeued" : "Request received",
            "Saved to the durable job queue.",
          );
          break;
        case "started":
          add("Worker started", "The channel worker claimed the job.");
          break;
        case "completed":
          add("Analysis complete", "Results saved to run history.");
          break;
        case "failed":
          add(
            "Analysis stopped",
            "See the run message for next steps.",
            "Failed",
          );
          break;
        case "waiting":
          add(
            "Await clarification",
            "The run paused for an answer.",
            "Waiting",
          );
          break;
        case "staged":
          add("Request staged", "Waiting for analysis to start.", "Waiting");
          break;
        case "interrupted":
        case "cancelled":
          add("Analysis stopped", outcome, "Interrupted");
          break;
      }
    } else if (stage === "delivery") {
      const sent = ["sent", "verified", "already_sent"].includes(outcome);
      add(
        sent ? "Gmail reply sent" : "Gmail delivery",
        outcome.replaceAll("_", " "),
        sent ? "Done" : "Review",
      );
    } else if (stage === "recovery") {
      add(
        "Recover job",
        outcome.replaceAll("_", " "),
        outcome === "interrupted" ? "Review" : "Done",
      );
    }
  }
  return steps;
}
