import { useRef, useState } from 'react';
import {
  editedDraft,
  initialFilters,
  type Capabilities,
  type Change,
  type Draft,
  type Filters,
  type Impact,
  type Listed,
  type Run,
  type Saved,
  type Section,
  type Selection,
} from './model';

export async function request<T>(
  base: string,
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const response = await fetch(base + '/api/operations/v1' + path, {
    signal,
    credentials: 'include',
    ...(body === undefined
      ? {}
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  });
  const data = await response.json();
  if (!response.ok) {
    const detail = data.detail;
    const message = Array.isArray(detail)
      ? detail.map((item) => item.loc.join('.') + ' — ' + item.msg).join('\n')
      : (detail?.message ?? detail);
    throw Error(
      (response.status === 409 ? 'Revision conflict. ' : '') +
        (typeof message === 'string' ? message : response.statusText),
    );
  }
  return data;
}
export const workspacePath = (id: string) => '/workspaces/' + encodeURIComponent(id);
export function useAnalysis(base: string) {
  const [workspace, setWorkspace] = useState(''),
    [list, setList] = useState<Listed[]>([]);
  const [saved, setSaved] = useState<Saved | null>(null),
    [caps, setCaps] = useState<Capabilities | null>(null);
  const [section, setSection] = useState<Section>('Overview'),
    [filters, setFilters] = useState<Filters>(initialFilters);
  const [focus, setFocus] = useState('');
  const [selection, select] = useState<Selection | null>(null),
    [draft, setDraft] = useState<Draft | null>(null);
  const [error, setError] = useState(''),
    [busy, setBusy] = useState(''),
    [notice, setNotice] = useState('');
  const [approved, setApproved] = useState<number | null>(null);
  const pending = useRef(false);
  const path = workspacePath(workspace);
  async function task(label: string, work: () => Promise<void>) {
    if (pending.current) return;
    pending.current = true;
    setBusy(label);
    setError('');
    setNotice('');
    try {
      await work();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      pending.current = false;
      setBusy('');
    }
  }
  function resetView() {
    setDraft(null);
    select(null);
    setFilters(initialFilters);
    setApproved(null);
    setSection('Overview');
  }
  async function open(wid: string, id?: string) {
    await task('Opening completed runs', async () => {
      const route = workspacePath(wid);
      const [runs, cap] = await Promise.all([
        request<Listed[]>(base, route + '/previews'),
        request<Capabilities>(base, '/capabilities'),
      ]);
      const chosen = id || runs[0]?.id;
      const snapshot = chosen
        ? await request<Saved>(base, route + '/previews/' + encodeURIComponent(chosen))
        : null;
      if (snapshot?.request.proposal_id)
        throw Error('Open an approved baseline run to review proposals.');
      resetView();
      setList(runs);
      setWorkspace(wid);
      setCaps(cap);
      setSaved(snapshot);
      if (!snapshot) setNotice('This workspace has no completed operational planning runs.');
    });
  }
  function navigate(next: Section, entity = '') {
    setSection(next);
    setFocus(entity);
    select(null);
  }
  function filter(field: keyof Filters, value: string) {
    setFilters((f) => ({
      ...f,
      [field]: value,
      ...(['location', 'type', 'start', 'end'].includes(field) ? { period: '' } : {}),
    }));
    select(null);
  }
  function edit(change: Change) {
    if (!saved || pending.current || approved !== null) return;
    try {
      setDraft(editedDraft(saved, draft, change));
      setNotice('Draft changed. Validate to review its impact.');
      setError('');
      setFilters((f) => ({ ...f, scenario: 'baseline' }));
    } catch (e) {
      setError(String(e));
    }
  }
  function discard() {
    if (pending.current) return;
    setDraft(null);
    select(null);
    setFilters((f) => ({ ...f, scenario: 'baseline' }));
    setError('');
    setNotice('Draft discarded.');
  }
  function proposalBody() {
    if (!saved || !draft) throw Error('Edit an assumption first.');
    const source = saved.source;
    return {
      start: saved.request.start,
      end: saved.request.end,
      revision: saved.result.revision,
      configuration: draft.configuration,
      ...(source ? { raw_id: source.raw_id, candidate_revision: source.candidate_revision } : {}),
    };
  }
  async function validate() {
    if (!draft) return;
    await task('Validating changes', async () => {
      const impact = await request<Impact>(base, path + '/validate', proposalBody());
      setDraft({ ...draft, impact, proposal: undefined, preview: undefined });
      setNotice('Draft validated. Review the affected periods and roles.');
    });
  }
  async function preview() {
    if (!saved || !draft?.impact) return;
    await task('Computing proposed plan', async () => {
      const p = await request<Impact & { id: string }>(base, path + '/proposals', proposalBody());
      const run = await request<Run>(base, path + '/preview', { ...saved.request, proposal_id: p.id });
      setDraft({ ...draft, impact: p, proposal: p.id, preview: run });
      select(null);
      setNotice('Proposed plan ready for comparison.');
    });
  }
  async function refresh(revision: number) {
    if (!saved) return;
    const run = await request<Run>(base, path + '/preview', { ...saved.request, revision });
    const [snapshot, runs] = await Promise.all([
      request<Saved>(base, path + '/previews/' + run.id),
      request<Listed[]>(base, path + '/previews'),
    ]);
    resetView();
    setSaved(snapshot);
    setList(runs);
    setNotice('Opened the active configuration at revision ' + revision + '.');
  }
  async function approve() {
    if (!saved || !draft?.proposal || !draft.preview) return;
    await task('Applying reviewed proposal', async () => {
      const active = await request<{ revision: number }>(
        base,
        path + '/proposals/' + draft.proposal + '/apply',
        { revision: saved.result.revision, approved: true },
      );
      discardAfterApproval(active.revision);
      await refresh(active.revision);
    });
  }
  async function recover() {
    await task('Opening current configuration', async () => {
      const active = await request<{ revision: number }>(base, path + '/configuration');
      await refresh(active.revision);
    });
  }
  function discardAfterApproval(revision: number) {
    setDraft(null);
    select(null);
    setFilters(initialFilters);
    setApproved(revision);
  }
  return {
    base,
    workspace,
    path,
    list,
    saved,
    caps,
    section,
    focus,
    filters,
    selection,
    draft,
    error,
    busy,
    notice,
    approved,
    open,
    navigate,
    filter,
    select,
    edit,
    discard,
    validate,
    preview,
    approve,
    recover,
    retryRefresh: () => approved !== null && task('Refreshing approved plan', () => refresh(approved)),
  };
}
export type Analysis = ReturnType<typeof useAnalysis>;
