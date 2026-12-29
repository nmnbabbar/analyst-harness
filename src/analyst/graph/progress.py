"""Publish structural events only. Never forward graph state or provider output."""

import asyncio
import logging
from time import monotonic

from analyst.graph.state import State, remaining
from analyst.logging_config import elapsed, trace


def observed_route(node, notify):
    def decide(state: State):
        start = monotonic()
        update = node(state)
        if "calls" in update:
            route = "model"
            if state["repaired"]:
                reason = "revise_plan"
            elif state["calls"]:
                reason = "clarification"
            elif state.get("history"):
                reason = "follow_up"
            elif len(state["profiles"]) != 1:
                reason = "multiple_files"
            else:
                reason = "no_local_match"
        elif update.get("status") == "failed":
            route = "failed"
            reason = update["error"] if update["error"] in REASONS else None
        else:
            route = "local"
            reason = "local_match"
        notify(
            "route." + route,
            duration_ms=elapsed(start),
            reason=reason,
            revision=len(state["revisions"]) if update.get("revisions") else None,
        )
        return update

    return decide


# Only predefined diagnostics may enter the user-facing event stream.
REASONS = {
    "execution_error",
    "invalid_arguments",
    "invalid_plan",
    "invalid_model_response",
    "flag_mismatch",
    "source_mismatch",
    "baseline_mismatch",
    "value_mismatch",
    "wrong_shape",
    "invalid_candidate",
    "invalid_output",
    "timeout",
    "date_coverage",
    "policy_denied",
    "unsupported_request",
    "missing_columns",
    "model_call_limit",
    "model_required",
    "check_conflict",
    "model_rate_limited",
    "model_unavailable",
}


def outcome(name: str, update: dict, level: int) -> tuple[str, int]:
    if update.get("status") == "failed":
        return "failed", logging.ERROR
    if update.get("repaired"):
        return "retry_requested", logging.WARNING
    if update.get("status") == "waiting":
        return "clarification_needed", level
    if update.get("revisions"):
        return "validated", level
    if name == "check":
        return "passed", level
    if update.get("candidate_id"):
        return "awaiting_check", level
    if update.get("completed") and update["completed"][-1]["candidate"]:
        return "candidate_held", level
    return "finished", level


def observed(name, node, notify):
    async def execute(state: State):
        fields = {"run_id": state["run_id"]}
        level = logging.DEBUG if name == "prepare" else logging.INFO
        if name in {"prepare", "execute", "check"}:
            fields.update(
                tool=remaining(state)[0]["tool"], step=len(state["completed"]) + 1
            )
        if name == "check":
            fields["kind"] = state["rule"]["kind"]
        refs = {}
        if name in {"prepare", "execute", "check"}:
            refs["revision"] = len(state["revisions"]) - 1
            refs["step_index"] = (
                len(state["completed"]) - state["revisions"][-1]["start"]
            )
            if state.get("pending"):
                refs["attempt_id"] = state["pending"]["attempt_id"]
        notify(
            name + ".started",
            tool=fields.get("tool"),
            rule=fields.get("kind"),
            retry=state["repaired"] and (name == "plan" or bool(state.get("error"))),
            **refs,
        )
        start = monotonic()
        trace(name + ".started", level=level, **fields)
        try:
            update = await node(state)
        except (Exception, asyncio.CancelledError):
            trace(
                name + ".interrupted",
                level=logging.ERROR,
                duration_ms=elapsed(start),
                **fields,
            )
            raise
        label, level = outcome(name, update, level)
        if update.get("revisions"):
            fields["steps"] = len(update["revisions"][-1]["plan"]["steps"])
        if update.get("completed"):
            output = update["completed"][-1]
            fields["artifact_id"] = output["artifact_id"]
            fields.setdefault("kind", output["type"])
        duration = elapsed(start)
        trace(
            name + "." + label,
            level=level,
            duration_ms=duration,
            reason=update.get("error") if level >= logging.WARNING else None,
            **fields,
        )
        error = update.get("error") if label in {"failed", "retry_requested"} else None
        notify(
            name + "." + update.get("status", "finished"),
            attempt_id=(update.get("pending") or {}).get("attempt_id"),
            revision=len(state["revisions"]) if update.get("revisions") else None,
            duration_ms=duration,
            retry=bool(update.get("repaired")),
            reason=error if error in REASONS else None,
        )
        return update

    return execute
