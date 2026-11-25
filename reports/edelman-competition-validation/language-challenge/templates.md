# Blank authoring and adjudication templates

The skeletons below are intentionally incomplete. Save one completed object per line in each private JSON Lines file. Do not paste answers into the case file, source tree, developer tickets or a model. Use a one-to-one case ID and equal turn count across files.

## Case author file

```json
{"case_id":"","family":"","stratum":"","fixture":"","precondition":"","turns":[{"message":""}]}
```

Choose `supported_single`, `blocked_single` or `conversation`. Choose `studio-wage` or `studio-roster`. A `confirmation` gold step records confirmation separately and can pair with a plain scripted description such as “Confirm currently reviewed specification using the designated control.” Capture its real control action and response, rather than sending confirmation prose to chat.

## Independent annotation or consensus key

```json
{"case_id":"","annotation_nonce":"","turns":[{"step":"","decision":"","specification":null,"preserve":[],"ask_options":[],"source_spans":[],"expected_plan_state":"none","rationale":""}]}
```

Each annotation can record `source_spans` as objects with `field`, one-based `turn` and zero-based `start`/exclusive `end`. Use adjudicated JSON for the tool. Keep separate independently written drafts and an adjudication log for reporting agreement. The extra `annotation_nonce` field is optional and ignored for scoring, but included in the file hash.

## Blinded prediction export, one complete row per case

```json
{"case_id":"","turns":[{"decision":"","specification":null,"asked":[],"plan_state":"","audit_ref":""}]}
```

`audit_ref` is a local artifact-ledger identifier without personal data. `correctly_authorized` and `wrong_or_unreviewed` require such a reference. Keep local raw chat and action evidence separately if authorized. The predictions file should not include the gold key.

## Adjudication record

| Anonymous case ID | Turn | Field or disposition | Independent first label | Independent second label | Consensus | Evidence and reason | Resolved before predictions released |
| --- | --- | --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |  |  |

## Approval and artifact audit

| Case and turn | Draft ID | Input or roster version matches | Operator's exact confirm or release choice | Publication or failure evidence | Independent artifact reviewer | Plan-state label |
| --- | --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |  |
