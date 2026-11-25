import {useEffect, useState} from 'react';
import {api, json} from './studio-api';

export type PlanningInputReference = {
  id: string;
  version: number;
  fingerprint: string;
  dataset_id: string;
  dataset_revision: number;
  configuration_version: number;
};

type Dataset = {
  id: string;
  filename?: string;
  sheet?: string | null;
  locations: string[];
  source_kind?: 'canonical' | 'raw';
  source_fingerprint?: string;
};

type ObservationWindow = {
  location_id: string;
  start_date: string;
  end_date: string;
  complete_capture: boolean;
};

type Assessment = {
  fingerprint: string | null;
  ready: boolean;
  blockers: {code: string; message: string}[];
  coverage: Record<string, unknown> & {
    sample_missing?: {location_id: string; bucket_start: string}[];
    sample_outside?: {location_id: string; bucket_start: string}[];
    sample_unsupported_local_time?: {location_id: string; bucket_start: string}[];
  };
};

type Props = {
  workspace: string;
  dataset: Dataset;
  revision: number;
  configurationVersion: number;
  approved: PlanningInputReference | null;
  needsSavedSettings: boolean;
  onApprove: (input: PlanningInputReference) => void;
};

export function PlanningInputReview({workspace, dataset, revision, configurationVersion, approved, needsSavedSettings, onApprove}: Props) {
  const path = '/api/workspaces/' + workspace + '/planning-inputs';
  const raw = dataset.source_kind === 'raw';
  const [timezone, setTimezone] = useState('');
  const [definition, setDefinition] = useState('');
  const [units, setUnits] = useState('');
  const [windows, setWindows] = useState<ObservationWindow[]>(() => dataset.locations.map(location_id => ({
    location_id, start_date: '', end_date: '', complete_capture: false
  })));
  const [files, setFiles] = useState<{id: string; filename: string; sha256: string}[]>([]);
  const [fileId, setFileId] = useState('');
  const [mappingRevision, setMappingRevision] = useState<number | undefined>();
  const [review, setReview] = useState<Assessment | null>(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  useEffect(() => {
    if (!raw) return;
    const abort = new AbortController();
    api<{files: typeof files}>('/api/workspaces/' + workspace + '/files', {signal: abort.signal})
      .then(value => setFiles(value.files.filter(file => file.sha256 === dataset.source_fingerprint)))
      .catch(reason => { if (!abort.signal.aborted) setError(reason.message); });
    return () => abort.abort();
  }, [workspace, dataset.source_fingerprint, raw]);
  useEffect(() => {
    if (!fileId) return;
    const abort = new AbortController();
    const sheet = dataset.sheet ? '?sheet=' + encodeURIComponent(dataset.sheet) : '';
    api<{mapping_revision: number}>('/api/workspaces/' + workspace + '/files/' + fileId + sheet, {signal: abort.signal})
      .then(value => setMappingRevision(value.mapping_revision || undefined))
      .catch(reason => { if (!abort.signal.aborted) setError(reason.message); });
    return () => abort.abort();
  }, [workspace, fileId, dataset.sheet]);

  function editWindow(index: number, changes: Partial<ObservationWindow>) {
    setWindows(current => current.map((window, i) => i === index ? {...window, ...changes} : window));
    setReview(null);
  }

  async function submit(approve = false) {
    if (busy || needsSavedSettings || (approve && !review?.fingerprint)) return;
    setError('');
    setBusy(approve ? 'Approving the reviewed planning input' : 'Checking planning readiness');
    const request = {
      dataset_id: dataset.id, dataset_revision: revision, configuration_version: configurationVersion,
      timezone, demand_definition: definition, demand_units: units, observation_windows: windows,
      ...(raw && fileId ? {source_file_id: fileId, mapping_revision: mappingRevision} : {})
    };
    try {
      if (approve) {
        const input = await api<PlanningInputReference>(path, json({...request, reviewed_fingerprint: review!.fingerprint}));
        onApprove(input);
        setReview(null);
      } else {
        setReview(await api<Assessment>(path + '/assess', json(request)));
      }
    } catch (reason) {
      setError((reason as Error).message);
      setReview(null);
    } finally {
      setBusy('');
    }
  }

  return <section className="sheet planning-review" aria-label="Planning input review">
    <div className="sheet-head">
      <h2>Planning readiness</h2>
      <p>Review what each row counts, which operating intervals you observed, and the saved configuration before approving an input.</p>
    </div>
    <div className="sheet-body">
      {approved && <p role="status">Approved input v{approved.version} · configuration v{approved.configuration_version} · <code>{approved.fingerprint.slice(0, 12)}</code></p>}
      {needsSavedSettings && <p>Save your changes in Team &amp; rules before reviewing this planning input.</p>}
      <details>
        <summary>{approved ? 'Review a new input version' : 'Review and approve an input'}</summary>
        <form onSubmit={event => { event.preventDefault(); void submit(); }}>
          <fieldset disabled={!!busy || needsSavedSettings}>
            <div className="fields">
              <label>Business timezone <input required maxLength={100} placeholder="e.g. America/Indiana/Indianapolis" value={timezone} onChange={event => {setTimezone(event.target.value);setReview(null);}}/></label>
              <label>Demand definition <input required maxLength={240} placeholder="e.g. customer orders placed" value={definition} onChange={event => {setDefinition(event.target.value);setReview(null);}}/></label>
              <label>Demand units <input required maxLength={100} placeholder="e.g. orders" value={units} onChange={event => {setUnits(event.target.value);setReview(null);}}/></label>
            </div>
            {raw && <div className="fields">
              <label>Inspected source <select required value={fileId} onChange={event => {setFileId(event.target.value);setMappingRevision(undefined);setReview(null);}}>
                <option value="">Choose the matching saved spreadsheet</option>
                {files.map(file => <option key={file.id} value={file.id}>{file.filename} · {file.id.slice(0, 8)}</option>)}
              </select></label>
              {files.length === 0 && <p>Attach the original spreadsheet in chat and confirm its worksheet mappings before approving this input.</p>}
              {fileId && <p>Confirmed mapping revision {mappingRevision ?? 'unavailable'}. The approved source must match the dataset preparation.</p>}
            </div>}
            {windows.map((window, index) => <fieldset key={window.location_id}>
              <legend>{window.location_id} observations</legend>
              <div className="fields">
                <label>First observed date <input required type="date" value={window.start_date} onChange={event => editWindow(index, {start_date: event.target.value})}/></label>
                <label>Last observed date <input required type="date" value={window.end_date} onChange={event => editWindow(index, {end_date: event.target.value})}/></label>
              </div>
              {raw && <label className="check"><input type="checkbox" checked={window.complete_capture} onChange={event => editWindow(index, {complete_capture: event.target.checked})}/> I confirm complete event capture for every open interval in these dates. An interval with no events counts as zero.</label>}
            </fieldset>)}
            <div className="actions"><button type="submit">Check planning readiness</button></div>
          </fieldset>
        </form>
        {busy && <p role="status">{busy}…</p>}
        {error && <p role="alert">{error}</p>}
        {review && <>
          <p role="status">{review.ready ? 'Ready to approve with the saved configuration.' : 'Resolve these issues before generating a plan from this input.'}</p>
          {!!review.blockers.length && <ul>{review.blockers.map((item, index) => <li key={item.code + index}>{item.message}</li>)}</ul>}
          <dl className="readiness-counts">
            {Object.entries(review.coverage).filter(([, value]) => typeof value === 'number').map(([label, value]) =>
              <div key={label}><dt>{label.replaceAll('_', ' ')}</dt><dd>{String(value)}</dd></div>)}
          </dl>
          {([
            ['Missing interval examples', review.coverage.sample_missing],
            ['Out-of-scope interval examples', review.coverage.sample_outside],
            ['Unsupported local-time examples', review.coverage.sample_unsupported_local_time]
          ] as const).map(([label, examples]) => examples?.length ? <details key={label}>
            <summary>{label}</summary>
            <ul>{examples.map(row => <li key={row.location_id + row.bucket_start}>{row.location_id} · {row.bucket_start.replace('T', ' ')}</li>)}</ul>
          </details> : null)}
          {review.ready && <button type="button" className="primary" disabled={!!busy || needsSavedSettings} onClick={() => void submit(true)}>Approve planning input</button>}
        </>}
      </details>
    </div>
  </section>;
}
