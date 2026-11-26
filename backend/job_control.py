"""One-process job authority, cancellation state and atomic publication checks."""
from threading import Event, Lock
from time import monotonic
from datetime import datetime, timezone

from fastapi import HTTPException

from job_cancellation import JobCancelled, JobTimedOut


JOB_SECONDS = 180


class JobControl:
    def __init__(self, identifier, database, *, interruptible=True):
        self.identifier = identifier
        self.db = database
        self.interruptible = interruptible
        self.cancel = Event()
        self.deadline = monotonic() + JOB_SECONDS
        self.worker = None
        from backend.pilot_profile import enabled
        self.pilot_attestation = None
        self.pilot_restricted = enabled()
        if self.pilot_restricted:
            job = self.db.job(identifier)
            self.pilot_attestation = self.db.item(job["workspace_id"], "pilot_attestation", job["workspace_id"]) if job else None

    def check(self):
        if self.pilot_restricted and (not self.pilot_attestation or
                self.pilot_attestation.get("valid_until", "") <= datetime.now(timezone.utc).isoformat()):
            from backend.pilot_profile import PilotPolicyExpired
            raise PilotPolicyExpired("The admitted pilot conditions expired before completion.")
        if self.cancel.is_set():
            raise JobCancelled("Cancellation confirmed.")
        if monotonic() >= self.deadline:
            raise JobTimedOut("Calculation exceeded the local time limit.")

    def publish(self, run_id):
        self.check()
        job = self.db.job(self.identifier)
        if job is None or job["status"] == "cancel_requested":
            raise JobCancelled("Cancellation confirmed.")
        from backend.pilot_profile import require_workspace_attestation
        current_attestation = require_workspace_attestation(self.db, job["workspace_id"])
        if self.pilot_restricted and current_attestation["id"] != self.pilot_attestation["id"]:
            from backend.pilot_profile import PilotPolicyExpired
            raise PilotPolicyExpired("The pilot conditions changed during calculation.")
        if self.interruptible:
            self.db.update_job(self.identifier, status="completed", stage="Complete", run_id=run_id)


class JobControls:
    def __init__(self, database):
        self.db = database
        self.lock = Lock()
        self.controls = {}

    def create(self, identifier):
        # Claim and register in the same transaction as cancellation authority.
        # All lock nesting follows database -> controls, including request().
        try:
            with self.db.transaction():
                job = self.db.job(identifier)
                if job is None or job["status"] != "queued":
                    return None
                control = JobControl(identifier, self.db, interruptible=job.get("cancellation_supported", True))
                self.db.update_job(identifier, status="running", stage="Calculating")
                with self.lock:
                    self.controls[identifier] = control
                return control
        except BaseException:
            self.forget(identifier)
            raise

    def forget(self, identifier):
        with self.lock:
            control = self.controls.pop(identifier, None)
        if control and control.worker:
            control.worker.close()

    def cancel_workspace(self, workspace):
        # Called under the authorized workspace-deletion transaction. A claim
        # cannot race past deletion because create() takes that same DB lock.
        with self.db.transaction(write=False) as db:
            identifiers = [row[0] for row in db.execute(
                "SELECT id FROM workspace_items WHERE workspace_id=? AND kind='job'", (workspace,))]
            with self.lock:
                for identifier in identifiers:
                    if control := self.controls.get(identifier):
                        control.cancel.set()

    def request(self, identifier, authorize):
        with self.db.transaction():
            job = authorize()
            if job["status"] not in {"queued", "running", "cancel_requested"}:
                return job
            if not job.get("cancellation_supported", True) and job["status"] != "queued":
                raise HTTPException(409, "This comparison has already started. Its individual solver stages are time limited.")
            with self.lock:
                control = self.controls.get(identifier)
                if control:
                    control.cancel.set()
            status = "cancelled" if job["status"] == "queued" else "cancel_requested"
            self.db.update_job(identifier, status=status, stage="Cancellation confirmed" if status == "cancelled" else "Cancel requested")
            return self.db.job(identifier)
