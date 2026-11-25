# Partner outreach and advisory shadow pilot

**Status, November 25, 2026.** This is a partner-ready draft for the project lead after university and data-owner review. No outreach occurred, no partner was selected, and no operational results or measured values exist.

## Outreach draft

**Subject** — Would you review a workforce-planning comparison for one location?

Hello [manager name],

Our Purdue project team is evaluating a planning tool for a practical staffing problem, such as scheduling against weekly demand or repairing a roster when employees are absent. We are looking for one organization willing to run a small shadow comparison. You would continue your normal scheduling process. With approval from your data owner, we would use a limited pseudonymous extract and prepare comparison schedules independently. You would review them privately. Your scheduling and payroll systems would remain under your control.

We would like to learn which requirements make a schedule useful, track the time your normal process takes where permitted, and compare cost, role coverage and changes to existing commitments. If you are open to a short scoping call, we can agree on a single site, the information needed and who can receive it before anything is shared. Please avoid sending any staff or customer information in a reply.

[Project lead and approved institutional contact]

## Data request for a single authorized site

| Extract | Minimum fields and provenance | Handling |
| --- | --- | --- |
| Operating periods | Site code, local timezone, day and open or closed intervals, dated exceptions, observation period, lead time when roster is approved | Manager confirms boundaries and daylight-saving treatment. |
| Historical demand or workload | Day and local 15/30/60-minute interval, observed workload and unit, site, service/product category if pivotal, closed and unavailable records, actual data timestamp | Prefer aggregate exports. Provide no customer identifiers or free text. Keep future observations separate from as-of inputs. |
| Staffing and service rules | Shift lengths, opening/closing allowances, role grids, minimum staffing and peak coverage, skill codes, applicable rest/paid-work policies, shortage authority and operational reason | Capture explicit approval for every rule. Map only rules with verified implementation. Review uncovered units and service-link assumptions with the manager. |
| Workforce availability | Pseudonymous stable employee code, roles/skills, site eligibility, date, local start and exclusive end, paid-hour limits, known absences by code, open-shift status | Data owner holds any reidentification map. Exclude names, reasons, contact data and medical information. |
| Wage information | Approved role or worker hourly wage assumptions, applicable currency, additional costs or pay obligations, whether rates and obligations are actual or assumed | Role-level bands may suffice. Use exact covered increments. Do not ingest bank, tax or payroll identity data. |
| Normal schedule | As-of version, shift and paid interval, worker code, role, actual approvals, unchanged commitments, release permission and when updates were known | Store source timestamps and approve baseline before comparison. |
| Effort and outcomes | Task and cycle ID, elapsed and active effort, rework, overrides and actual service, hours or wages where authorized | Separate measured behavior from assumptions. Avoid monitoring unrelated activity or collecting protected attributes. |

Before any transfer, agree on purpose, authorized storage, least-privilege access, recipient list, retention, deletion, publication permissions, disclosure, incident process and any required university route. The project team must receive written permission for any real data use and separate permission for business attribution or release of results. Prefer manager-approved extracts over direct systems access. A synthetic walkthrough should verify the process before requesting the real extract.

## Shadow protocol

1. Choose one repeated staffing decision, one site and an initial three to four scheduling cycles if feasible. Scope success and failure criteria before the first cycle. Test whether the workflow can meet the partner's constraints and what would force a stop. Use a frozen model, timestamps and worksheet definitions.
2. At the start of each cycle, freeze the demand history, known schedules, decision-time information, cap and approved rules. The manager follows the ordinary process and reviews normal constraints. The research runner constructs an alternative from the same information, without future demand or staffing revelations. Log timing and late shocks when those observations are authorized.
3. Keep alternative schedules advisory and restricted. Record hard-rule checks, solver status, objective, runtime, manual alterations and feasibility on both methods. Review differences in labor, required service and disruption. An alternative that misses coverage should stay in the results. Ask what explains manager overrides. Make an actual change only through the organization's existing approvals.
4. After the cycle, the authorized manager or data owner reports the actual managed plan, paid or confirmed hours, demand and available service measures. Store measured outcomes separately from hypothetical predictions. A shadow schedule's modeled advantages are counterfactual while it remains unpublished.
5. Review paired differences over all intended cycles, including unusable data, timeouts, infeasible alternatives and withdrawals. Report which results depend on assumed rather than observed costs, the partner's assessment of feasibility and constraints left out. Request explicit permission for any aggregate summary, name, quote, figure or case assignment used in competition.

## Financial impact and decision record

| Measure | Computation and interpretation |
| --- | --- |
| Manager effort | Observed minutes in the existing process minus observed minutes in a comparable approved tool-assisted task. Multiply measured hours by an authorized loaded labor rate only if the manager can justify it. Timings of automated processes or researcher preparation are separate. |
| Modeled labor | Compute at agreed demand, scope and service standard. Compare wages, overtime and named cancellation liabilities once each. An observed payroll total applies only to the schedule actually executed. |
| Coverage and service | Report missed worker-hours and attainment by role and site. Use actual waits, throughput or completion only if measured with known denominators. Do not monetize gaps without a defensible verified conversion. |
| Disruption | Report additions, removals, changed employees and retained protected assignments. Keep in native units unless the business substantiates a value. |
| Implementation | Include actual training, mapping, setup, review and maintenance time, plus authorized cash costs. Report sunk and recurring items separately. |
| Net | Only combine attributed, consistently measured monetary items. Present modeled payroll ranges, measured process differences and service outcomes in their own columns. Record assumptions, discounting, scale basis and uncertainty before any annualization. |

Cycle worksheet columns should include data snapshot and as-of time, agreed cap and rules, baseline and candidate status, omissions, runtime, observed minutes, modeled wage summary, actual approved payroll if available, coverage, edits, business-review status and override reasons. A preliminary decision can recommend continued advisory testing, withdrawal, or a separately authorized operational trial. This draft supports an authorized shadow pilot. It contains no field measurements.
