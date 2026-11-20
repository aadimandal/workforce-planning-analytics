import React from 'react';
import methodology from '../../docs/methodology.md?raw';

export function PlanningGuide(){
  return <section>
    <h2>Manager tutorial</h2>
    <ol>
      <li>In Import data, upload demand or map the timestamp and quantity from a booking or sales export. Check the dates and locations, then select Use this dataset.</li>
      <li>In Business configuration, enter operating hours, role costs, coverage rules and shift limits. Export the setup to reuse it next time.</li>
      <li>In Demand &amp; risk, choose a horizon and protection level. Advanced settings let you choose which models to compare. WAPE measures total absolute error relative to total demand. MAE measures average error per interval.</li>
      <li>Generate the plan and review each location's scheduled and required staff. Compare the cost and uncovered demand under each protection scenario.</li>
      <li>Download the selected scenario's workbook. Review breaks, employee availability and qualifications when assigning people to the role slots.</li>
    </ol>
    <h2>Planning methodology</h2>
    <p>The planner tests each forecast on later periods of historical demand. Conservative uses P90 from the quantile model or adjusts a point forecast with the 90th percentile of historical residuals.</p>
    <p>The optimizer first minimizes weighted shortage. It then keeps that shortage within the solver tolerance while minimizing the cost of paid shifts, including buffers.</p>
    <a className="button" download="planning-methodology.md" href={'data:text/markdown;charset=utf-8,'+encodeURIComponent(methodology)}>Download the full methodology</a>
  </section>;
}
