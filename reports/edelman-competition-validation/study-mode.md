# Controlled same-optimizer study mode

The application has a separate study route at `/?study=1`. It is disabled by default. The study screen runs fictional fixtures, built-in guardrails and the normal planning and approval endpoints. The only assigned method difference is structured entry versus conversation for constructing the initial requirement and resolving the low wage cap. Both arms review their request and use identical solver endpoints, policies and approval controls. The named task shares the exact commitment, cancellation and repair stages after the arm-specific absence entry. Findings apply to these supported tasks and this interface.

## Run an engineering rehearsal

1. Use the frozen source release and prepare a disposable local SQLite file. Run the app on loopback. Set `WPA_STUDY_MODE=rehearsal`, `WPA_CHAT_PROVIDER=disabled` and `WPA_GEMINI_ENABLED=0` before starting the backend. Set `WPA_STUDY_RELEASE_SHA` to the full intended Git commit if available.
2. Open the study URL, enter an engineering code such as `E001` and the facilitator's allocation slot 1–12. Confirm this is a rehearsal. Optionally enable the summary and separately allow timestamped action types. Never use real employee data or actual participants during rehearsal.
3. Open the next task. Preparation is untimed. The timer starts when the task card opens. Use the assigned method. The facility names, employee IDs, coverage policies and separation of approval steps are visible in the task. Do not give extra grammar coaching to a conversation participant during an approved study.
4. Finish a successful task after the ratings or end an incomplete attempt using the facilitator controls. The session lists completed and unsuccessful attempts. Ending an attempt removes its disposable workspace before opening the next. Reset clears unsaved measurements from the browser. Confirm manually that the facilitator has saved any authorized summary before reset.

The two variants use different site identifiers, dates and wage coefficients. An allocation alternates arms, pairs each family across variants, and rotates family order across all 12 slots. The six tasks cover an initial reviewed staffing plan, verification and repair of an infeasible wage ceiling, and named schedule repair after two absences. The application derives objective values and wage-floor evidence from the production engines. Input caps on the task cards are frozen synthetic scenario requirements.

## Controls, evidence and privacy

- The common wall limit is 12 minutes per attempt. Time to first valid coverage and wage specification uses the arrival time of the earliest matching reviewed specification that the normal planner accepts. A valid infeasible specification qualifies. For named repair, it requires the exact approved availability change, protected shifts, pay, wage cap, coverage and objective. Early confirmed absence or release events are retained as secondary evidence.
- The recorded optimizer-pending measurement covers dispatch through verified result and therefore includes client transport and polling; it is not pure solver CPU time. Visible non-solver time is an activity proxy, excluding time while the page is hidden or waiting for the optimizer. It cannot infer whether the participant was thinking, resting or attending elsewhere. Receipt clocks stop at correct authorization. Rating is untimed.
- Successful invalid availability confirmations and commitment releases, wrongly authorized final schedules, and attempted invalid authorizations are distinct counters. The local JSON can record normalized accepted specifications and synthetic worksite, worker IDs and payments without storing raw conversation text, source workbooks or workspace identifiers. Trusted proctors independently verify the published scores and review event sequences when audit classification is required. Subjective coding of genuine clarification and standardized help is recorded separately. Uncategorized clarification cues are not counted as known necessity.
- All session measures live in the tab until voluntarily exported. The application has no measurement-upload endpoint. The normal planner temporarily persists chat and approvals in each disposable local workspace, which is deleted through the existing application path between tasks. A closed tab, browser crash or forced server stop can interrupt disposal. Run the study in its own temporary database and remove the disposable database after approved evidence export. A crash or forced reload does not produce an automatic recovery record. Use the proctor's separate interruption record.
- The export includes the configured release commit, an application source fingerprint and protocol version. The source fingerprint covers backend, planning and frontend code and dependency declarations. The facilitator verifies the archive or working-tree digest before launch and retains the deployment dependency inventory separately. Optional browser action logs are capped at 1,000 events per attempt. No participant data have been collected.

Participant mode requires `WPA_STUDY_MODE=approved` and a valid full `WPA_STUDY_RELEASE_SHA` in an authorized local deployment, plus the facilitator's approval and consent attestation in the UI. This software gate does not grant research authorization. Follow the faculty-reviewed protocol for recruitment, consent, withdrawal, retention and independent scoring. The participant mode has no coordinator or identity directory.

## Automated check

```sh
python -m pytest -q tests/test_study_mode.py
npm --prefix frontend run build
npm --prefix frontend run test:e2e -- --config playwright.study.config.ts
```

The dedicated Chromium configuration uses an isolated database and a real local study manifest on port 18191. Browser rehearsal exercises the same production optimizer, disposable-workspace deletion and the optional summary. With standard regression mode disabled, the regular browser suite can mock only the manifest to exercise those same product routes. Automated timing data are engineering checks.
