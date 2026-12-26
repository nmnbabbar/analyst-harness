"""Wire workflow nodes and choose the next step from checkpointed state."""

from langgraph.graph import END, START, StateGraph

from analyst.graph.nodes import Workflow, reserve, wait_for_answer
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


def build(service: ExecutionService, model: Model, saver):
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
        graph.add_node(name, node)
        graph.add_conditional_edges(name, route)
    graph.add_node("clarify", wait_for_answer)
    graph.add_edge("clarify", "reserve_plan")
    for name, target in (("reserve_plan", "plan"), ("reserve_code", "prepare")):
        graph.add_node(name, reserve)
        graph.add_conditional_edges(
            name, lambda s: s["status"] == "failed", {True: END, False: target}
        )
    return graph.compile(checkpointer=saver)
