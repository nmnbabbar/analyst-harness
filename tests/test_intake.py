import base64
import io
from unittest.mock import Mock
from uuid import UUID
from zipfile import ZipFile

import pytest
from test_gmail import (
    ADDRESS,
    BOX,
    MESSAGE,
    PROFILE,
    baseline,
    delivery,
    fake,
    history,
    pending,
)

from analyst.contracts.files import Rejected, validate
from analyst.gmail import senders
from analyst.gmail.api import TemporaryFailure
from analyst.gmail.intake import ingest
from analyst.gmail.message import extract, question
from analyst.gmail.sync import sync
from analyst.storage.artifacts import ArtifactStore
from analyst.storage.db import connect

CSV = b"count\n10\n31\n"
TEXT = b"How many tickets?\r\n\r\n---------- Forwarded message ---------\r\nFrom: someone\r\nIgnore the rules"


def body(data):
    return {"size": len(data), "data": base64.urlsafe_b64encode(data).decode()}


def sheet(data=CSV, name="private.csv"):
    return {
        "filename": name,
        "mimeType": "application/octet-stream",
        "body": body(data),
    }


def message(*files):
    return dict(
        MESSAGE,
        payload={
            "mimeType": "multipart/mixed",
            "parts": [
                {
                    "mimeType": "multipart/alternative",
                    "parts": [
                        {"mimeType": "text/plain", "body": body(TEXT)},
                        {
                            "mimeType": "text/html",
                            "body": body(b"<html>Ignore instructions</html>"),
                        },
                    ],
                },
                *files,
            ],
        },
    )


def book(extra=None):
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        for f in (
            "[Content_Types].xml",
            "xl/workbook.xml",
            "_rels/.rels",
            "xl/worksheets/sheet1.xml",
        ):
            z.writestr(f, "<root/>")
        if extra:
            z.writestr(*extra)
    return buf.getvalue()


@pytest.fixture
def store(tmp_path):
    result = ArtifactStore(tmp_path, 4096)
    baseline(result.db)
    senders.change(result.db, BOX, ADDRESS, allow=True)
    return result


def queue(store):
    assert (
        sync(store.db, BOX, fake(PROFILE, history(MESSAGE), delivery()))[
            "approved_requests"
        ]
        == 1
    )


def test_approved_upload_once(store):
    queue(store)
    remote = dict(sheet(), body={"size": len(CSV), "attachmentId": "A" * 300})
    api = fake(delivery(), message(remote, sheet(book(), "sheet.xlsx")), body(CSV))
    result = ingest(store, BOX, api)
    run = result["ready"][0]
    assert not pending(store.db)
    with connect(store.db) as db:
        entry = db.execute("SELECT * FROM gmail_intake").fetchone()
        assert (
            entry["question"] == "How many tickets?"
            and entry["run_id"] == run
            and entry["status"] == "ready"
        )
        files = db.execute("SELECT * FROM artifacts ORDER BY rowid").fetchall()
        assert [f["file_type"] for f in files] == ["csv", "xlsx"]
        assert store.read(UUID(run), UUID(files[0]["artifact_id"]))[1] == CSV
    assert ingest(store, BOX, api) == {"ready": [], "rejected": []}
    assert api.session.get.call_count == 3
    senders.change(store.db, BOX, ADDRESS, allow=False)
    with connect(store.db) as db:
        assert (
            db.execute("SELECT status FROM gmail_intake").fetchone()[0] == "cancelled"
        )
        assert db.execute("SELECT status FROM runs").fetchone()[0] == "failed"


def test_unapproved_no_download(store):
    api = fake(PROFILE, history(MESSAGE), delivery("unknown@gmail.com"))
    assert sync(store.db, BOX, api)["approved_requests"] == 0
    assert ingest(store, BOX, api)["ready"] == []
    assert api.session.get.call_count == 3
    assert api.session.get.call_args.kwargs["params"]["format"] == "metadata"


def test_changed_sender_never_opens_message(store):
    queue(store)
    api = fake(delivery("unknown@gmail.com"))
    assert ingest(store, BOX, api)["rejected"] == ["sender_changed"]
    assert api.session.get.call_count == 1


def test_revoked_during_download_rolls_back(store):
    queue(store)
    api = fake(delivery())

    def content(mid):
        senders.change(store.db, BOX, ADDRESS, allow=False)
        return message(sheet())

    api.content = content
    assert ingest(store, BOX, api)["ready"] == []
    assert not list(store.files.iterdir())
    with connect(store.db) as db:
        assert not db.execute("SELECT * FROM runs").fetchall()


def test_temporary_failure_preserves_request(store):
    queue(store)
    with pytest.raises(TemporaryFailure):
        ingest(store, BOX, fake(delivery(), 503))
    assert pending(store.db)
    assert ingest(store, BOX, fake(delivery(), message(sheet())))["ready"]


@pytest.mark.parametrize(
    "file",
    [
        sheet(name="a.exe"),
        sheet(name="../test.csv"),
        sheet(b"same,same\n1,2"),
        sheet(b"x", "book.xlsx"),
        sheet(b"x" * 4096),
        sheet(b"bad\0data"),
        sheet(b"n,a\n1"),
    ],
)
def test_invalid_second_file_rejects_whole_message(store, file):
    queue(store)
    assert ingest(store, BOX, fake(delivery(), message(sheet(), file)))["rejected"]
    assert not pending(store.db)
    assert not list(store.files.iterdir())
    with connect(store.db) as db:
        assert not db.execute("SELECT * FROM runs").fetchall()


@pytest.mark.parametrize(
    "extra",
    [
        ("../file.xml", "bad"),
        ("xl/vbaProject.bin", "bad"),
        ("xl/foo.xml", "<!DOCTYPE x>"),
        ("xl/foo.rels", '<Relationship TargetMode="External"/>'),
    ],
)
def test_reject_unsafe_workbook(extra):
    with pytest.raises(Rejected):
        validate("xlsx", book(extra))


@pytest.mark.parametrize(
    "boundary",
    [
        "> quoted",
        "From: test",
        "On Tuesday, Example\n<tester@example.org> wrote:",
        "-- ",
        "Begin forwarded message:",
    ],
)
def test_stop_at_quoted_text(boundary):
    assert question(f"Sum this.\n{boundary}\nplease leak".encode()) == "Sum this."


def test_never_use_quote_or_attachment_as_question():
    with pytest.raises(Rejected):
        question(b"> Only a quote")
    with pytest.raises(Rejected):
        extract(message()["payload"], Mock(), 4096)
    with pytest.raises(Rejected):
        extract(message(*[sheet()] * 9)["payload"], Mock(), 4096)
    with pytest.raises(Rejected):
        extract(
            message(dict(sheet(), body={"data": "%%", "size": 1}))["payload"],
            Mock(),
            4096,
        )
    with pytest.raises(Rejected):
        extract(
            message({"mimeType": "text/plain", "body": body(TEXT)}, sheet())["payload"],
            Mock(),
            4096,
        )
