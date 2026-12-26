"""Trace graph structure by default. Content requires explicit opt-in."""

from contextlib import contextmanager

from langsmith import Client, agent_address, tracing_context

from analyst.config import Settings


class AnalysisClient(Client):
    def update_run(self, run_id, *, error=None, events=None, **kwargs):
        # Interrupts can include the clarification text. Errors can include paths.
        super().update_run(run_id, error="Graph error" if error else None, **kwargs)


@contextmanager
def trace_analysis(settings: Settings | None, thread: str):
    key = (
        settings.langsmith_api_key if settings and settings.langsmith_tracing else None
    )
    if not key or not key.get_secret_value().strip():
        with tracing_context(enabled=False):
            yield
        return

    address = (
        agent_address(settings.langsmith_agent_id, settings.langsmith_agent_environment)
        if settings.langsmith_agent_id
        else None
    )
    client = AnalysisClient(
        api_key=key.get_secret_value().strip(),
        api_url=settings.langsmith_endpoint,
        workspace_id=settings.langsmith_workspace_id,
        hide_inputs=not settings.trace_content,
        hide_outputs=not settings.trace_content,
        hide_metadata=lambda _: {"thread_id": thread},
    )
    try:
        with tracing_context(
            enabled=True,
            client=client,
            address=address,
            project_name=None
            if address
            else settings.langsmith_project or "analyst-harness",
            metadata={"thread_id": thread},
        ):
            yield
    finally:
        client.close(timeout=5)
