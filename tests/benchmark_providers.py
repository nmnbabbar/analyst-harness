"""Controlled responses for the Phase 10 benchmark. No provider connections."""

import base64
import subprocess
import sys
import time
from contextlib import nullcontext
from email import policy
from email.parser import BytesParser
from unittest.mock import Mock

from test_gmail import ADDRESS, BOX, MESSAGE, PROFILE, baseline, delivery, fake, history
from test_graph import TOTAL, plan, step
from test_intake import body, message, sheet

from analyst.gmail import senders
from analyst.gmail.runtime import GmailRuntime
from analyst.models.gemini import Gemini
from analyst.services import analysis, mail
from examples.phase5 import SOURCE, DemoModel

MEDIAN = """import pandas as pd
t = pd.read_csv('/input/data0.csv')
pd.DataFrame({'median':[t['count'].median()]}).to_parquet('/work/result.parquet',index=False)
"""


def fixed_model(monkeypatch, key):
    script = step("run_python", task="Find the median")
    bad = {"source": "raise ValueError('controlled failure')"}
    good = {"source": MEDIAN}
    answers = {
        "P1": [plan(script), good],
        "P2": [plan(step("normalize", name="clean"), script)],
        "P3": [plan(script), bad, bad],
        "C2": [
            {"question": "Which column?"},
            plan(TOTAL, step("export_excel", "total", "book")),
        ],
        "R1": [plan(script), bad, good],
        "G2": [plan(TOTAL)],
    }.get(key, [])
    calls = []

    async def generate(self, instruction, context, schema):
        calls.append("plan" if "tools" in context else "code")
        if key in {"R2", "V1", "V2"}:
            reply = await DemoModel().generate(instruction, context, schema)
            if key == "V2":
                if "tools" in context:
                    reply["steps"][-1].update(
                        tool="chart", args={"x": "date", "y": "count", "kind": "bar"}
                    )
                else:
                    reply = {"source": SOURCE.replace(" > ", " >= ")}
            return reply
        return answers.pop(0)

    monkeypatch.setattr(Gemini, "generate", generate)
    return calls


def standalone(work, run):
    assert work.process(run) is None
    child = subprocess.Popen(
        [sys.executable, "-m", "analyst.gmail.main"],
        cwd=work.settings.data_dir,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 90
        while analysis.status(work.store, run)["status"] in ("queued", "running"):
            assert child.poll() is None and time.monotonic() < deadline
            time.sleep(0.2)
        return work.results(run)
    finally:
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=15)


def receive(work, case, data, monkeypatch):
    reply = case["id"] == "G2"
    # Distinct threads share a single history so all traces open in one workspace.
    ref = MESSAGE if reply else dict(MESSAGE, id="m2", threadId="t2")
    meta = dict(delivery(), **ref)
    content = dict(message(sheet(data)), **ref)
    content["payload"]["parts"][0]["parts"][0]["body"] = body(case["prompt"].encode())
    source = delivery(Subject="Tickets", **{"Message-ID": "<source@example.com>"})
    gmail = fake(PROFILE, history(ref), meta, meta, content, PROFILE, meta, source)
    gmail.session.post.return_value = Mock(
        status_code=200, json=lambda: {"id": "sent1", "threadId": "t1"}
    )
    monkeypatch.setattr(mail, "session", lambda *a, **kw: nullcontext((BOX, gmail)))
    cfg = work.settings
    cfg.gmail_sending = cfg.gmail_auto_reply = reply
    result = mail.poll(work.store, cfg, auto_reply=reply)
    return result["ready"][0], gmail, cfg


def prepare_mail(store):
    baseline(store.db)
    senders.change(store.db, BOX, ADDRESS, allow=True)


def check_reply(work, gmail, cfg, api, run):
    runtime = GmailRuntime(cfg, work.store)
    assert runtime.deliver_one() and not runtime.deliver_one()
    gmail.session.post.assert_called_once()
    sent = gmail.session.post.call_args.kwargs["json"]
    assert sent["threadId"] == "t1"
    reply = BytesParser(policy=policy.default).parsebytes(
        base64.urlsafe_b64decode(sent["raw"])
    )
    assert (
        reply["In-Reply-To"] == "<source@example.com>" and "131" in reply.get_content()
    )
    path = "/api/v1/analyses/" + run
    assert api.get(path + "/results").json()["outputs"][0]["preview"] == [
        {"sum_count": 131}
    ]
    chat = "/api/v1/conversations/" + api.get(path).json()["conversation_id"]
    assert api.get(chat).json()["channel"] == "gmail"
    assert (
        api.post(
            chat + "/messages", json={"text": "Again", "parent_run_id": run}
        ).status_code
        == 404
    )
