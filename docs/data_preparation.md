# Data preparation for booking-driven workload

The completed client research converted registrations into a half-hour measure of concurrent workload. The forecast target is the peak buffered registration count within an operating half-hour. One person may appear in several registrations. Actual attendance, walk-ins, unmet booking demand, payroll and membership activity require separate evidence.

## Join and qualify source records

1. Check that the registration key and session key are each populated and unique in their respective extracts. Preserve one row per stable registration key and resolve key conflicts before counting. Join many registrations to one session through the stable session key.
2. Recover the scheduled start, end and service day from session records and local date and time lookups. Apply the approved facility mapping before aggregation. Unlinked registrations cannot contribute a timed workload.
3. Keep sessions with strictly positive scheduled duration of at most 60 minutes. Each retained registration contributes one unit to its qualifying session. The duration rule defines the research proxy for short-format training.
4. Use a cutoff appropriate to the task. For reconstructed forecast inputs, both registration creation and the service day had to precede the forecast origin where those fields supported the reconstruction. Score against separately retained later outcomes and the outcome support mask.

The final target counted eligible registration records across retained outcome labels, including records still marked booked. Checked-in and no-show labels could corroborate that session activity was recorded. They did not filter the target numerator. The archive did not establish a comprehensive cancellation rule or the exact status known at each original decision date.

## Aggregate exact ticks before half-hours

For a session with scheduled start `a` and end `b`, start at `a − 15 minutes`. Advance by 15 minutes through the final tick at or before `b`. The implementation represents the ending bound as the cleanup-buffered end minus one internal interval. It therefore includes the tick at the scheduled end only if the end falls on that session's tick sequence.

At every identical timestamp, sum registration counts across all contributing sessions. Floor each tick timestamp to its local clock half-hour. Take the **maximum** concurrent tick count within each half-hour. This retains peak overlap without counting the same registration twice in a half-hour merely because it appears at two ticks.

Apply the approved weekly operating hours and date-specific exceptions such as altered hours or closures. Exclude closed intervals from the operating grid. The workload-tick rules apply to bookings. The paid preparation and cleanup rules for individual worker shifts are a separate calculation in [scheduling methodology](scheduling_methodology.md).

### Worked example with hypothetical registrations

One registration is linked to a session from minute 15 through minute 45. One more is linked to a session from minute 30 through minute 60. Times are relative to an arbitrary local half-hour boundary.

| Tick in minutes | First session | Second session | Concurrent total | Half-hour |
| ---: | ---: | ---: | ---: | --- |
| 0 | 1 | 0 | 1 | [0, 30) |
| 15 | 1 | 1 | 2 | [0, 30) |
| 30 | 1 | 1 | 2 | [30, 60) |
| 45 | 1 | 1 | 2 | [30, 60) |
| 60 | 0 | 1 | 1 | [60, 90) |

The resulting workloads are **2, 2 and 1**. The example illustrates the workload transformation before any facility-specific calendar or staffing rules.

## Preserve the difference between zero and unknown

The retrospective study required corroborating evidence for outcome support, from historical shift overlap or finalized eligible session records. In the preserved reconstruction, zero-load observations had affirmative shift evidence. An absent registration row alone did not establish zero. Unsupported intervals stayed unknown and were excluded from outcome denominators.

The client application accepts a prepared history with an explicit, validated workload for every expected operating half-hour in its declared date range. Blank outcomes and unsupported intervals must be resolved upstream before that history can pass intake. The research replay could use supported observations from a historical reconstruction with gaps. See the [client data contract](client_data_contract.md) and [forecasting methodology](methodology.md).
