# Staffing results

The completed staffing study tested historical booking-derived workload at one facility. It used chronological four-week forecasts and assessed six options across the same evaluation windows. Each option combined one demand-protection level with one shift policy. The repository demonstration uses synthetic inputs, so its output illustrates the workflow independently of the historical study. Exact historical results and the source-to-claim register are held for authorized review.

## Coverage and modeled labor expense

| Option | What it tests |
| --- | --- |
| Lean / Cost-efficient | Lower demand protection with feasible shift starts throughout the operating day. |
| Lean / Peak-ready | The same protection with weekday peak-start restrictions. |
| Balanced / Cost-efficient | Intermediate protection and the reference for the cost index. |
| Balanced / Peak-ready | The same protection with weekday peak-start restrictions. |
| Safety-first / Cost-efficient | Higher protection with feasible shift starts throughout the operating day. |
| Safety-first / Peak-ready | Higher protection with weekday peak-start restrictions. |

The aggregate comparison holds the outcome mask, feasible staffing denominator, calendar and wage basis constant. The wage index is 100 times an option's modeled paid wages divided by the Balanced / Cost-efficient estimate. Index values describe proportional modeled expense across a common planning scope. Staffing coverage uses recorded-workload requirements among supported intervals within the site cap. The model reports requirements above the cap separately.

Moving from Lean to Balanced materially increased coverage on the tested horizon. A move from Balanced to Safety-first added further protection and raised modeled expense, with smaller incremental coverage gains in the Cost-efficient comparison. Balanced / Peak-ready raised modeled expense and added modest coverage compared with Balanced / Cost-efficient, while shifting starts away from the restricted period. Manager preference for predictable handoffs and actual service outcomes should inform any decision about Peak-ready.

## Where extra staffing came from

The historical classification compares active scheduled trainers with the active requirement derived from later workload. Each evaluated interval has one class.

- **Understaffed.** The schedule has fewer active trainers than the recorded-workload requirement.
- **Exactly matched.** Planned active staffing equals the requirement.
- **Additional staffing.** The planned active count exceeds that requirement.

Additional active staffing appeared frequently in the reference plan. The private accounting analysis found that higher forecast-based requirements explained most of the extra active time. Shift construction accounted for the remainder. To avoid double counting, classify each scheduled trainer position above the recorded requirement as **forecast-related** if it falls within the capped forecast staffing target, or **shift-related** if it falls above that target. Compute active hours by multiplying those trainer positions by the half-hour duration. Both causes can occur within the same interval. This is an allocation of observed differences under the archived schedule.

The minimum applies when translating both forecast and recorded workload into trainers. Minimum shift lengths and overlapping active shifts can carry coverage into a neighboring interval. Preparation, cleanup and qualifying paid continuity affect paid hours. Active staffing counts the shifts working in the interval. Extra capacity and shortage may coexist at different times. Estimating avoidable expense requires an alternative feasible schedule, comparable worker assignment and a service-risk check.

## Limits and use

This is a retrospective comparison for one facility. The registration proxy describes booking-derived activity and only supported intervals enter the score. Original decision-time snapshots, realized trainer availability, a comparable current-practice payroll baseline and actual changes in customer access remain unverified. The observed historical trade-offs support reference planning and a supervised pilot. Transfer to another facility requires local capacity, calendar, availability and demand validation.

See [Demand forecasting and evaluation](forecasting_evaluation.md) and [Strategic analysis](strategic_analysis.md).
