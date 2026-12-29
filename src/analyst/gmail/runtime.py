"""Independent mailbox worker. Web processes never import this runtime."""

from uuid import UUID

from analyst.gmail.auth import mailbox_key
from analyst.gmail.outbox import reply_kind
from analyst.services import mail
from analyst.services.requests import event
from analyst.storage.db import connect
from analyst.workers.runtime import Runtime


class GmailRuntime(Runtime):
    def start(self):
        self.start_worker(mailbox_key(self.settings.gmail_mailbox))
        if self.settings.gmail_polling or (
            self.settings.gmail_sending and self.settings.gmail_auto_reply
        ):
            self.spawn(
                "reconcile", lambda: mail.reconcile_one(self.store, self.settings), 60
            )
        if self.settings.gmail_polling:
            self.spawn(
                "gmail",
                lambda: mail.poll(
                    self.store,
                    self.settings,
                    auto_reply=self.settings.gmail_sending
                    and self.settings.gmail_auto_reply,
                ),
                60,
            )
        if self.settings.gmail_sending and self.settings.gmail_auto_reply:
            self.spawn("delivery", self.deliver_one, 2)

    def deliver_one(self) -> bool:
        # Keep the opt-in until the attempt returns. The outbox blocks resends
        # if the process exits between submission and recording the outcome.
        with connect(self.store.db) as db:
            row = db.execute(
                """UPDATE jobs SET delivery_lease=unixepoch()+300 WHERE run_id=(
                       SELECT j.run_id FROM jobs j JOIN gmail_intake g USING(run_id)
                       WHERE j.deliver=1 AND coalesce(j.delivery_lease,0)<=unixepoch() AND j.state IN ('completed','waiting') AND j.revoked=0 AND g.mailbox=?
                       ORDER BY j.rowid LIMIT 1) RETURNING run_id,state,input_version,delivery_lease""",
                (mailbox_key(self.settings.gmail_mailbox),),
            ).fetchone()
        if not row:
            return False
        run, state, version, lease = row
        try:
            result = mail.reply(
                self.store,
                self.settings,
                UUID(run),
                expected_kind=reply_kind(state, version),
            )
            name = result["status"]
        except Exception:
            name = "needs_review"
        with connect(self.store.db) as db:
            db.execute(
                """UPDATE jobs SET deliver=0,delivery_lease=NULL
                       WHERE run_id=? AND delivery_lease=? AND state=?""",
                (run, lease, state),
            )
            event(db, run, "delivery." + name)
        return True
