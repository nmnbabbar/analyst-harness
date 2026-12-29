import type { Message } from "./api";
export function dateLabel(value: string) {
  const date = new Date(
    value.replace(/^(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d)$/, "$1T$2Z"),
  );
  return Number.isNaN(date.valueOf())
    ? ""
    : date.toLocaleDateString(undefined, {
        month: "short",
        day: "numeric",
        year: "numeric",
      });
}
export function runLabel(run: Message) {
  return "V" + run.input_version + " · " + run.content;
}
export function comparisonPair(runs: Message[]) {
  const revised = runs.at(-1)!;
  const earlier = runs.slice(0, -1);
  const original =
    earlier.find(
      (r) =>
        r.run_id === revised.parent_run_id &&
        r.input_version !== revised.input_version,
    ) ??
    earlier.findLast((r) => r.input_version !== revised.input_version) ??
    earlier.at(-1)!;
  return [original, revised];
}
