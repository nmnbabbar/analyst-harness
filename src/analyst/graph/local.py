"""Compile explicit single-table requests into ordinary, validated recipe steps."""

import re

from analyst.contracts.plan import AnalysisPlan
from analyst.graph.state import State

NAME = r"([\w-]{1,128})"
CHART = rf"(?:plot|chart) {NAME} by {NAME} as (?:a )?(line|bar) chart"
TOTAL = rf"(?:what is the )?(sum|total|average|mean|median|minimum|min|maximum|max|count)(?: of)? (?:the {NAME} column|{NAME}(?: column)?)"
ALIASES = {"total": "sum", "average": "mean", "minimum": "min", "maximum": "max"}
OUTSIDE = re.compile(
    r"^(?:(?:can|could|would) you )?(?:please )?"
    r"(?:forecast|predict|search the (?:web|internet)|browse the web|fetch live data)\b"
    r"|\b(?:from|using|check|consult) (?:the )?(?:online news|internet|web|live prices)\b",
    re.I,
)
BOOK = rf"group by {NAME},? sum (?:the )?{NAME}(?: column)? and export (?:the )?result to excel"
NEW_FILE = re.compile(
    r"\b(?:upload|attach|send|provide|share)\b[^.?!]{0,80}"
    r"\b(?:files?|workbooks?|spreadsheets?|csv|xlsx|datasets?|additional data)\b",
    re.I,
)


def match(pattern: str, text: str):
    return re.fullmatch(pattern, " ".join(text.split()).rstrip(".?!\\"), re.I)


def parse(text: str) -> tuple[str, dict] | None:
    if OUTSIDE.search(" ".join(text.split())):
        return "unsupported", {}
    if chart := match(CHART, text):
        y, x, kind = chart.groups()
        return "chart", {"x": x, "y": y, "kind": kind.lower()}
    if book := match(BOOK, text):
        group, column = book.groups()
        return "aggregate", {"column": column, "operation": "sum", "group_by": [group]}
    if total := match(TOTAL, text):
        operation, named, bare = total.groups()
        op = operation.lower()
        return "aggregate", {"column": named or bare, "operation": ALIASES.get(op, op)}
    return None


def step(tool: str, args: dict, output: str, source: str = "data0") -> dict:
    return {
        "id": tool,
        "tool": tool,
        "args": args,
        "inputs": [source],
        "output": output,
    }


def labels(names: list[str], limit: int = 130) -> str:
    # Keep the clarification within the same 500-character limit as model questions.
    text = ", ".join(" ".join(name.split()) for name in names)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def missing_question(missing: list[str], columns: list[str], hint: str) -> str:
    return (
        f"I couldn't find {labels(missing)}. The file has {labels(columns)}. "
        f"{hint} Or start a new chat with a different file."
    )


def missing_reference(plan: AnalysisPlan, state: State) -> str | None:
    """Check explicit user references on original tables before dispatching a model plan."""
    if state.get("rule"):
        return None
    text = state.get("answer") or state["request"]
    for step in plan.steps:
        if step.tool not in {"chart", "aggregate"}:
            continue
        profile = state["profiles"].get(step.inputs[0])
        if not profile:
            continue  # Computed columns are only known after execution.
        args = step.args
        sheets = [
            s
            for s in profile["sheets"]
            if not args.get("sheet") or s["sheet"] == args["sheet"]
        ]
        if len(sheets) != 1:
            continue
        columns = sheets[0]["columns"]
        names = (
            [args["y"], args["x"]]
            if step.tool == "chart"
            else [args["column"], *args.get("group_by", [])]
        )
        missing = [
            n
            for n in names
            if n not in columns
            and re.fullmatch(NAME, n)
            and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text)
        ]
        if missing:
            return missing_question(missing, columns, "Which columns should I use?")
    return None


def resolve(state: State) -> dict | None:
    if state.get("scope_fallback"):
        # A replacement is a complete local request, never another model turn.
        replacement = parse(state.get("answer") or "")
        if not replacement or replacement[0] == "unsupported":
            return {"error": "unsupported_request"}
        data = compile_request(state, *replacement, answer=None)
        return {"error": "missing_columns"} if "question" in data else data
    if state["calls"]:
        return None
    parsed = parse(state["request"])
    if not parsed:
        return None
    if parsed[0] == "unsupported":
        return {"unsupported": True}
    if state.get("history") or len(state["profiles"]) != 1:
        return None
    return compile_request(state, *parsed, answer=state.get("answer"))


def compile_request(state: State, tool: str, args: dict, answer: str | None) -> dict:
    sheets = state["profiles"]["data0"]["sheets"]
    rule = state.get("rule")
    if rule and rule.get("sheet"):
        sheets = [s for s in sheets if s["sheet"] == rule["sheet"]]
        args["sheet"] = rule["sheet"]
    if len(sheets) > 1:
        if not answer:
            options = labels([s["sheet"] for s in sheets])
            return {
                "question": f"Which sheet should I use? Reply with one sheet name from {options}."
            }
        sheets = [s for s in sheets if s["sheet"] == answer.strip()]
        args["sheet"] = answer.strip()
        answer = None
    if len(sheets) != 1:
        return {"error": "select_sheet"}
    sheet = sheets[0]
    columns = sheet["columns"]
    grouped = "group_by" in args
    if tool == "chart":
        hint = "Which columns should I plot? Reply in the form “value by label”."
        if answer:
            pair = match(
                rf"(?:plot )?{NAME} by {NAME}(?: as a {args['kind']} chart)?", answer
            )
            if not pair:
                return {"error": "still_ambiguous"}
            args["y"], args["x"] = pair.groups()
        names = [args["y"], args["x"]]
    elif grouped:
        hint = "Which columns should I use? Reply in the form “value by group”."
        if answer:
            pair = match(rf"{NAME} by {NAME}", answer)
            if not pair:
                return {"error": "still_ambiguous"}
            args["column"], group = pair.groups()
            args["group_by"] = [group]
        names = [args["column"], *args["group_by"]]
    else:
        hint = "Which column should I use?"
        if answer:
            args["column"] = answer.strip()
        names = [args["column"]]
    if rule and (
        tool != "aggregate"
        or grouped
        or rule["kind"] != args["operation"]
        or rule["column"] != args["column"]
        or args["column"] not in columns
    ):
        return {"error": "check_conflict"}
    missing = [name for name in names if name not in columns]
    if missing:
        if state.get("answer"):
            return {"error": "missing_columns"}
        return {"question": missing_question(missing, columns, hint)}
    if tool == "chart" and not 1 <= sheet["rows"] <= 500:
        return {"error": "chart_size"}
    steps = [step(tool, args, "chart" if tool == "chart" else "summary")]
    if grouped:
        steps.append(step("export_excel", {}, "workbook", "summary"))
    objective = state["answer"] if state.get("scope_fallback") else state["request"]
    return {"objective": objective, "steps": steps}
