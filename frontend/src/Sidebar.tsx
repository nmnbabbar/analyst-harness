import { useState, useEffect } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import {
  PanelLeft,
  ChartNoAxesColumn,
  SquarePen,
  LogOut,
  Search,
  Mail,
  MessageSquare,
} from "lucide-react";
import type { Api, Channel, Chat, Page } from "./api";
import { dateLabel } from "./history";

type Props = {
  api: Api;
  expanded: boolean;
  toggle: (open: boolean) => void;
  current: string;
  go: (chat?: Chat) => void;
  busy: boolean;
};
export default function Sidebar({
  api,
  expanded,
  toggle,
  current,
  go,
  busy,
}: Props) {
  const [logoutError, setLogoutError] = useState("");
  const [input, write] = useState("");
  const [text, search] = useState("");
  const [channel, filter] = useState<Channel>();
  useEffect(() => {
    const timer = setTimeout(() => search(input.trim()), 250);
    return () => clearTimeout(timer);
  }, [input]);
  const history = useInfiniteQuery({
    queryKey: ["history", channel, text],
    initialPageParam: null as number | null,
    queryFn: ({ pageParam, signal }) =>
      api.json<Page>("conversations/search", {
        method: "POST",
        signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, channel, before: pageParam }),
      }),
    getNextPageParam: (page) => page.before,
    refetchInterval: expanded ? 30000 : false,
  });
  const chats = history.data?.pages.flatMap((page) => page.items) ?? [];
  if (!expanded) return null;
  return (
    <>
      <button
        className="veil"
        aria-label="Close sidebar"
        onClick={() => toggle(false)}
      />
      <aside>
        <header>
          <span className="mark">
            <ChartNoAxesColumn />
          </span>
          Analyst
          <button
            className="icon ml-auto"
            aria-label="Collapse sidebar"
            onClick={() => toggle(false)}
          >
            <PanelLeft />
          </button>
        </header>
        <button className="new" disabled={busy} onClick={() => go()}>
          <SquarePen />
          New chat
        </button>
        <label className="searchBox">
          <Search />
          <input
            type="search"
            maxLength={2000}
            value={input}
            placeholder="Search conversations"
            aria-label="Search conversations"
            onChange={(e) => write(e.target.value)}
          />
        </label>
        <div className="channels">
          {([undefined, "web", "gmail"] as const).map((value, i) => (
            <button
              key={i}
              aria-pressed={channel === value}
              onClick={() => filter(value)}
            >
              {["All", "Web", "Gmail"][i]}
            </button>
          ))}
        </div>
        <h3>{text ? "Search results" : "Recent chats"}</h3>
        <nav aria-label="Conversations">
          {chats.map((chat) => (
            <button
              className={"chatLink " + (chat.id === current ? "selected" : "")}
              disabled={busy}
              key={chat.id}
              onClick={() => go(chat)}
              title={chat.title}
            >
              {chat.channel === "gmail" ? <Mail /> : <MessageSquare />}
              <span className="min-w-0 text-left">
                <span className="block truncate">{chat.title}</span>
                {chat.snippet && (
                  <span className="snippet">{chat.snippet}</span>
                )}
                <small>
                  {chat.channel === "gmail" ? "Gmail" : "Web"} ·{" "}
                  {dateLabel(chat.updated_at)}
                </small>
              </span>
            </button>
          ))}
          {history.isError ? (
            <button onClick={() => history.refetch()}>
              Retry loading history
            </button>
          ) : (
            !chats.length && (
              <p>
                {history.isLoading
                  ? "Loading…"
                  : text
                    ? "No matching conversations."
                    : "No conversations yet."}
              </p>
            )
          )}
          {history.hasNextPage && (
            <button
              disabled={history.isFetching}
              onClick={() => history.fetchNextPage()}
            >
              Load older chats
            </button>
          )}
        </nav>
        <button
          className="account"
          disabled={busy}
          onClick={async () => {
            try {
              await api.request("auth/logout", { method: "POST" });
              window.dispatchEvent(new Event("analyst:logout"));
            } catch (error) {
              setLogoutError((error as Error).message);
            }
          }}
        >
          <LogOut /> Sign out
        </button>
        {logoutError && <p role="alert">{logoutError}</p>}
      </aside>
    </>
  );
}
