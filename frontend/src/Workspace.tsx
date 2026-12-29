import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { LoaderCircle, Mail, PanelLeft } from "lucide-react";
import type { Api, Detail, Message } from "./api";
import Composer from "./Composer";
import Results from "./Results";
import Progress from "./Progress";
import Versions from "./Versions";
import Compare from "./Compare";
import { runLabel } from "./history";

type Props = {
  api: Api;
  current: string;
  select: (id: string) => void;
  busy: boolean;
  setBusy: (v: boolean) => void;
  match?: number;
  openSidebar?: () => void;
};
export default function Workspace(props: Props) {
  const { api, current, match, busy } = props;
  const [branch, choose] = useState("");
  const [target, highlight] = useState(match);
  const detail = useQuery({
    queryKey: ["chat", current],
    enabled: !!current,
    queryFn: ({ signal }) =>
      api.json<Detail>("conversations/" + current, { signal }),
    refetchInterval: (q) => (q.state.data?.channel === "gmail" ? 15000 : false),
  });
  const messages = detail.data?.messages ?? [];
  const versions = detail.data?.versions ?? [];
  const gmail = detail.data?.channel === "gmail";
  const last = messages.at(-1);
  const requests = messages.filter((m) => m.role === "request");
  const completed = requests.filter((m) => m.state === "completed");
  const parent = completed.find((m) => m.run_id === branch) ?? completed.at(-1);
  const active = !!last && ["queued", "running"].includes(last.state);
  const answer = last?.state === "waiting" ? last.run_id : undefined;
  const scroll = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const pane = scroll.current;
    if (!pane) return;
    const hit = target && document.getElementById("message-" + target);
    if (hit) hit.scrollIntoView?.({ block: "center" });
    else pane.scrollTop = pane.scrollHeight;
  }, [last?.id, last?.state, target]);
  const bar = (
    <header>
      {props.openSidebar && (
        <button
          className="icon"
          aria-label="Open sidebar"
          onClick={props.openSidebar}
        >
          <PanelLeft />
        </button>
      )}
      <span className="truncate flex-1">
        {requests[0]?.content ?? (current ? "Conversation" : "New chat")}
      </span>
      {versions.length > 0 && (
        <Versions
          versions={versions}
          requests={requests}
          choose={gmail || active || answer || busy ? undefined : choose}
        />
      )}
      {completed.length >= 2 && <Compare api={api} runs={completed} />}
    </header>
  );
  if (detail.isLoading)
    return (
      <>
        {bar} <LoaderCircle className="m-auto animate-spin" />
      </>
    );
  if (detail.isError && !detail.data)
    return (
      <>
        {bar}
        <button className="m-auto" onClick={() => detail.refetch()}>
          Couldn't load chat. Retry
        </button>
      </>
    );
  return (
    <>
      {bar}
      <div className={messages.length ? "thread" : "welcome"}>
        {!!messages.length && (
          <>
            <div className="history" ref={scroll}>
              <div className="measure">
                {messages.map((m, i) => (
                  <section
                    key={m.id}
                    id={"message-" + m.id}
                    className={target === m.id ? "matched" : ""}
                  >
                    {m.role === "request" && (
                      <div className="turnMeta">
                        {m.input_version
                          ? "Version " + m.input_version
                          : "Awaiting file choice"}
                        {m.parent_run_id && " · Follow-up"}
                      </div>
                    )}
                    {m.role === "clarification" ||
                    m.role === "version_question" ? (
                      <div className="reply">{m.content}</div>
                    ) : (
                      <div className="bubble">{m.content}</div>
                    )}
                    {messages[i + 1]?.run_id !== m.run_id && (
                      <>
                        <Progress
                          key={m.run_id}
                          api={api}
                          current={current}
                          run={m.run_id}
                          state={m.state}
                        />
                        <RunState api={api} message={m} />
                      </>
                    )}
                  </section>
                ))}
              </div>
            </div>
          </>
        )}
        {gmail ? (
          <div className="mailNotice">
            <Mail />
            {answer
              ? "Waiting for a reply in Gmail."
              : "Read-only Gmail conversation. Continue in the original email thread."}
            <button onClick={() => detail.refetch()}>Refresh</button>
          </div>
        ) : (
          <>
            {parent && !answer && !active && (
              <label className="branch">
                Follow up on
                <select
                  aria-label="Follow up on"
                  value={parent.run_id}
                  disabled={busy}
                  onChange={(e) => choose(e.target.value)}
                >
                  {completed.map((run, i) => (
                    <option key={run.run_id} value={run.run_id}>
                      {i + 1}. {runLabel(run)}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <Composer
              {...props}
              select={(id) => {
                choose("");
                highlight(undefined);
                props.select(id);
              }}
              empty={!messages.length}
              active={active}
              answer={answer}
              parent={parent?.run_id}
            />
          </>
        )}
      </div>
    </>
  );
}
function RunState({ api, message: m }: { api: Api; message: Message }) {
  switch (m.state) {
    case "failed":
    case "completed":
      return <Results api={api} run={m.run_id} failed={m.state === "failed"} />;
    case "queued":
    case "running":
    case "waiting":
      return null;
    default:
      return <div className="reply">Analysis {m.state}.</div>;
  }
}
