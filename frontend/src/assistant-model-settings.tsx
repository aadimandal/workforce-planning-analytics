import {useEffect,useState} from 'react';
import {api} from './studio-api';

type LocalProvider = {mode:'rules'}|{mode:'ollama';model:string};
export type LocalChoice = LocalProvider|undefined;
export type ProviderChoice = LocalProvider|{mode:'gemini';fallback?:LocalProvider};

type Availability = 'available'|'unavailable'|'disabled';
type ModelCatalog = {
  ollama:{status:Availability;models:string[];default_model?:string};
  gemini:{status:Availability;model?:string};
  default_mode:'rules'|'ollama';
};
type Props = {local:LocalChoice;setLocal:(choice:LocalChoice)=>void;external:boolean;setExternal:(allowed:boolean)=>void};

const prefKey = 'workforce.assistantModel';
const modelPrefix = 'ollama:';

export function storedLocalChoice():LocalChoice {
  const value=localStorage.getItem(prefKey);
  if(value==='rules')return {mode:'rules'};
  if(value?.startsWith(modelPrefix)&&value.length>modelPrefix.length)return {mode:'ollama',model:value.slice(modelPrefix.length)};
}

function localValue(choice:LocalChoice):string {
  if(choice?.mode==='ollama')return modelPrefix+choice.model;
  return choice?.mode??'automatic';
}

export function saveLocalChoice(choice:LocalChoice) {
  localStorage.setItem(prefKey,localValue(choice));
}

export function AssistantModelSettings({local,setLocal,external,setExternal}:Props) {
  const [catalog,setCatalog]=useState<ModelCatalog|null>(null);
  const [loading,setLoading]=useState(true);
  const [failure,setFailure]=useState(false);
  const [revision,setRevision]=useState(0);
  useEffect(()=>{
    const request=new AbortController();
    setLoading(true);setFailure(false);
    api<ModelCatalog>('/api/chat/providers',{signal:request.signal})
      .then(result=>{if(!request.signal.aborted)setCatalog(result)})
      .catch(()=>{if(!request.signal.aborted){setCatalog(null);setFailure(true)}})
      .finally(()=>{if(!request.signal.aborted)setLoading(false)});
    return ()=>request.abort();
  },[revision]);
  const models=catalog?.ollama.models??[];
  const unavailableModel=local?.mode==='ollama'&&!models.includes(local.model)?local.model:null;
  const canUseGemini=catalog?.gemini.status==='available';
  const defaultModel=catalog?.default_mode==='ollama'&&catalog.ollama.status==='available'?catalog.ollama.default_model:null;
  let localStatus='';
  if(catalog?.ollama.status==='disabled')localStatus='Local model inference is disabled on this server.';
  else if(catalog?.ollama.status==='unavailable')localStatus='Ollama is unavailable. The built-in planner can still help.';
  else if(catalog?.ollama.status==='available'&&!models.length)localStatus='Ollama has no installed models. The built-in planner is available.';

  return <section className="assistant-model-settings" aria-labelledby="assistant-model-settings-title">
    <h3 id="assistant-model-settings-title">Assistant model</h3>
    <label>Local processing
      <select value={localValue(local)} onChange={event=>{
        const value=event.target.value;
        setLocal(value.startsWith(modelPrefix)?{mode:'ollama',model:value.slice(modelPrefix.length)}:
          value==='rules'?{mode:'rules'}:undefined);
      }}>
        <option value="automatic">{defaultModel?`Automatic · ${defaultModel}`:'Automatic local'}</option>
        <option value="rules">Built-in planner</option>
        {models.map(model=><option key={model} value={modelPrefix+model}>{model}</option>)}
        {unavailableModel&&<option value={modelPrefix+unavailableModel} disabled>{unavailableModel} (unavailable)</option>}
      </select>
    </label>
    {loading&&<p role="status">Checking model availability…</p>}
    {failure&&<p role="status">Could not check model availability. The built-in planner is available.</p>}
    {localStatus&&<p role="status">{localStatus}</p>}
    {!loading&&unavailableModel&&catalog?.ollama.status==='available'&&<p role="status">The saved model is no longer installed.</p>}
    <label className="check"><input type="checkbox" checked={external} disabled={!canUseGemini&&!external}
      onChange={event=>setExternal(event.target.checked)}/>Try free Gemini for sample questions</label>
    {canUseGemini?<><p>Google can process eligible questions about the built-in synthetic sample. Workspace data, uploaded files and conversation history stay local.</p>
      <p>Try “What demand do you expect next week?” Your local choice applies if Gemini cannot help.</p></>:
      !loading&&<p>{catalog?.gemini.status==='disabled'
        ?'Free Gemini requires a verified free-tier project configured on the server.'
        :'Free Gemini is currently unavailable.'}</p>}
    <button type="button" className="text-btn" disabled={loading} onClick={()=>setRevision(value=>value+1)}>Refresh availability</button>
  </section>;
}
