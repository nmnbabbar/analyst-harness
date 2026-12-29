import { useState, useEffect } from "react";
import { Download } from "lucide-react";
import type { Api, Output } from "./api";
export function DownloadButton({
  api,
  path,
  filename,
  label,
}: {
  api: Api;
  path: string;
  filename: string;
  label: string;
}) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  async function save() {
    setLoading(true);
    setError(false);
    try {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(await (await api.request(path)).blob());
      link.download = filename;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }
  return (
    <>
      <button className="download" onClick={save} disabled={loading}>
        <Download />
        {loading ? "Preparing…" : label}
      </button>
      {error && (
        <p role="alert">Could not retrieve this file. Try downloading again.</p>
      )}
    </>
  );
}
export function FileView({ api, item }: { api: Api; item: Output }) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState(false);
  const path = "artifacts/" + item.artifact_id + "/download";
  useEffect(() => {
    if (item.type !== "png") return;
    const abort = new AbortController();
    let src = "";
    api
      .request(path, { signal: abort.signal })
      .then((r) => r.blob())
      .then((blob) => {
        if (!abort.signal.aborted) {
          src = URL.createObjectURL(blob);
          setUrl(src);
        }
      })
      .catch(() => {
        if (!abort.signal.aborted) setError(true);
      });
    return () => {
      abort.abort();
      if (src) URL.revokeObjectURL(src);
    };
  }, [api, path, item.type]);
  return (
    <>
      {url && <img alt={item.name.replaceAll("_", " ")} src={url} />}
      {error && <p role="alert">Chart image unavailable.</p>}
      <DownloadButton
        api={api}
        path={path}
        filename={item.name + "." + item.type}
        label={
          item.type === "xlsx"
            ? "Download Excel workbook"
            : item.type === "png"
              ? "Download chart"
              : "Download Parquet"
        }
      />
    </>
  );
}
