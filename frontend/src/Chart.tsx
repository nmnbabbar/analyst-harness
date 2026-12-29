import { useState } from "react";
import {
  ResponsiveContainer,
  ComposedChart,
  Bar,
  Line,
  Tooltip,
  XAxis,
  YAxis,
  CartesianGrid,
} from "recharts";
import type { Row, Step } from "./api";
export default function Chart({
  rows,
  columns,
  numeric,
  step,
}: {
  rows: Row[];
  columns: string[];
  numeric: string[];
  step?: Step;
}) {
  const axes = step?.tool === "chart" ? step.args : undefined;
  const [metric, pick] = useState(
    axes?.y && numeric.includes(axes.y) ? axes.y : numeric[0],
  );
  const [line, toggle] = useState(
    axes ? axes.kind === "line" : columns.includes("date"),
  );
  const label =
    axes?.x && columns.includes(axes.x)
      ? axes.x
      : columns.find(
          (c) =>
            !numeric.includes(c) && rows.some((r) => typeof r[c] === "string"),
        );
  const points = rows.map((row, i) => ({
    label: String(label ? (row[label] ?? "—") : i + 1),
    value: row[metric],
  }));
  return (
    <div className="plot">
      <div className="flex gap-3 items-center justify-between mb-3">
        <select
          aria-label="Chart measure"
          value={metric}
          onChange={(e) => pick(e.target.value)}
        >
          {numeric.map((n) => (
            <option key={n}>{n}</option>
          ))}
        </select>
        <button onClick={() => toggle(!line)}>
          {line ? "Bar chart" : "Line chart"}
        </button>
      </div>
      <ResponsiveContainer width="100%" height={218}>
        <ComposedChart data={points} margin={{ right: 16, top: 10 }}>
          <CartesianGrid vertical={false} stroke="#e8eeea" />
          <XAxis
            dataKey="label"
            tickFormatter={(s) => String(s).slice(0, 14)}
            axisLine={false}
            tickLine={false}
          />
          <YAxis width={55} axisLine={false} tickLine={false} />
          <Tooltip cursor={{ fill: "#eff7f4" }} />
          {line ? (
            <Line
              dataKey="value"
              name={metric}
              stroke="#127c60"
              strokeWidth={2}
            />
          ) : (
            <Bar
              dataKey="value"
              name={metric}
              fill="#198569"
              maxBarSize={48}
              radius={[4, 4, 0, 0]}
            />
          )}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
