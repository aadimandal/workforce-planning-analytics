# Current provider compatibility

V23 preserves operating-history/1.0 with13 required fields and the legacy buffered
registration target. The commercial ZIP manifest remains commercial-package/1.0.
Read Provider_Integration_Specification.md and Planning_ZIP_Extension.md. New plans
and weekly updates each take one facility CSV or flat ZIP. Optional planning
adjuncts are interpreted only by the existing manager adapter, not by older direct
commercial readers. Availability is accepted for new plans and explicitly rejected
for committed anonymous-headcount revisions. Complete historical zero/missing,
timezone, completed-month membership and cutoff semantics remain unchanged.

V23 blocks operational revisions before their facility-local effective date,
cutoffs before that date and mixing synthetic/operational histories. Explicit
historical/synthetic replay remains isolated. No new provider fields, real Omnify
connector, resource denominator or live-provider acceptance is implied.
