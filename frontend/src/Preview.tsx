import { lazy, Suspense, useState } from "react";
import type { Row, Step } from "./api";
const Chart = lazy(() => import("./Chart"));
export function Table({ rows, columns }: { rows: Row[]; columns: string[] }) {
  return (
    <div className="overflow-auto">
      <table>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {columns.map((c) => (
                <td key={c}>{String(row[c] ?? "—")}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function Preview({
  rows,
  total,
  columns: all,
  step,
}: {
  rows: Row[];
  total?: number;
  columns: string[];
  step?: Step;
}) {
  const columns = all.filter((c) => Object.hasOwn(rows[0], c));
  const numeric = columns.filter(
    (c) =>
      rows.some((r) => typeof r[c] === "number") &&
      rows.every((r) => r[c] == null || typeof r[c] === "number"),
  );
  const [plot, toggle] = useState(
    rows.length > 1 && !!numeric.length && step?.tool !== "export_excel",
  );
  return (
    <>
      <div className="caption">
        Preview · {rows.length} of {total ?? rows.length} rows
        {columns.length < all.length &&
          " · " + columns.length + " of " + all.length + " columns"}
        {rows.length > 1 && !!numeric.length && (
          <button onClick={() => toggle(!plot)}>
            {plot ? "Hide chart" : "Show chart"}
          </button>
        )}
      </div>
      {plot && (
        <Suspense fallback="Loading chart…">
          <Chart rows={rows} columns={columns} numeric={numeric} step={step} />
        </Suspense>
      )}
      <Table rows={rows} columns={columns} />
    </>
  );
}
