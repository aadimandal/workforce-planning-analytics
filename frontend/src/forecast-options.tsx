import React from 'react';

export type ModelInfo = {
  id:string; label:string; description:string; eligible:boolean|null; reason:string|null; default_enabled:boolean;
  parameters:Record<string,{label:string; default:number; minimum:number; maximum:number}>;
};
export type ModelSelection = {models:string[]; model_parameters?:Record<string, Record<string,number>>};

export function ForecastOptions<T extends ModelSelection>({catalog, settings, onChange}:{
  catalog:ModelInfo[]; settings:T; onChange:(settings:T)=>void;
}) {
  return <>{catalog.map(model=>{
    const selected = settings.models.includes(model.id);
    const options = settings.model_parameters ?? {};
    return <div key={model.id}>
      <label><input type="checkbox" checked={selected} disabled={!selected && model.eligible===false}
        onChange={e=>onChange({...settings,models:e.target.checked ? [...settings.models,model.id] :
          settings.models.filter(id=>id!==model.id)})}/>{model.label}</label>
      {model.reason && <p>{model.reason}</p>}
      {selected && model.description && <p>{model.description}</p>}
      {selected && Object.entries(model.parameters).map(([key,spec])=>
        <label key={key}>{spec.label}<input type="number" step="any" min={spec.minimum} max={spec.maximum}
          value={options[model.id]?.[key] ?? spec.default} onChange={e=>{
            const next = {...options[model.id]};
            if(e.target.value==='') delete next[key];
            else next[key]=Number(e.target.value);
            onChange({...settings,model_parameters:{...options,[model.id]:next}});
          }}/></label>)}
    </div>;
  })}</>;
}
