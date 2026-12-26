"""Publish only fixed tool names. Caller input never selects a Python import."""

import json
from typing import Literal

from langchain.tools import BaseTool

from analyst.tools import arguments as args


class AnalysisTool(BaseTool):
    """Compile validated arguments into a sandbox job. Only the service can run it."""

    name: str
    description: str
    args_schema: type[args.Arguments]
    output: Literal["parquet", "png", "xlsx"] = "parquet"
    inputs: int = 1
    max_inputs: int | None = None
    backend: Literal["recipe", "py", "sql"] = "recipe"

    def catalog_entry(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "inputs": {"min": self.inputs, "max": self.max_inputs or self.inputs},
            "output": self.output,
            "parameters": self.args_schema.model_json_schema(),
        }

    def check_inputs(self, count: int) -> None:
        if not self.inputs <= count <= (self.max_inputs or self.inputs):
            raise ValueError(f"Incorrect number of inputs for {self.name}")

    def check_args(self, params: dict, count: int) -> None:
        self.check_inputs(count)
        self.args_schema.model_validate(params)

    def compile_job(self, arguments: dict, count: int) -> tuple[str, bytes]:
        self.check_inputs(count)
        # LangChain skips validation for a schema with no fields.
        if not self.args_schema.model_fields and arguments:
            raise ValueError("Unexpected tool arguments")
        return self.run(arguments)

    def _run(self, **kwargs) -> tuple[str, bytes]:
        if self.backend != "recipe":
            return self.backend, kwargs["source"].encode()
        # LangChain passes only supplied fields. Restore validated schema defaults.
        params = self.args_schema.model_construct(**kwargs).model_dump()
        return "json", json.dumps(
            {"name": self.name, "args": params}, allow_nan=False
        ).encode()


def define(name, description, schema, **options):
    return AnalysisTool(
        name=name, description=description, args_schema=schema, **options
    )


def register(*tools: AnalysisTool) -> dict[str, AnalysisTool]:
    registry = {}
    for tool in tools:
        if tool.name in registry:
            raise ValueError(f"Duplicate tool: {tool.name}")
        registry[tool.name] = tool
    return registry


TOOLS = register(
    define("inspect_file", "List sheets, columns and data row counts.", args.Arguments),
    define(
        "profile_dataset", "Count missing and distinct values per column.", args.Table
    ),
    define(
        "normalize",
        "Trim text, remove empty rows and optionally remove exact duplicates.",
        args.Normalize,
    ),
    define(
        "detect_duplicates", "Return every row with a repeated key.", args.Duplicates
    ),
    define("aggregate", "Summarize one column, optionally by group.", args.Aggregate),
    define("compare_periods", "Compare sums for two period labels.", args.Compare),
    define(
        "reconcile",
        "Match invoices to payments using a shared key.",
        args.Reconcile,
        inputs=2,
    ),
    define(
        "chart", "Draw a line or bar chart in input order.", args.Chart, output="png"
    ),
    define(
        "export_excel",
        "Export a table with a filter and frozen header.",
        args.Table,
        output="xlsx",
    ),
    define(
        "run_python",
        "Run supplied Python in isolation. Returns a candidate.",
        args.Script,
        backend="py",
        max_inputs=8,
    ),
    define(
        "query_files",
        "Run a DuckDB SELECT in isolation. Returns a candidate.",
        args.Script,
        backend="sql",
        max_inputs=8,
    ),
)


def lookup(name: str) -> AnalysisTool:
    if name not in TOOLS:
        raise ValueError("Unknown tool")
    return TOOLS[name]
