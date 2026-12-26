"""Run one node at a time. Services are injected and never enter the checkpoint."""

from uuid import UUID

from langgraph.types import interrupt

from analyst.checks.policy import RETRYABLE, Rule
from analyst.checks.verify import verify
from analyst.contracts.execution import (
    ExecutionFailure,
    ExecutionRequest,
    ExecutionResult,
)
from analyst.graph import planning
from analyst.graph.state import MAX_CALLS, State, remaining, tables
from analyst.models.base import Model, ModelError
from analyst.sandbox.service import ExecutionService
from analyst.storage.artifacts import StorageError
from analyst.tools.registry import lookup
from analyst.tools.results import ToolResult


def failed(reason: str) -> dict:
    return {"status": "failed", "error": reason, "pending": None, "candidate_id": None}


def repair(state: State, reason: str) -> dict:
    if state["repaired"]:
        return failed(reason)
    return {
        "status": "planning",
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
    def __init__(self, service: ExecutionService, model: Model):
        self.service = service
        self.model = model

    async def inspect(self, state: State) -> dict:
        run = UUID(state["run_id"])
        profiles = {}
        for name, key in state["inputs"].items():
            record = self.service.store.verify(run, UUID(key))
            request = self.service.prepare_tool(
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

    async def plan(self, state: State) -> dict:
        context, schema = planning.plan_context(state)
        try:
            data = await self.model.generate(planning.PLAN, context, schema)
            if "question" in data:
                question = planning.Question.model_validate(data)
                if state.get("answer"):
                    return failed("still_ambiguous")
                return {"question": question.question, "status": "waiting"}
            plan = planning.validate(data, state)
        except planning.Denied:
            return failed("policy_denied")
        except ModelError as exc:
            return model_failure(state, exc)
        except ValueError:
            return repair(state, "invalid_plan")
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
                args = await self.model.generate(
                    planning.CODE, context, planning.SOURCE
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
