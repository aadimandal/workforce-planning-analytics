# Fictional studio context supplied to case authors

Use the approved bookings-to-coach example reproduced by `python -m examples.edelman_grand_workflow --out /tmp/studio.json`. Authors do not need to execute the demo or read its results. The source fixture generator is [in the repository](../../../examples/edelman_grand_workflow.py). Moderators can replay through the same application using that source instead of real records. Start at an approved input or an approved roster as specified below.

| Setting | Value |
| --- | --- |
| Site | Studio, stable ID `studio`. No “North” or “Downtown” site. |
| Role | Coach, stable ID `coach` |
| Local timezone | America/Indiana/Indianapolis |
| Planning window | Thursday February 5 through Wednesday February 11, 2026, inclusive |
| Business hours for each day | 08:00–10:00, local time |
| Booking method | Thirty-minute input grid. The example forecast has a known coverage ratio and exact paid shift lengths. |
| Eligible staff | Maria Reed (`maria`), Jordan Green (`jordan`), Riley King (`riley`) |
| Availability | Each is ordinarily available 07:45–10:15 each day, except Maria is unavailable on February 6. |
| Wage rates | Maria $18.00/hr, Jordan $20.00/hr, Riley $24.00/hr |
| Approved named baseline | Maria covers February 5, Jordan February 6, and Maria February 7. Those three whole shifts are protected. Remaining dates are set by the exact planner. |
| Effective constraints | Paid shift 150 minutes including setup and closing, weekly period starting Monday. |
| Approval state | No reviewed absences or releases at case start. Availability approval does not release a commitment. Each cancellation amount and the exact shift require a separate reviewed action. |

Set `fixture` to `studio-wage` for requests that start on the approved planning input and `studio-roster` for requests that start on the approved named roster. Refer to the fictional source with stable business IDs. Avoid the host clock by including an explicit date or an unambiguous weekday within the horizon. Record any setup precondition as plain text in the private case file and prove it through a snapshot. Changing a fixture requires changing its digest and fixing any affected annotation before any predictions are made.

## Operator setup

Start the frozen built app on a disposable local SQLite database with built-in rules enabled and Gemini disabled. Seed a fresh workspace per case using either approved starting point.

```sh
python -m examples.edelman_validation_challenge_seed --fixture studio-wage \
  --base-url http://127.0.0.1:8000 --out /private-study/case-start.json
```

Use a new private path each time. Open the one-time URL from that file in the operator's browser before it expires. For `studio-wage`, use **Ask the planner** in the approved workspace. For `studio-roster`, use **Employee rosters → Open the current approved roster → Ask about this roster**. The roster setup runs the optimizer and approves the first three named assignments. It creates no absence review or protected-shift release.

The transfer grants access to the fictional workspace and should stay with the study operator. Do not copy the link or code into telemetry, the benchmark or the source package. Delete the case workspace after capturing authorized observations and discard the private transfer file. Remove the whole local study database after the authorized run.
