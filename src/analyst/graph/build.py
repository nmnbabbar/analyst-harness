"""Wire workflow nodes and choose the next step from checkpointed state."""

from langgraph.graph import END, START, StateGraph

from analyst.graph.nodes import Workflow, reserve, wait_for_answer
from analyst.graph.progress import observed, observed_route
from analyst.graph.state import State, remaining
from analyst.models.base import Model
from analyst.sandbox.service import ExecutionService
from analyst.tools.registry import lookup


def route(state: State) -> str:
    match state["status"]:
        case "planning":
            return "reserve_plan"
        case "waiting":
            return "clarify"
        case "ready":
            step = remaining(state)[0]
            return (
                "prepare"
                if lookup(step["tool"]).backend == "recipe"
                else "reserve_code"
            )
        case "executing":
            return "execute"
        case "checking":
            return "check"
        case _:
            return END


def build(service: ExecutionService, model: Model | None, saver, notify=None):
    flow = Workflow(service, model)
    graph = StateGraph(State)
    graph.add_edge(START, "inspect")
    for name, node in (
        ("inspect", flow.inspect),
        ("plan", flow.plan),
        ("prepare", flow.prepare),
        ("execute", flow.execute),
        ("check", flow.check),
    ):
        graph.add_node(name, observed(name, node, notify) if notify else node)
        graph.add_conditional_edges(name, route)
    graph.add_node("clarify", wait_for_answer)
    graph.add_edge("clarify", "reserve_plan")
    graph.add_node(
        "reserve_plan",
        observed_route(flow.reserve_plan, notify) if notify else flow.reserve_plan,
    )
    graph.add_conditional_edges(
        "reserve_plan", lambda s: "plan" if s["status"] == "planning" else route(s)
    )
    graph.add_node("reserve_code", reserve)
    graph.add_conditional_edges(
        "reserve_code", lambda s: s["status"] == "failed", {True: END, False: "prepare"}
    )
    return graph.compile(checkpointer=saver)
