import React from 'react';
import methodology from '../../docs/methodology.md?raw';

export function PlanningGuide(){
  return <section>
    <h2>Local data and privacy</h2>
    <p>Uploads, employee availability, wage assumptions, conversations and approved decisions are stored on this computer in the local SQLite database, normally outputs/local/workforce.sqlite. The model-disabled team profile sends no prompts to an AI provider. Use pseudonymous employee IDs and collect only the fields needed for scheduling.</p>
    <p>Delete a workspace from the workspace menu to remove its application records. Exported workbooks, downloaded files, backups and operating-system snapshots need separate deletion. Recovery of deleted database pages may still be possible. Use operating-system disk encryption and a private user account for business information.</p>
    <h2>Manager tutorial</h2>
    <ol>
      <li>In Import data, upload demand or map the timestamp and quantity from a booking or sales export. Check the dates and locations, then select Use this dataset.</li>
      <li>In Business configuration, enter operating hours, role costs, coverage rules and shift limits. Export the setup to reuse it next time.</li>
      <li>In Demand &amp; risk, choose a horizon and protection level. Advanced settings let you choose which models to compare. WAPE measures total absolute error relative to total demand. MAE measures average error per interval.</li>
      <li>In Data library, approve the observation dates, time zone and demand units. In Generate plan, open Review budget and coverage to set a hard paid-wage cap. You can also request a cap in chat, then review the extracted date, location and coverage before calculating.</li>
      <li>In Employee rosters, import the roster and availability. Select a saved staffing plan, calculate named assignments, choose the shifts to protect and approve the roster.</li>
      <li>Open the approved roster and choose Ask about this roster to review absences. For a combined review, give one employee ID and exact date per clause, separated by semicolons. Confirm availability, authorize any exact protected releases and enter cancellation pay for each. Compare costs and assignment changes before choosing a repair.</li>
      <li>Open the approved repair to download its Excel workbook with wages, commitments, releases, and the source of reviewed availability changes.</li>
    </ol>
    <h2>Planning methodology</h2>
    <p>The planner tests each forecast on later periods of historical demand. Conservative uses P90 from the quantile model or adjusts a point forecast with the 90th percentile of historical residuals.</p>
    <p>The optimizer first minimizes weighted shortage. It then keeps that shortage within the solver tolerance while minimizing the cost of paid shifts, including buffers.</p>
    <a className="button" download="planning-methodology.md" href={'data:text/markdown;charset=utf-8,'+encodeURIComponent(methodology)}>Download the full methodology</a>
  </section>;
}
