export type Channel = "web" | "gmail";
export type Chat = {
  id: string;
  title: string;
  channel: Channel;
  updated_at: string;
  match_id: number;
  snippet: string;
};
export type Page = { items: Chat[]; before: number | null };
export type Version = {
  version: number;
  run_id: string;
  created_at: string;
  files: { kind: "csv" | "xlsx"; size_bytes: number }[];
};
export type Message = {
  id: number;
  content: string;
  role:
    | "request"
    | "answer"
    | "clarification"
    | "version_question"
    | "version_answer";
  input_version: number | null;
  parent_run_id: string | null;
  created_at: string;
  run_id: string;
  state: string;
};
export type Detail = {
  channel: Channel;
  messages: Message[];
  versions: Version[];
};
export type Row = Record<string, string | number | boolean | null>;
export type Output = {
  attempt_id?: string;
  name: string;
  artifact_id: string;
  type: string;
  candidate: boolean;
  columns: string[];
  rows?: number;
  preview?: Row[];
  check_id?: string;
};
export type Evidence = {
  check_id: string;
  approved_id?: string;
  verdict: string;
  reason?: string;
  rule: { kind: string; column?: string; sheet?: string };
  facts?: {
    value?: string;
    rows: number;
    included?: number;
    alerts?: number;
    eligible?: number;
    trend?: Row[];
    examples?: Row[];
  };
};
export type Step = {
  output: string;
  tool: string;
  args: {
    x?: string;
    y?: string;
    kind?: string;
    operation?: string;
    column?: string;
    group_by?: string[];
  };
};
export type Result = {
  repaired?: boolean;
  plans?: { steps: Step[] }[];
  outputs: Output[];
  checks?: Evidence[];
  error?: string;
};

const base = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/$/, "");

export class Unauthorized extends Error {}

export function client() {
  async function request(path: string, options: RequestInit = {}) {
    let response: Response;
    try {
      response = await fetch(base + "/api/v1/" + path, {
        ...options,
        credentials: "include",
        headers: { "X-Analyst-Workspace": "1", ...options.headers },
      });
    } catch (error) {
      if (options.signal?.aborted) throw error;
      throw new Error(
        "Cannot reach the backend at " +
          base +
          ". Check that FastAPI is running.",
      );
    }
    if (response.status === 401) {
      if (!path.startsWith("auth/"))
        window.dispatchEvent(new Event("analyst:logout"));
      throw new Unauthorized(
        path === "auth/login"
          ? "Invalid operator token."
          : "Sign in to continue.",
      );
    }
    if (!response.ok) {
      const detail = await response.json().catch(() => null);
      throw new Error(
        response.status === 503
          ? "This request needs Gemini. Configure it on the server or use a starter prompt with one file in a new chat."
          : response.status === 413
            ? "This upload exceeds the server limit."
            : typeof detail?.detail === "string"
              ? detail.detail
              : "Could not reach the analyst. Check the server and try again.",
      );
    }
    return response;
  }
  async function json<T>(path: string, options?: RequestInit): Promise<T> {
    return (await request(path, options)).json();
  }
  return { request, json };
}
export type Api = ReturnType<typeof client>;

export async function send(
  api: Api,
  id: string,
  text: string,
  files: File[],
  options: object,
  answer?: string,
  parent?: string,
) {
  const path = "conversations/" + id;
  const ids: string[] = [];
  for (const file of files) {
    const body = new FormData();
    body.append("file", file);
    ids.push(
      (
        await api.json<{ id: string }>(path + "/attachments", {
          method: "POST",
          body,
        })
      ).id,
    );
  }
  const payload = answer
    ? { text, answer_to: answer }
    : { text, parent_run_id: parent, attachment_ids: ids, ...options };
  return api.json<{ run_id: string }>(path + "/messages", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

const stages: Record<string, string> = {
  route: "Choosing an analysis path",
  inspect: "Reading your files",
  plan: "Planning the analysis",
  prepare: "Preparing the calculation",
  execute: "Running the analysis",
  check: "Checking the result",
  analysis: "Starting the analysis",
};
export type RunEvent = {
  attempt_id?: string | null;
  revision?: number | null;
  step_index?: number | null;
  id: number;
  event: string;
  recorded_ms?: number | null;
  duration_ms?: number | null;
  reason?: string | null;
  rule?: string | null;
  tool?: string | null;
  retry?: number;
  model_calls?: number;
};
export async function events(
  api: Api,
  run: string,
  signal: AbortSignal,
  cursor: { id: number },
  show: (s: string) => void,
  record?: (event: RunEvent) => void,
) {
  const response = await api.request("analyses/" + run + "/events", {
    signal,
    headers: { "Last-Event-ID": String(cursor.id) },
  });
  const reader = response
    .body!.pipeThrough(new TextDecoderStream())
    .getReader();
  let pending = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) return;
    const frames = (pending + value).split(/\r?\n\r?\n/);
    pending = frames.pop()!;
    for (const frame of frames) {
      const id = Number(/^id: *(\d+)/m.exec(frame)?.[1]);
      const name = /^event: *([\w.]+)/m.exec(frame)?.[1];
      if (!name || !(id > cursor.id)) continue;
      const data = /^data: *(.*)$/m.exec(frame)?.[1];
      if (record && data) record({ ...JSON.parse(data), id, event: name });
      cursor.id = id;
      show(
        name === "analysis.queued"
          ? "Queued"
          : (stages[name.split(".")[0]] ?? "Working on your question"),
      );
    }
  }
}
