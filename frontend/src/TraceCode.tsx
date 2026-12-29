import { useQuery } from "@tanstack/react-query";
import type { Api } from "./api";
type Script = {
  language: string;
  source: string;
  previous_id?: string;
  diff?: string[];
};

// Render text tokens through React. Never inject generated markup.
const tokens =
  /(#.*|--.*|'[^']*'|"[^"]*"|\b(?:import|from|as|for|in|if|else|def|return|and|or|not|True|False|None|select|where|group|order|by|join|limit|with|on|case|when|then|end|sum|count|avg|median)\b|\b\d+(?:\.\d+)?\b)/gi;
function highlight(line: string) {
  return line.split(tokens).map((text, i) =>
    i % 2 === 0 ? (
      text
    ) : (
      <span
        key={i}
        className={
          /^(#|--)/.test(text)
            ? "comment"
            : /^['"]/.test(text)
              ? "literal"
              : "keyword"
        }
      >
        {text}
      </span>
    ),
  );
}
export default function TraceCode({
  api,
  path,
  id,
}: {
  api: Api;
  path: string;
  id: string;
}) {
  const source = useQuery({
    queryKey: ["script", path, id],
    queryFn: ({ signal }) =>
      api.json<Script>(path + "/scripts/" + id, { signal }),
    retry: false,
  });
  if (!source.data)
    return (
      <p>
        {source.isLoading
          ? "Loading saved script…"
          : "The saved script is unavailable."}
      </p>
    );
  const { language, source: code, diff } = source.data;
  return (
    <>
      {diff && (
        <>
          <h3>Changes from the previous attempt</h3>
          {diff.length ? (
            <pre className="changes">
              {diff.slice(2).map((line, i) => (
                <span
                  key={i}
                  className={
                    line.startsWith("+")
                      ? "plus"
                      : line.startsWith("-")
                        ? "minus"
                        : ""
                  }
                >
                  {line || " "}
                </span>
              ))}
            </pre>
          ) : (
            <p>The scripts have the same lines.</p>
          )}
        </>
      )}
      <h3>{language === "py" ? "Python" : "SQL"} · Read only</h3>
      <pre className="script">
        {code
          .trimEnd()
          .split("\n")
          .map((line, i) => (
            <span key={i}>
              <i>{i + 1}</i>
              {highlight(line)}
            </span>
          ))}
      </pre>
    </>
  );
}
