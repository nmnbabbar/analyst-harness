"""Run one node at a time. Services are injected and never enter the checkpoint."""

import logging
from time import monotonic
from uuid import UUID

from langgraph.types import interrupt

from analyst.checks.policy import RETRYABLE, Rule
from analyst.checks.verify import verify
from analyst.contracts.execution import (
    ExecutionFailure,
    ExecutionRequest,
    ExecutionResult,
)
from analyst.graph import local, planning
from analyst.graph.state import MAX_CALLS, State, remaining, tables
from analyst.logging_config import elapsed, trace
from analyst.models.base import Model, ModelError
from analyst.sandbox.reuse import inspection
from analyst.sandbox.service import ExecutionService
from analyst.storage.artifacts import StorageError
from analyst.storage.db import connect
from analyst.tools.registry import lookup
from analyst.tools.results import ToolResult


def failed(reason: str) -> dict:
    return {"status": "failed", "error": reason, "pending": None, "candidate_id": None}


def repair(state: State, reason: str) -> dict:
    if state["repaired"] or not state["calls"] or state.get("scope_fallback"):
        return failed(reason)
    # A failed script can reuse its validated step and input bindings.
    retry_script = (
        state["status"] in {"executing", "checking"}
        and lookup(remaining(state)[0]["tool"]).backend != "recipe"
    )
    return {
        "status": "ready" if retry_script else "planning",
        "error": reason,
        "repaired": True,
        "pending": None,
        "candidate_id": None,
    }


def model_failure(state: State, exc: ModelError) -> dict:
    if str(exc) == "invalid_model_response":
        return repair(state, str(exc))
    return failed(str(exc))


def reserve(state: State) -> dict:
    # Persist each debit before a paid or quota-limited operation.
    if state["calls"] >= MAX_CALLS:
        return failed("model_call_limit")
    return {"calls": state["calls"] + 1}


def wait_for_answer(state: State) -> dict:
    # LangGraph restarts this node on resume. Keep side effects out of it.
    answer = interrupt(state["question"])
    return {"answer": answer, "status": "planning"}


class Workflow:
    def __init__(self, service: ExecutionService, model: Model | None):
        self.service = service
        self.model = model

    async def inspect(self, state: State) -> dict:
        run = UUID(state["run_id"])
        profiles = {}
        for name, key in state["inputs"].items():
            record = self.service.store.verify(run, UUID(key))
            request = inspection(
                self.service.store, run, record.artifact_id
            ) or self.service.prepare_tool(
                run, (record.artifact_id,), "inspect_file", {}
            )
            result = await self.service.run(request)
            if isinstance(result, ExecutionFailure):
                return failed("inspection_" + result.error_code)
            # Only the dedicated schema field may leave the host. Ignore row previews.
            sheets = result.summary.sheets
            if not sheets or len(sheets) != result.summary.rows:
                return failed("incomplete_sheet_list")
            profiles[name] = {
                "type": record.file_type,
                "sheets": [s.model_dump() for s in sheets],
            }
        return {"profiles": profiles, "status": "planning"}

    async def generate(
        self, state: State, instruction: str, context: dict, schema: dict
    ):
        if self.model is None:
            raise ModelError("model_required")
        # A crash after dispatch must never spend the same model debit twice.
        with connect(self.service.store.db) as db:
            inserted = db.execute(
                """INSERT INTO model_calls VALUES(?,?)
                ON CONFLICT DO NOTHING""",
                (state["run_id"], state["calls"]),
            )
            if not inserted.rowcount:
                raise StorageError("Model invocation requires review")
        fields = {
            "run_id": state["run_id"],
            "call": state["calls"],
            "kind": "plan" if instruction == planning.PLAN else "code",
        }
        start = monotonic()
        trace("model.request", **fields)
        try:
            reply = await self.model.generate(instruction, context, schema)
        except Exception:
            trace(
                "model.failed",
                level=logging.WARNING,
                duration_ms=elapsed(start),
                **fields,
            )
            raise
        trace("model.response", duration_ms=elapsed(start), **fields)
        return reply

    def reserve_plan(self, state: State) -> dict:
        data = local.resolve(state)
        if data is None:
            return (
                reserve(state) if self.model is not None else failed("model_required")
            )
        update = (
            failed(data["error"]) if "error" in data else self.accept_plan(state, data)
        )
        trace(
            "plan.local",
            run_id=state["run_id"],
            kind=update["status"],
            reason=update.get("error"),
        )
        return update

    async def plan(self, state: State) -> dict:
        context, schema = planning.plan_context(state)
        try:
            data = await self.generate(state, planning.PLAN, context, schema)
        except ModelError as exc:
            return model_failure(state, exc)
        return self.accept_plan(state, data)

    def accept_plan(self, state: State, data: dict) -> dict:
        try:
            if "question" in data:
                question = planning.Question.model_validate(data)
                if state.get("answer"):
                    return failed("still_ambiguous")
                # Clarification replies accept only text and cannot add a file.
                if not local.NEW_FILE.search(question.question):
                    return {"question": question.question, "status": "waiting"}
                data = {"unsupported": True}
            if "unsupported" in data:
                if (
                    data["unsupported"] is not True
                    or len(data) != 1
                    or state.get("answer")
                    or state["completed"]
                    or state.get("rule")
                    or len(state["profiles"]) != 1
                    or len(state["profiles"]["data0"]["sheets"]) != 1
                ):
                    return failed("unsupported_request")
                return {
                    "status": "waiting",
                    "scope_fallback": True,
                    "question": (
                        "I can't do that from the attached table. Which summary or chart "
                        "would you like instead? Use your column names, for example "
                        "“Sum amount”, “Median amount” or “Plot amount by date as a line chart”."
                    ),
                }
            plan = planning.validate(data, state)
        except planning.Denied:
            return failed("policy_denied")
        except ValueError as exc:
            detail = {"call": state["calls"], "reason": planning.validation_reason(exc)}
            trace(
                "plan.rejected", level=logging.WARNING, run_id=state["run_id"], **detail
            )
            return {
                **repair(state, "invalid_plan"),
                "validation_errors": [*state.get("validation_errors", []), detail],
            }
        if state["calls"] and (prompt := local.missing_reference(plan, state)):
            if state.get("answer"):
                return failed("missing_columns")
            return {"question": prompt, "status": "waiting"}
        revision = {
            "start": len(state["completed"]),
            "plan": plan.model_dump(mode="json"),
        }
        return {
            "revisions": [*state["revisions"], revision],
            "error": state.get("error") if state.get("rule") else None,
            "status": "ready",
        }

    async def prepare(self, state: State) -> dict:
        step = remaining(state)[0]
        ids = tables(state)
        args = step["args"]
        try:
            if lookup(step["tool"]).backend != "recipe":
                context = planning.code_context(state, step)
                args = await self.generate(
                    state, planning.CODE, context, planning.SOURCE
                )
            request = self.service.prepare_tool(
                UUID(state["run_id"]),
                tuple(UUID(ids[name]) for name in step["inputs"]),
                step["tool"],
                args,
            )
        except ModelError as exc:
            return model_failure(state, exc)
        except ValueError:
            return repair(state, "invalid_arguments")
        except StorageError:
            return failed("input_or_script_rejected")
        # The next node gets immutable IDs, never generated code.
        return {
            "pending": request.model_dump(mode="json"),
            "status": "executing",
            "error": None,
        }

    async def execute(self, state: State) -> dict:
        step = remaining(state)[0]
        request = ExecutionRequest.model_validate(state["pending"])
        needs_check = bool(state.get("rule")) and not state["completed"]
        result = await self.service.run(request, quarantine=needs_check)
        if isinstance(result, ExecutionFailure):
            if result.error_code in {"invalid_arguments", "execution_error"}:
                return repair(state, result.error_code)
            return failed(result.error_code)
        if needs_check:
            return {"candidate_id": str(result.candidate_id), "status": "checking"}
        return finish_step(state, step, result.attempt_id, result_details(result))

    async def check(self, state: State) -> dict:
        request = ExecutionRequest.model_validate(state["pending"])
        step = remaining(state)[0]
        try:
            reason, approved = await verify(
                self.service,
                request,
                UUID(state["candidate_id"]),
                Rule.model_validate(state["rule"]),
            )
        except StorageError:
            return failed("check_input_changed")
        if reason in RETRYABLE:
            return repair(state, reason)
        if reason:
            return failed(reason)
        return finish_step(state, step, request.attempt_id, approved)


def result_details(result: ExecutionResult | ToolResult) -> dict:
    if isinstance(result, ExecutionResult):
        return {
            "candidate": True,
            "artifact_id": str(result.candidate_id),
            "columns": [],
        }
    return {
        "candidate": False,
        "artifact_id": str(result.artifact_id),
        "columns": result.summary.columns,
    }


def finish_step(state: State, step: dict, attempt_id: UUID, details: dict) -> dict:
    item = {
        **details,
        "name": step["output"],
        "tool": step["tool"],
        "type": lookup(step["tool"]).output,
        "attempt_id": str(attempt_id),
    }
    # Only successful steps can supply input IDs to later nodes.
    return {
        "completed": [*state["completed"], item],
        "pending": None,
        "candidate_id": None,
        "status": "ready" if len(remaining(state)) > 1 else "completed",
    }
