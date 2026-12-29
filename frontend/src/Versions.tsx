import * as Dialog from "@radix-ui/react-dialog";
import { Files, X, FileSpreadsheet } from "lucide-react";
import type { Version, Message } from "./api";
import { dateLabel } from "./history";

export default function Versions({
  versions,
  requests,
  choose,
}: {
  versions: Version[];
  requests: Message[];
  choose?: (id: string) => void;
}) {
  return (
    <Dialog.Root>
      <Dialog.Trigger className="toolButton">
        <Files />
        Files ({versions.length})
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content className="modal versions">
          <Dialog.Close aria-label="Close" className="icon float-right">
            <X />
          </Dialog.Close>
          <Dialog.Title>File versions</Dialog.Title>
          <Dialog.Description>
            Each version represents a complete set of inputs. Reused files
            appear once.
          </Dialog.Description>
          {versions
            .slice()
            .reverse()
            .map((version) => {
              const first = requests.find((m) => m.run_id === version.run_id);
              const uses = requests.filter(
                (m) => m.input_version === version.version,
              );
              const latest = uses.findLast((m) => m.state === "completed");
              return (
                <article key={version.version}>
                  <strong>Version {version.version}</strong> ·{" "}
                  {dateLabel(version.created_at)}
                  <p>{first?.content}</p>
                  {version.files.map((file, i) => (
                    <div key={i} className="fileRow">
                      <FileSpreadsheet />
                      File {i + 1} · {file.kind.toUpperCase()}
                      <span>{file.size_bytes.toLocaleString()} bytes</span>
                    </div>
                  ))}
                  <div className="versionFooter">
                    <small>
                      {uses.length
                        ? uses.length +
                          (uses.length === 1 ? " analysis" : " analyses")
                        : "Not selected"}
                    </small>
                    {choose && latest && (
                      <Dialog.Close
                        className="toolButton"
                        onClick={() => choose(latest.run_id)}
                      >
                        Use version {version.version}
                      </Dialog.Close>
                    )}
                  </div>
                </article>
              );
            })}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
