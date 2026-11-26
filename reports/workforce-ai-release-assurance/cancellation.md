# Interactive cancellation and computation integrity

Basic planning, adaptive role proposals and guided wage calculations now expose an owner-authorized `POST /api/jobs/{id}/cancel`. The browser provides a Cancel calculation control while supported work is pending. It shows Cancel requested until the server confirms a terminal state. Polling continues during that interval. A fresh calculation is a new submission with a new job ID.

| State | Meaning |
| --- | --- |
| queued | Admitted within the existing four-job process limit and waiting for its worker thread. |
| running | Atomically claimed and registered for computation. |
| cancel_requested | Cancellation won while work was running. The server is stopping supported computation and withholding publication. |
| cancelled | The queued job was withdrawn or the running computation has unwound and its numerical child has been reaped. |
| completed | A valid immutable result was committed. A subsequent cancel returns this existing completion. |
| failed / infeasible | Calculation failed or the mathematical requirements were infeasible. Neither state supplies an approvable new result. |
| timed_out | The admitted job exceeded its 180-second computation deadline before authoritative publication. |

Job admission and cancellation use the same database transaction order. A queued cancellation cannot be overwritten by a delayed claim. Repeated requests return the existing state. Unauthorized or wrong-owner references continue to return 404. Progress cannot change cancel_requested back to running.

The executor independently holds at most four actual running/queued callbacks. Cancelling or deleting a queued job does not release that in-memory slot until the executor drains the callback. This prevents repeated cancellation or deletion from bypassing the database status count and retaining unbounded compute closures. Job creation and executor admission share a transaction, so a refused fifth callback leaves no new job or queued audit receipt. Two additional executor-capacity tests verify that boundary and later slot reuse.

Built-in forecast candidates and SciPy MILP operations in supported asynchronous jobs execute in a persistent, disposable numerical subprocess per job. The explicit isolated Python entry point receives only parent-generated normalized numerical arguments. Its environment is constructed before interpreter startup and omits application database paths, provider credentials and tracing variables. It starts in a private directory, does not import the calling script, and denies Python network and subprocess operations. Numerical libraries use one thread by default.

The private binary pipes use length-prefixed messages bounded at 64 MiB in each direction. Pickle transports trusted application-created arrays, DataFrames and numerical results on these inherited private pipes. Uploaded pickle files, public sockets and arbitrary operation names are not accepted. This trust boundary differs from the JSON-only untrusted file parser. A 50 ms supervisor check terminates the numerical process on cancellation or deadline, including during blocked pipe writes or partial result reads, and escalates to kill if necessary. The job thread waits for child exit and cleans the temporary directory.

The authoritative run insert and completed-job update commit in one transaction. Cancellation that reaches this boundary first raises before commit and rolls the run back. Publication that wins preserves its completed receipt and workbook, including if a later stale-input guard or exception occurs. Previously approved schedules, release approvals, business settings and financial artifacts are unchanged by cancelling a new proposal. Workspace deletion removes its queued/running job records and prevents a later computation from recreating the workspace or saving a result there.

At restart, queued/running jobs become retryable failed/Interrupted records. A persisted cancel_requested job becomes cancelled after restart. Previously committed completion remains complete. The supported server still has one process. Multiple backend processes do not share the in-memory cancellation registry and are outside this release.

## Supported boundaries and limitations

| Operation | Cancellation semantics |
| --- | --- |
| Basic asynchronous forecast and role optimization | Actual built-in forecast/MILP subprocess termination, parent checks and atomic publication guard. |
| Adaptive role and guided wage jobs | Same supported computational boundary and publication rule. |
| Queued three-policy comparisons | Can be cancelled before admission to running. |
| Already-running three-policy comparisons | Explicitly refuse cancellation with 409 and identify their existing per-stage solver time limits. Intermediate comparison stages publish multiple artifacts, so this sprint does not misrepresent them as one atomic cancellable operation. |
| Synchronous named schedule/repair, frontier and scoped chat forecast requests | Existing bounded inputs and solver stages continue. These synchronous routes have no interactive job handle in this sprint. Named approval remains separate from calculation. |
| Source-registered custom forecast callbacks | Cancellation is checked around the callback, but an arbitrary in-process callback cannot be forcibly interrupted safely. Built-in candidates use the worker. Uploaded files cannot register callbacks. |

The 180-second deadline bounds supported child computation and private transfers. Parent-side model construction, workbook writing and trusted custom callbacks check at boundaries and may take additional time before unwinding. Cancellation never means the browser merely hid a calculation. A forced OS kill or machine failure can delay child cleanup. An orphan numerical child may finish its bounded solver stage before detecting pipe EOF. No hard resident-memory guarantee or complete OS sandbox is claimed for numerical workers. Parser-specific CPU/address-space controls are documented separately.

## Verification

`tests/test_release_cancellation.py` covers owned/idempotent queued cancellation, actual dispatched numerical work, publication rollback, completion winning a late cancel, job timeout, delayed claim, concurrent repeated requests and fresh submission, restart transitions, deletion during work and a post-publication exception. `tests/test_release_numerical_worker.py` covers caller-import/database isolation, pre-startup environment isolation, a real persistent MILP result, frame bounds and cancellation/timeout during blocked transfers. The seven numerical-worker and ten cancellation checks passed together in 8.23 seconds in the focused receipt `numerical-worker-final.log`.

The real Chromium workflow imports synthetic demand, starts and cancels a real job, verifies a 409 result refusal and unchanged workspace inputs, then calculates a fresh $315 proposal with zero uncovered intervals. It passed in 4.9 seconds in the initial built-app run. Final aggregate receipts are in the [release assessment](README.md). These are local macOS engineering checks. Independent Windows and Linux execution remains pending.
