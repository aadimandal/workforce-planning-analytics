import { createContext, useContext } from 'react';
import { planFor, traces } from './model';
import type { Analysis } from './workspace';

/** Shared interface for manual review tools and future assistants mounted inside the explorer. */
export function reviewContext(a: Analysis) {
  const baseline = a.saved?.result;
  const run = a.filters.scenario === 'proposal' ? a.draft?.preview : baseline;
  const plan = run && planFor(run, a.filters.scenario),
    selected = a.selection;
  const period = run?.resolved.periods.find((p) => p.id === selected?.periodId);
  const evidence =
    selected?.evidence ??
    (period && plan
      ? traces(
          plan,
          period.id,
          typeof selected?.row.role_id === 'string' ? selected.row.role_id : undefined,
          selected?.row.bucket_start,
        )
      : []);
  return {
    workspace: a.workspace,
    runId: run?.id,
    baselineId: baseline?.id,
    revision: baseline?.revision,
    capabilities: a.caps,
    section: a.section,
    filters: a.filters,
    selected,
    assumptions: period?.policy,
    provenance: period?.provenance,
    evidence,
    draft: a.draft,
    validation: a.draft?.impact,
    warnings: [
      ...(run?.warnings ?? []),
      ...(plan?.warnings ?? []),
      ...(a.draft?.impact?.warnings ?? []),
      ...(selected?.limitations ?? []),
    ],
    canEdit: !!baseline && !a.busy && a.approved === null,
    canValidate: !!a.draft && !a.busy,
    canPreview: !!a.draft?.impact && !a.busy,
    awaitingApproval: !!a.draft?.preview && !a.busy,
    navigate: a.navigate,
    select: a.select,
    filter: a.filter,
    edit: a.edit,
    validate: a.validate,
    preview: a.preview,
    discard: a.discard,
  };
}
export const ReviewContext = createContext<ReturnType<typeof reviewContext> | null>(null);
export function useReviewContext() {
  const shared = useContext(ReviewContext);
  if (!shared) throw Error('Mount review tools inside the Results & Analysis workspace.');
  return shared;
}
