// Chat types and pure helpers (no React) so they can be unit tested.
import type {AdaptiveAction} from './adaptive-panel';
import type {AvailabilityAction} from './availability-review';
import type {GuidedStart} from './guided-studio';
export type BarsBlock = {type:'bars'; title:string; labels:string[]; series:{name:string; values:number[]}[]; unit?:string};
export type TableBlock = {type:'table'; title:string; columns:string[]; rows:(string|number)[][]};
export type TimelineBlock = {type:'timeline'; title:string; items:{label:string; start:string; end:string; group:string}[]};
export type NoteBlock = {type:'note'; text:string};
export type Block = BarsBlock | TableBlock | TimelineBlock | NoteBlock;
export type DataInfo = {label:string; history_end:string; plan_start:string; plan_start_label:string; locations:string[]; roles:string[]};
export type RunFact = {run_id:string; metric:string; value:number; unit:string; scope:Record<string,unknown>; comparison?:string};
export type Provenance = {source_evidence?:{kind?:string;fingerprint?:string}; run_id?:string|null; facts?:RunFact[]; scope?:Record<string,unknown>; assumptions?:Record<string,unknown>};
export type ChatAction = AdaptiveAction | AvailabilityAction | {mode:'workforce';schedule_id?:string};
export type MaterialIntegrity = {operation:string; semantic:string; ready:boolean; operational?:Record<string,unknown>|null;
  requirements:{field:string;source_statement:string;source_span:[number,number];value:unknown;units:string;validation_status:string}[]};
export type ChatReply = Provenance & {conversation_id:string; action?:ChatAction;
  material_integrity?:MaterialIntegrity;
  guided_start?:GuidedStart;
  requirement_ledger?:{active_formulation_id:string|null};
  workflow?:{operation:string;label:string;status:'completed'|'blocked'|'failed'|'skipped';run_id?:string|null}[];
  reply:string; blocks:Block[]; suggestions:string[]; download_url:string|null; data:DataInfo; understood:string[];
  engine:'ai'|'rules'; ai:AiInfo; model_status?:ModelStatus};
export type Message = Provenance & {id:number; from:'manager'|'planner'; text:string; blocks?:Block[]; suggestions?:string[]; download?:string|null; error?:boolean; time:string; engine?:'ai'|'rules'; ai?:AiInfo; model_status?:ModelStatus};

/** Round a maximum up to a tidy axis value (1, 2, 2.5, 5 × 10^n). */
export function niceMax(value:number):number {
  if (!(value > 0)) return 1;
  const power = 10 ** Math.floor(Math.log10(value));
  for (const step of [1, 2, 2.5, 5, 10]) if (step * power >= value) return step * power;
  return 10 * power;
}

export function formatValue(value:number, unit = ''):string {
  const text = Math.abs(value) >= 1000 ? Math.round(value).toLocaleString('en-US') : Number.isInteger(value) ? String(value) : value.toFixed(1);
  return unit === '$' ? '$' + text : text + (unit && unit !== '$' ? unit : '');
}

/** Hours of the day covered by a set of shifts, padded to whole hours. */
export function timelineRange(items:{start:string; end:string}[]):[number, number] {
  if (!items.length) return [0, 24];
  const hours = (iso:string) => { const d = new Date(iso); return d.getHours() + d.getMinutes() / 60; };
  const lo = Math.floor(Math.min(...items.map(i => hours(i.start))));
  const hi = Math.ceil(Math.max(...items.map(i => hours(i.end) || 24)));
  return [lo, Math.max(hi, lo + 1)];
}

export function hourLabel(hour:number):string {
  const h = ((hour % 24) + 24) % 24;
  return h === 0 ? '12a' : h < 12 ? `${h}a` : h === 12 ? '12p' : `${h - 12}p`;
}

const BULLET = /^\s*(?:[•\-*]|\d+[.)])\s+/;

/** Split reply text (plain or light markdown from an AI model) into paragraphs with optional bullet lists. */
export function paragraphs(text:string):{lead:string; items:string[]}[] {
  return text.replace(/^#+\s*/gm, '').split(/\n{2,}/).map(chunk => {
    const lines = chunk.split('\n').map(l => l.trimEnd()).filter(Boolean);
    const first = lines.findIndex(l => BULLET.test(l));
    if (first < 0) return {lead: lines.join(' '), items: []};
    const items:string[] = [];
    for (const line of lines.slice(first)) {
      if (BULLET.test(line)) items.push(line.replace(BULLET, ''));
      else items[items.length - 1] += ' ' + line.trim();   // wrapped continuation of the previous bullet
    }
    return {lead: lines.slice(0, first).join(' '), items};
  }).filter(p => p.lead || p.items.length);
}

/** Split **bold** spans so they can be rendered without HTML injection. */
export function emphasis(text:string):{text:string; bold:boolean}[] {
  return text.split(/(\*\*[^*]+\*\*)/).filter(Boolean).map(part =>
    part.startsWith('**') && part.endsWith('**') ? {text: part.slice(2, -2), bold: true} : {text: part, bold: false});
}

export type AiInfo = {provider:string; model:string; local:boolean} | null;
export type ModelStatus = 'quota_exhausted'|'unauthorized'|'unavailable'|'malformed'|'ineligible'|'disabled'|'unsupported';
export function aiLabel(ai:AiInfo):string {
  if (!ai) return 'Built-in question rules (no AI model connected)';
  if (ai.provider === 'anthropic') return `AI: Claude (${ai.model})`;
  return `AI: ${ai.local ? 'local model' : 'online model'} ${ai.model}`;
}

export function modelOrigin(ai:AiInfo):string {
  if(!ai)return 'Built-in planner';
  return `${ai.local?'Local':'External'} · ${ai.model}`;
}

export function modelWarning(status:ModelStatus|undefined):string|undefined {
  if(!status)return;
  return {
    quota_exhausted:'The model reached its free quota. Planning can continue locally.',
    unauthorized:'The model connection could not be authorized. Check the server configuration.',
    unavailable:'The selected model is unavailable. Planning can continue locally.',
    malformed:'The selected model returned an invalid proposal.',
    ineligible:'This request stays local under the external processing policy.',
    disabled:'The selected model is disabled on this server.',
    unsupported:'The selected model proposed an unsupported action.',
  }[status];
}

export function clockNow():string {
  return new Date().toLocaleTimeString('en-US', {hour:'numeric', minute:'2-digit'});
}
