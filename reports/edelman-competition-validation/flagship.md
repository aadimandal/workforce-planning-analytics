# First-use flagship walkthrough

The studio is fictional. The four inputs and the automated replay come from the same fixture definitions.

```sh
python -m examples.edelman_grand_workflow --fixtures --out studio-fixture
python -m examples.edelman_grand_workflow --out studio-receipt.json
```

1. Create a fresh business workspace. In **Business configuration → Import or export setup**, choose `configuration.json`, apply it and save workspace settings. It specifies 30-minute buckets, the coach role, a one-per-ten-bookings ratio, $18 hourly role cost, and paid 15-minute buffers before and after the two hours the studio is open.
2. In **Data library**, upload `studio.csv` as ready-to-use demand and choose **Use this dataset**. Open **Review and approve an input**, specify timezone `America/Indiana/Indianapolis`, units `bookings` and definition `Synthetic studio bookings`. The observations at **studio** run from 2026-01-01 through 2026-02-04. Check readiness and approve the input.
3. In **Ask the planner**, enter “At studio, cap payroll at 314.99 USD from 2026-02-05 to 2026-02-11 and require full coverage.” Open **Review hard budget**. Read the requirements and calculate. The full-coverage minimum should be $315.00. Return to the conversation and ask “Actually make that $315.00.” Review again and calculate. If needed, reopen the conversation from the sidebar. The result should have zero uncovered worker-intervals.
4. For the structured control, open **Generate plan → Review budget and coverage** directly. Select **studio**, planning start **2026-02-05**, horizon **7**, **Require full coverage**, and the same caps. The current scope, coverage and modeled cost should agree with chat.
5. In **Employee rosters**, import `studio-roster.csv` for the same timezone and a Monday payroll week. Import `studio-availability.csv` for 2026-02-05 through 2026-02-11. Choose the funded staffing plan, set a $320 hard wage cap and calculate with full coverage. Select the exact Feb 5 Maria Reed, Feb 6 Jordan Green and Feb 7 Maria Reed assignments to protect, and approve the roster.
6. Open the approved roster and choose **Ask about this roster**. Enter “Employee ID maria cannot work 2026-02-05; Employee ID jordan cannot work 2026-02-06.” Review both employees, verify the two affected commitments and confirm the single availability change. Review only those two releases and enter $11.25 for Maria and $8.75 for Jordan. Supply a reason and authorize the exact releases.
7. Enter $354.99 as the revised cap and calculate. Raise it to $355.00 after reviewing the proven minimum. Open **Compare cost and assignment changes**, compare the available policies, then calculate a repair. In this particular fixture the two objectives tie at four edits with full coverage.
8. Review the saved repair and approve it. Open **Download roster workbook** and inspect **Schedule overview**, **Protected commitments**, **Released commitments** and **Availability requirements**. You should find $355.00 total modeled wages, $20.00 in cancellation pay, the unrelated Feb 7 commitment intact, and matching names and source clauses for both absences.

Development verified this sequence with an automated API replay and a Chromium test starting from a blank workspace. The browser used the generated files, completed each mutation through the UI and downloaded the approved Excel report. A separate worksheet check reconciled the pay, two releases and retained commitment. Independent first-use completion and comprehension still need a new user to attempt it. If wage or coverage differs, record the exact scope, source fixture, form values and phase that differs. Leave uncertain checks incomplete in the release receipt.
