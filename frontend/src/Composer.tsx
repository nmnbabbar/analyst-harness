import { useRef, useState, useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  Paperclip,
  ArrowUp,
  SlidersHorizontal,
  X,
  FileSpreadsheet,
  LoaderCircle,
} from "lucide-react";
import { type Api, send } from "./api";

import Welcome, { samples } from "./Welcome";
type Props = {
  api: Api;
  current: string;
  select: (id: string) => void;
  busy: boolean;
  setBusy: (v: boolean) => void;
  empty: boolean;
  active: boolean;
  answer?: string;
  parent?: string;
};
export default function Composer({
  api,
  current,
  select,
  busy,
  setBusy,
  empty,
  active,
  answer,
  parent,
}: Props) {
  const [files, attach] = useState<File[]>([]);
  const [text, write] = useState("");
  const [error, warn] = useState("");
  const [drag, highlight] = useState(false);
  const [options, expand] = useState(false);
  const [kind, check] = useState("");
  const [column, setColumn] = useState("");
  const [sheet, setSheet] = useState("");
  const [code, allow] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  const created = useRef("");
  const cache = useQueryClient();
  const locked = active || busy;
  const scalar = kind && kind !== "spikes";
  useEffect(() => {
    function over(e: DragEvent) {
      if (e.dataTransfer?.types.includes("Files")) {
        e.preventDefault();
        highlight(true);
      }
    }
    function drop(e: DragEvent) {
      e.preventDefault();
      highlight(false);
      if (e.dataTransfer?.files.length) add(Array.from(e.dataTransfer.files));
    }
    function leave(e: DragEvent) {
      if (!e.relatedTarget) highlight(false);
    }
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    window.addEventListener("dragleave", leave);
    return () => {
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
      window.removeEventListener("dragleave", leave);
    };
  });
  function add(next: File[]) {
    if (locked || answer) return;
    if (next.length + files.length > 8)
      return warn("Choose up to eight files.");
    if (next.some((f) => !f.size || !/[.](csv|xlsx)$/i.test(f.name)))
      return warn("Choose non-empty CSV or XLSX files.");
    attach([...files, ...next]);
    warn("");
    area.current?.focus();
  }
  async function submit() {
    if (locked || !text.trim()) return;
    if (!answer && !files.length && !parent)
      return warn("Attach a CSV or Excel file first.");
    if (
      !answer &&
      kind &&
      (files.length > 1 || (scalar && !column.trim()) || (!scalar && !code))
    ) {
      expand(true);
      return warn(
        "A check needs one file and either a column or permission to run the spike calculation.",
      );
    }
    setBusy(true);
    warn("");
    try {
      if (!current && !created.current)
        created.current = (
          await api.json<{ id: string }>("conversations", {
            method: "POST",
            body: "{}",
          })
        ).id;
      const id = current || created.current;
      const rule = kind
        ? {
            kind,
            ...(scalar
              ? { column: column.trim(), sheet: sheet.trim() || undefined }
              : {}),
          }
        : undefined;
      await send(
        api,
        id,
        text.trim(),
        answer ? [] : files,
        { check: rule, allow_code: code },
        answer,
        parent,
      );
      write("");
      attach([]);
      allow(false);
      check("");
      expand(false);
      setColumn("");
      setSheet("");
      select(id);
      await Promise.all([
        cache.invalidateQueries({ queryKey: ["history"] }),
        cache.invalidateQueries({ queryKey: ["chat", id] }),
      ]);
    } catch (err) {
      warn((err as Error).message + " Check recent chats before resending.");
      cache.invalidateQueries({ queryKey: ["history"] });
      if (current) cache.invalidateQueries({ queryKey: ["chat", current] });
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="measure composeArea">
      {empty && <Welcome />}
      <div className={"composer " + (drag && !answer ? "drag" : "")}>
        {drag && !answer && !locked && (
          <div className="drop">Drop CSV or XLSX files here</div>
        )}
        {files.length > 0 && (
          <div className="flex flex-wrap gap-2 p-2">
            {files.map((f, i) => (
              <button
                className="chip"
                key={i}
                disabled={locked}
                onClick={() => attach(files.filter((_, j) => j !== i))}
                aria-label={"Remove " + f.name}
              >
                <FileSpreadsheet />
                <span className="truncate">{f.name}</span>
                <X />
              </button>
            ))}
          </div>
        )}
        <textarea
          disabled={locked}
          aria-label="Question"
          ref={area}
          rows={empty ? 3 : 2}
          maxLength={2000}
          value={text}
          onChange={(e) => write(e.target.value)}
          placeholder={
            active
              ? "Analysis in progress…"
              : answer
                ? "Reply to the clarification…"
                : parent
                  ? "Ask a follow-up…"
                  : "Ask about your data…"
          }
          onKeyDown={(e) => {
            if (
              e.key === "Enter" &&
              !e.shiftKey &&
              !e.nativeEvent.isComposing
            ) {
              e.preventDefault();
              submit();
            }
          }}
        />
        {options && !answer && (
          <fieldset disabled={locked} className="settings">
            <label>
              Independent check{" "}
              <select value={kind} onChange={(e) => check(e.target.value)}>
                <option value="">None</option>
                {["sum", "count", "mean", "median", "min", "max", "spikes"].map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
            </label>
            {scalar && (
              <>
                <input
                  value={column}
                  maxLength={256}
                  placeholder="Column name"
                  aria-label="Column name"
                  onChange={(e) => setColumn(e.target.value)}
                />
                <input
                  value={sheet}
                  maxLength={256}
                  placeholder="Sheet (optional)"
                  aria-label="Sheet"
                  onChange={(e) => setSheet(e.target.value)}
                />
              </>
            )}
            <label className="w-full">
              <input
                type="checkbox"
                checked={code}
                onChange={(e) => allow(e.target.checked)}
              />{" "}
              Allow generated Python or SQL in the sandbox for this question
            </label>
            {kind && (
              <p>
                {scalar
                  ? "Checks the full column of one file, without grouping."
                  : "Requires generated code and one daily table with date and count."}
              </p>
            )}
          </fieldset>
        )}
        <div className="tools">
          {!answer && (
            <>
              <input
                type="file"
                aria-label="Files"
                hidden
                multiple
                accept=".csv,.xlsx"
                ref={input}
                onChange={(e) => {
                  add(Array.from(e.target.files ?? []));
                  e.target.value = "";
                }}
              />
              <button
                disabled={locked}
                className="attach"
                onClick={() => input.current?.click()}
              >
                <Paperclip />
                Attach files
              </button>
              <button
                disabled={locked}
                className={
                  "icon " + (kind || code || options ? "selected" : "")
                }
                title="Analysis options"
                aria-label="Analysis options"
                aria-expanded={options}
                onClick={() => expand(!options)}
              >
                <SlidersHorizontal />
              </button>
              {kind && <small>{kind} check</small>}
            </>
          )}
          <button
            className="send"
            aria-label="Send"
            disabled={!text.trim() || locked}
            onClick={submit}
          >
            {busy ? <LoaderCircle className="animate-spin" /> : <ArrowUp />}
          </button>
        </div>
      </div>
      {error && <p role="alert">{error}</p>}
      <div className="hint">
        {busy
          ? "Sending your request…"
          : answer
            ? "Your answer will continue the same analysis."
            : parent
              ? files.length
                ? "New files replace the previous inputs."
                : "Using the selected analysis’s files. Attach files to replace them."
              : "Drop CSV or XLSX files here · Up to 8 files"}
      </div>
      {empty && (
        <div className="samples">
          {samples.map(([Icon, label, value]) => (
            <button
              key={label}
              disabled={busy}
              onClick={() => {
                write(value);
                area.current?.focus();
              }}
            >
              <Icon />
              {label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
