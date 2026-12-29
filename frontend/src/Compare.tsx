import { useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { Columns2, X } from "lucide-react";
import type { Api, Message } from "./api";
import { comparisonPair, dateLabel, runLabel } from "./history";
import Results from "./Results";

export default function Compare({ api, runs }: { api: Api; runs: Message[] }) {
  return (
    <Dialog.Root>
      <Dialog.Trigger className="toolButton">
        <Columns2 />
        Compare
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content className="modal compare">
          <Dialog.Close aria-label="Close" className="icon float-right">
            <X />
          </Dialog.Close>
          <Dialog.Title>Compare analyses</Dialog.Title>
          <Dialog.Description>
            Review two saved results from this conversation.
          </Dialog.Description>
          <Pair api={api} runs={runs} />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function Pair({ api, runs }: { api: Api; runs: Message[] }) {
  const [pair, setPair] = useState(() => comparisonPair(runs));
  function change(index: number, id: string) {
    if (pair[1 - index].run_id === id) setPair([...pair].reverse());
    else
      setPair(
        pair.map((run, i) =>
          i === index ? runs.find((r) => r.run_id === id)! : run,
        ),
      );
  }
  return (
    <div className="pair">
      {pair.map((run, index) => (
        <div className="min-w-0" key={run.run_id}>
          <label>
            {index === 0 ? "Original" : "Revised"}
            <select
              value={run.run_id}
              onChange={(e) => change(index, e.target.value)}
            >
              {runs.map((r, i) => (
                <option key={r.run_id} value={r.run_id}>
                  {i + 1}. {runLabel(r)}
                </option>
              ))}
            </select>
          </label>
          <small>
            Version {run.input_version} · {dateLabel(run.created_at)}
          </small>
          <p>{run.content}</p>
          <Results api={api} run={run.run_id} failed={false} />
        </div>
      ))}
    </div>
  );
}
