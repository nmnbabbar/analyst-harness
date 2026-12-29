"""Checkpoint each analysis under its persistent run identifier."""

import asyncio
from uuid import UUID

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from analyst.config import Settings
from analyst.graph.build import build
from analyst.graph.state import State
from analyst.graph.tracing import trace_analysis
from analyst.models.base import Model
from analyst.reporting.results import describe
from analyst.sandbox.service import ExecutionService
from analyst.storage.artifacts import StorageError
from analyst.storage.runs import claim_run, finish_run, is_email_run


def initial_state(
    run_id: str,
    question: str,
    inputs: dict[str, str],
    allow_code: bool,
    rule: dict | None,
) -> State:
    return State(
        run_id=str(run_id),
        request=question,
        allow_code=allow_code,
        rule=rule,
        inputs=inputs,
        calls=0,
        repaired=False,
        revisions=[],
        completed=[],
        status="starting",
    )


async def invoke(
    service: ExecutionService,
    model: Model | None,
    *,
    settings: Settings | None = None,
    initial: State | None = None,
    run_id: UUID | None = None,
    answer: str | None = None,
    notify=None,
    recovering: bool = False,
) -> dict:
    store = service.store
    thread = initial["run_id"] if initial else str(run_id)
    config = {"configurable": {"thread_id": thread}, "recursion_limit": 48}
    path = store.db.with_name("checkpoints.sqlite")
    if settings is not None and is_email_run(store.db, thread):
        settings = None
    with trace_analysis(settings, thread):
        async with AsyncSqliteSaver.from_conn_string(str(path)) as saver:
            graph = build(service, model, saver, notify)
            snapshot = await graph.aget_state(config)
            payload = initial
            if recovering:
                if snapshot.values.get("run_id") != thread:
                    raise StorageError("Missing recovery checkpoint")
                if initial and snapshot.values.get("inputs") != initial["inputs"]:
                    raise StorageError("Recovery inputs changed")
                # None continues from the persisted next node. A pending human
                # answer is consumed only if the checkpoint still requests it.
                payload = None
                if snapshot.interrupts and answer is not None:
                    payload = Command(resume=answer)
            elif initial is None:
                if not snapshot.values:
                    raise StorageError("Unknown analysis run")
                if answer is None:
                    return describe(store, snapshot.values)
                if not snapshot.interrupts or snapshot.next != ("clarify",):
                    raise StorageError("This run has no pending question")
                payload = Command(resume=answer)
            elif snapshot.values:
                raise StorageError("This run already exists")

            claim_run(store.db, thread, resume=initial is None)
            status = "failed"
            try:
                async with asyncio.timeout(180):
                    if recovering and (
                        not snapshot.next or (snapshot.interrupts and payload is None)
                    ):
                        state = snapshot.values
                    else:
                        state = await graph.ainvoke(payload, config, durability="sync")
                result = describe(store, state)
                status = "pending" if state["status"] == "waiting" else state["status"]
            finally:
                cancelled = finish_run(store.db, thread, status)
            if cancelled:
                raise StorageError("Email approval revoked during analysis")
            return result
