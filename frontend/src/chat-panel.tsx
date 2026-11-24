import React, {useEffect, useRef, useState} from 'react';
import {aiLabel, clockNow, emphasis, formatValue, hourLabel, niceMax, paragraphs, timelineRange, type AiInfo,
  type BarsBlock, type Block, type ChatReply, type DataInfo, type Message, type TableBlock, type TimelineBlock} from './chat-model';

type Props = {apiBase:string; datasetId?:string; datasetName?:string; config?:unknown; workspaceId?:string; datasetRevision?:number; settings?:unknown; runId?:string; operationalWorkspaceId?:string; operationalRunId?:string; onOpenRun?:(id:string)=>void; onUseOwnData:()=>void};
const COLORS = ['#2A4BD7', '#E8772E', '#17885B', '#8A4FBF'];
const NEUTRAL = '#B7C1CE';
const seriesColor = (name:string, j:number) => /average|usual|recent|last/i.test(name) ? NEUTRAL : COLORS[j % COLORS.length];

function Bars({block}:{block:BarsBlock}){
  const width = 640, height = 210, left = 46, bottom = 46, top = 12;
  const max = niceMax(Math.max(...block.series.flatMap(s => s.values), 0));
  const slot = (width - left - 8) / Math.max(block.labels.length, 1);
  const barW = Math.min(26, (slot * 0.72) / block.series.length);
  const y = (v:number) => top + (height - top - bottom) * (1 - v / max);
  const ticks = [0, 0.5, 1].map(t => t * max);
  const thin = block.labels.length > 14;
  const dated = block.labels.every(l => /^[A-Z][a-z]{2} /.test(l));
  const first = (l:string) => dated ? l.split(' ')[0] : l.replace(':00', '').replace(' AM', 'a').replace(' PM', 'p');
  const rest = (l:string) => dated ? l.split(' ').slice(1).join(' ') : '';
  return <figure className="chat-figure"><figcaption>{block.title}</figcaption>
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={block.title}>
      {ticks.map(t => <g key={t}><line x1={left} x2={width - 8} y1={y(t)} y2={y(t)} className="chat-grid"/><text x={left - 6} y={y(t) + 4} textAnchor="end" className="chat-axis">{formatValue(t, block.unit)}</text></g>)}
      {block.labels.map((label, i) => <g key={label + i}>
        {block.series.map((s, j) => { const v = s.values[i] ?? 0, x = left + i * slot + (slot - barW * block.series.length) / 2 + j * barW;
          return <rect key={s.name} x={x} y={y(v)} width={barW - 2} height={Math.max(0, y(0) - y(v))} fill={seriesColor(s.name, j)} rx={1.5}><title>{`${label} · ${s.name}: ${formatValue(v, block.unit)}`}</title></rect>; })}
        {(!thin || i % 2 === 0) && <text x={left + i * slot + slot / 2} y={height - bottom + 16} textAnchor="middle" className="chat-axis">{first(label)}</text>}
        {(!thin || i % 2 === 0) && <text x={left + i * slot + slot / 2} y={height - bottom + 30} textAnchor="middle" className="chat-axis chat-sub">{rest(label)}</text>}
      </g>)}
    </svg>
    {block.series.length > 1 && <div className="chat-legend">{block.series.map((s, j) => <span key={s.name}><i style={{background: seriesColor(s.name, j)}}/>{s.name}</span>)}</div>}
  </figure>;
}

function Timeline({block}:{block:TimelineBlock}){
  const [lo, hi] = timelineRange(block.items);
  const width = 640, row = 22, left = 150, top = 22, height = top + block.items.length * row + 6;
  const x = (iso:string) => { const d = new Date(iso); const h = d.getHours() + d.getMinutes() / 60; return left + (width - left - 10) * ((h || (d.getHours() === 0 ? 24 : 0)) - lo) / (hi - lo); };
  const groups = [...new Set(block.items.map(i => i.group))];
  const hours = Array.from({length: hi - lo + 1}, (_, k) => lo + k);
  return <figure className="chat-figure"><figcaption>{block.title}</figcaption>
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Shift timeline">
      {hours.map(h => <g key={h}><line x1={x(new Date(2000, 0, 1, h).toISOString())} x2={x(new Date(2000, 0, 1, h).toISOString())} y1={top - 4} y2={height} className="chat-grid"/>
        <text x={x(new Date(2000, 0, 1, h).toISOString())} y={top - 8} textAnchor="middle" className="chat-axis">{hourLabel(h)}</text></g>)}
      {block.items.map((item, i) => <g key={i}>
        <text x={left - 8} y={top + i * row + 15} textAnchor="end" className="chat-axis chat-label">{item.label}</text>
        <rect x={x(item.start)} y={top + i * row + 3} width={Math.max(4, x(item.end) - x(item.start))} height={row - 7} rx={3} fill={COLORS[groups.indexOf(item.group) % COLORS.length]} className="strip">
          <title>{`${item.label}: ${new Date(item.start).toLocaleTimeString('en-US', {hour:'numeric', minute:'2-digit'})} – ${new Date(item.end).toLocaleTimeString('en-US', {hour:'numeric', minute:'2-digit'})}`}</title></rect>
        <rect x={x(item.start)} y={top + i * row + 3} width={6} height={row - 7} rx={2} className="strip-cap"/>
      </g>)}
    </svg></figure>;
}

function Table({block}:{block:TableBlock}){
  return <div className="chat-table"><div className="chat-table-title">{block.title}</div><div className="table"><table>
    <thead><tr>{block.columns.map(c => <th key={c}>{c}</th>)}</tr></thead>
    <tbody>{block.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{String(c)}</td>)}</tr>)}</tbody></table></div></div>;
}

function Rich({text}:{text:string}){
  return <>{emphasis(text).map((part, i) => part.bold ? <strong key={i}>{part.text}</strong> : <React.Fragment key={i}>{part.text}</React.Fragment>)}</>;
}

function BlockView({block}:{block:Block}){
  if (block.type === 'bars') return <Bars block={block}/>;
  if (block.type === 'table') return <Table block={block}/>;
  if (block.type === 'timeline') return <Timeline block={block}/>;
  return <p className="chat-note">{block.text}</p>;
}

export function ChatPanel({apiBase, datasetId, datasetName, config, workspaceId, datasetRevision, settings, runId, operationalWorkspaceId, operationalRunId, onOpenRun, onUseOwnData}:Props){
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [data, setData] = useState<DataInfo|null>(null);
  const [ai, setAi] = useState<AiInfo>(null);
  const conversation = useRef<string|null>(null);
  const counter = useRef(0);
  const log = useRef<HTMLDivElement>(null);
  const source = JSON.stringify(operationalRunId
    ? {operational_workspace_id: operationalWorkspaceId, operational_run_id: operationalRunId}
    : datasetId ? {dataset_id: datasetId, dataset_name: datasetName, workspace_id: workspaceId, revision: datasetRevision,
      config, settings, run_id: runId} : {});
  const generation = useRef(0);
  const pending = useRef<AbortController|null>(null);

  useEffect(() => {
    const version = ++generation.current;
    const controller = new AbortController();
    conversation.current = null;
    pending.current?.abort();
    setMessages([]);
    setData(null);
    setAi(null);
    setBusy(false);
    fetch(`${apiBase}/api/chat/intro`, {method:'POST', credentials:'include', headers:{'Content-Type':'application/json'},
      body:source, signal:controller.signal})
      .then(r => r.ok ? r.json() : r.json().then(b => Promise.reject(new Error(b.detail ?? 'The planner is unavailable.'))))
      .then((intro:{reply:string; suggestions:string[]; data:DataInfo; ai:AiInfo}) => {
        if (generation.current !== version || controller.signal.aborted) return;
        setData(intro.data);
        setAi(intro.ai);
      })
      .catch((e:Error) => {
        if (generation.current === version && !controller.signal.aborted)
          setMessages([{id: counter.current++, from:'planner', text:e.message, error:true, time:clockNow()}]);
      });
    return () => { controller.abort(); pending.current?.abort(); };
  }, [source, apiBase]);

  // Keep the latest question in view: answers can be long, so scroll to where the question starts, not to the bottom.
  useEffect(() => {
    const box = log.current;
    const questions = box?.querySelectorAll<HTMLElement>('.chat-msg.manager');
    const latest = questions?.[questions.length - 1];
    if (box && latest) box.scrollTo({top: latest.offsetTop - 8, behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'});
  }, [messages, busy]);

  async function send(text:string){
    const message = text.trim();
    if (!message || busy) return;
    const version = generation.current;
    const controller = new AbortController();
    pending.current = controller;
    setInput('');
    setMessages(m => [...m, {id: counter.current++, from: 'manager', text: message, time: clockNow()}]);
    setBusy(true);
    try {
      const response = await fetch(`${apiBase}/api/chat`, {method: 'POST', credentials:'include', signal:controller.signal, headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({...JSON.parse(source), message, conversation_id: conversation.current})});
      const body = await response.json();
      if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'Something went wrong.');
      if (controller.signal.aborted || version !== generation.current) return;
      const reply = body as ChatReply;
      conversation.current = reply.conversation_id;
      setData(reply.data);
      setMessages(m => [...m, {id: counter.current++, from: 'planner', text: reply.reply, blocks: reply.blocks, suggestions: reply.suggestions,
        run_id:reply.run_id, source_evidence:reply.source_evidence, facts:reply.facts, scope:reply.scope, assumptions:reply.assumptions,
        download: reply.download_url ? apiBase + reply.download_url : null, time: clockNow(), engine: reply.engine}]);
      if (reply.engine === 'ai') setAi(reply.ai);
    } catch (e) {
      if (controller.signal.aborted || version !== generation.current) return;
      const text = e instanceof TypeError ? 'I cannot reach the planning server. Check that it is running and try again.' : (e as Error).message;
      setMessages(m => [...m, {id: counter.current++, from: 'planner', text, error: true, time: clockNow()}]);
    } finally { if (!controller.signal.aborted && version === generation.current) setBusy(false); }
  }

  const last = messages[messages.length - 1];
  const started = messages.some(m => m.from === 'manager');
  const role = data?.roles[data.roles.length - 1] ?? 'staff';
  const week = data?.plan_start ? new Date(data.plan_start + 'T12:00').toLocaleDateString('en-US', {month:'long', day:'numeric'}) : '';
  const starters:[string, string[]][] = operationalRunId ? [
    ['Selected operational plan', ['Show the cost and modeled waiting time', 'What if I reduce checkout staffing to one?', 'Show the cheapest feasible alternative']],
  ] : [
    ['Who you need', [`How many ${role}s do I need next week?`, 'What will Saturday look like?', 'When is the busiest time next week?']],
    ['Shifts and cost', ["Show me Monday's schedule", 'How much will next week cost?', 'How were bookings last month?']],
    ['Risks and what-ifs', ['Where are the gaps next week?', 'What if bookings go up 20%?', 'Compare a typical week with a busy one']],
  ];
  const until = data?.history_end ? new Date(data.history_end + 'T12:00').toLocaleDateString('en-US', {month:'short', day:'numeric'}) : '';
  const badge = <span className={ai ? 'chat-ai on' : 'chat-ai'} title={ai ? 'An AI model reads your question; every number comes from the planner.' : 'Common questions work. Connect an AI model to ask anything.'}>{aiLabel(ai)}</span>;
  const own = !datasetId && !operationalRunId && <button className="link" onClick={onUseOwnData}>Use my own bookings</button>;
  const sourceLine = data && <p className="chat-source">
    Answers use {data.label}{!operationalRunId && <>, with bookings up to <span className="nowrap">{until}</span></>}. {badge} {own}
  </p>;
  return <section className={started ? 'chat-window started' : 'chat-window'} aria-label="Ask the planner">
    {!started && <div className="chat-empty">
      <h1>{week ? <>What do you need to know about the week of {week}?</> : 'What do you need to know about next week?'}</h1>
      {sourceLine}
      <div className="starters">{starters.map(([group, questions]) => <div key={group} className="starter-group">
        <h2>{group}</h2>
        <ul>{questions.map(q => <li key={q}><button className="starter" disabled={busy} onClick={() => send(q)}>{q}</button></li>)}</ul>
      </div>)}</div>
    </div>}
    {started && <div className="chat-head"><h1>Ask the planner</h1><p className="chat-source">{operationalRunId ? 'Selected operational plan' : <>{datasetId ? (datasetName || 'Your bookings') : 'Sample data'}, up to <span className="nowrap">{until}</span></>}</p>{badge}{own}</div>}
    <div className="chat-log" ref={log} aria-live="polite" hidden={!messages.length && !busy}>
      {messages.map(m => <div key={m.id} className={`chat-msg ${m.from}${m.error ? ' failed' : ''}`}>
        <div className="chat-meta"><span className="visually-hidden">{m.from === 'manager' ? 'You asked' : 'Planner replied'} at </span>{m.time}{m.engine === 'rules' && ai ? ', answered with built-in rules' : ''}</div>
        <div className="chat-bubble">
          {m.from === 'manager' ? <p>{m.text}</p> : paragraphs(m.text).map((p, i) => <React.Fragment key={i}>{p.lead && <p><Rich text={p.lead}/></p>}{p.items.length > 0 && <ul>{p.items.map((item, j) => <li key={j}><Rich text={item}/></li>)}</ul>}</React.Fragment>)}
          {m.blocks?.map((b, i) => <BlockView key={i} block={b}/>)}
          {m.source_evidence?.fingerprint && <details className="chat-note"><summary>Source evidence</summary><p>{m.source_evidence.kind} · {m.source_evidence.fingerprint}</p></details>}
          {m.run_id && <details className="chat-note"><summary>Planning run {m.run_id}</summary>
            {m.scope?.start != null && <p>{String(m.scope.start)} through {String(m.scope.end)}, {String(m.scope.location || 'all locations')}, {String(m.scope.role || 'all roles')}.</p>}
            {!!Object.keys(m.assumptions || {}).length && <p>Assumptions: {Object.entries(m.assumptions!).map(([key,v]) => `${key.replace(/_/g,' ')} = ${typeof v === 'object' ? JSON.stringify(v) : v}`).join(', ')}</p>}
            {!!m.facts?.length && <Table block={{type:'table', title:'Verified plan metrics', columns:['Metric','Value','Unit','Run'],
              rows:m.facts.map(f => [f.metric.replace(/_/g,' '), f.value, f.unit, f.run_id])}}/>}
          </details>}
          {m.run_id && !operationalRunId && onOpenRun && <button className="link" onClick={() => onOpenRun(m.run_id!)}>Open planning result</button>}
          {m.download && <a className="button chat-download" href={m.download}>Download this schedule (Excel)</a>}
        </div>
      </div>)}
      {busy && <div className="chat-msg planner pending"><div className="chat-bubble chat-typing"><span className="chat-pen" aria-hidden="true"/>Running the forecast and the schedule</div></div>}
    </div>
    {started && last?.from === 'planner' && !!last.suggestions?.length && !busy && <div className="chat-suggestions" aria-label="Suggested questions">
      <span>Try next</span>{last.suggestions.map(s => <button key={s} className="starter" onClick={() => send(s)}>{s}</button>)}</div>}
    <form className="chat-input" onSubmit={e => { e.preventDefault(); send(input); }}>
      <label className="visually-hidden" htmlFor="chat-question">Your question</label>
      <input id="chat-question" value={input} onChange={e => setInput(e.target.value)} placeholder={started ? 'Ask a follow-up, or anything else' : 'Or ask in your own words'} autoComplete="off" maxLength={1000}/>
      <button type="submit" className="primary" disabled={busy || !input.trim()}>Ask</button>
    </form>
  </section>;
}
