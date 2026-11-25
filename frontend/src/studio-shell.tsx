import React, {useEffect,useRef,useState} from 'react';
import {api,json,threadPath,type Thread,type Workspace} from './studio-api';
import {Icon,Mark,type IconName} from './studio-icons';

export const pages:Record<string,{label:string;icon:IconName}> = {
  'Ask the planner':{label:'Assistant',icon:'chat'},
  'Dashboard':{label:'Workspace overview',icon:'home'}, 'Import data':{label:'Data library',icon:'data'},
  'Business configuration':{label:'Team & rules',icon:'building'}, 'Demand & risk':{label:'Forecast settings',icon:'bars'},
  'Generate plan':{label:'Generate plan',icon:'calendar'}, 'Results':{label:'Saved plans',icon:'plans'},
  'Results & Analysis':{label:'Results explorer',icon:'diagram'},'Planning guide':{label:'Planning guide',icon:'guide'},
  'Employee rosters':{label:'Employee rosters',icon:'building'}
};
export function Dialog({title,close,children}:{title:string;close:()=>void;children:React.ReactNode}) {
  const ref=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const dialog=ref.current!; dialog.showModal(); return ()=>dialog.close()},[]);
  return <dialog ref={ref} className="studio-dialog" aria-label={title} onCancel={e=>{e.preventDefault();close()}}
    onClick={e=>{if(e.target===ref.current)close()}}>
    <div className="dialog-inner"><header><h2>{title}</h2><button type="button" className="icon-btn" aria-label="Close dialog" onClick={close}><Icon name="close"/></button></header>{children}</div>
  </dialog>;
}
type Props = {
  workspace:Workspace; workspaces:Workspace[]; onSelect:(id:string)=>void; onWorkspaceAction:(action:'create'|'rename'|'delete',name?:string)=>Promise<void>;
  page:string; setPage:(page:string)=>void; source:string; onThread:(id:string|null)=>void; activeThread:string|null;
  historyVersion:number; locked:boolean; modelSettings:React.ReactNode; children:React.ReactNode;
};
export function StudioShell({workspace,workspaces,onSelect,onWorkspaceAction,page,setPage,source,onThread,activeThread,historyVersion,locked,modelSettings,children}:Props) {
  const [collapsed,setCollapsed]=useState(()=>localStorage.getItem('workforce.sidebar')==='closed');
  const [drawer,setDrawer]=useState(false),[modal,setModal]=useState<''|'search'|'settings'|'create'|'manage'>('');
  const [recent,setRecent]=useState<Thread[]>([]),[found,setFound]=useState<Thread[]>([]),[query,setQuery]=useState(''),[archived,setArchived]=useState(false);
  const [edit,setEdit]=useState<Thread|null>(null),[name,setName]=useState(''),[deleting,setDeleting]=useState(false),[working,setWorking]=useState(false);
  const [error,setError]=useState(''),[refresh,setRefresh]=useState(0),[historyError,setHistoryError]=useState('');
  const [theme,setTheme]=useState(()=>localStorage.getItem('workforce.theme')||'system');
  const menuToggle=useRef<HTMLButtonElement>(null),side=useRef<HTMLElement>(null);
  useEffect(()=>{
    const media=window.matchMedia('(prefers-color-scheme: dark)');
    const apply=()=>{document.documentElement.dataset.theme=theme==='system'?(media.matches?'dark':'light'):theme};
    apply(); localStorage.setItem('workforce.theme',theme); media.addEventListener('change',apply);
    return ()=>media.removeEventListener('change',apply);
  },[theme]);
  useEffect(()=>{
    const controller=new AbortController();
    api<{conversations:Thread[]}>(threadPath(workspace.id)+'&archived=false',{signal:controller.signal})
      .then(x=>{setRecent(x.conversations);setHistoryError('')}).catch(e=>{if(!controller.signal.aborted)setHistoryError(e.message)});
    return ()=>controller.abort();
  },[workspace.id,historyVersion,refresh]);
  useEffect(()=>{
    if(modal!=='search')return;
    const controller=new AbortController();
    setFound([]);
    const timer=window.setTimeout(()=>{
      api<{conversations:Thread[]}>(threadPath(workspace.id)+'&archived='+archived+'&q='+encodeURIComponent(query),{signal:controller.signal})
        .then(x=>{setFound(x.conversations);setError('')}).catch(e=>{if(!controller.signal.aborted)setError(e.message)});
    },120);
    return ()=>{controller.abort();clearTimeout(timer)};
  },[modal,query,archived,workspace.id,refresh]);
  useEffect(()=>{
    const listener=(e:KeyboardEvent)=>{
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();setError('');setModal('search')}
      if(e.key==='Escape'&&drawer){setDrawer(false);requestAnimationFrame(()=>menuToggle.current?.focus())}
    };
    document.addEventListener('keydown',listener);return ()=>document.removeEventListener('keydown',listener);
  },[drawer]);
  useEffect(()=>{
    if(!drawer)return;
    const panel=side.current!;
    panel.querySelector<HTMLButtonElement>('button')?.focus();
    function trap(e:KeyboardEvent){
      if(e.key!=='Tab')return;
      const items=Array.from(panel.querySelectorAll<HTMLElement>('button:not([disabled]),select:not([disabled])')).filter(el=>el.offsetParent!==null);
      const first=items[0],last=items.at(-1);
      if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus()}
      else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus()}
    }
    function resize(){if(!window.matchMedia('(max-width: 760px)').matches)setDrawer(false)}
    panel.addEventListener('keydown',trap);window.addEventListener('resize',resize);
    return ()=>{panel.removeEventListener('keydown',trap);window.removeEventListener('resize',resize)};
  },[drawer]);
  const narrow=()=>window.matchMedia('(max-width: 760px)').matches;
  function toggle(){
    if(narrow())setDrawer(!drawer);
    else{setCollapsed(!collapsed);localStorage.setItem('workforce.sidebar',collapsed?'open':'closed')}
  }
  function selectPage(next:string){setDrawer(false);setPage(next)}
  function close(){if(!working){setModal('');setDeleting(false);setEdit(null);setError('')}}
  function show(next:typeof modal){setDrawer(false);setError('');setDeleting(false);setModal(next)}
  function selectThread(id:string|null){close();setDrawer(false);onThread(id)}
  function manage(item:Thread){show('manage');setEdit(item);setName(item.title)}
  async function action(work:()=>Promise<void>){
    if(working)return;
    setWorking(true);setError('');
    try{await work();setRefresh(n=>n+1);setModal('');setEdit(null);setDeleting(false)}catch(e){setError((e as Error).message)}
    finally{setWorking(false)}
  }
  function mutateThread(fields:Partial<Thread>|'delete'){
    if(!edit)return;
    void action(async()=>{
      if(fields==='delete'){await api(threadPath(workspace.id,edit.id),{method:'DELETE'})}
      else await api('/api/chat/conversations/'+edit.id,json({workspace_id:workspace.id,...fields},'PATCH'));
      if(activeThread===edit.id && (fields==='delete'||fields.archived))onThread(null);
    });
  }
  function nav(name:string){const item=pages[name];return <button key={name} type="button" className="side-link" aria-label={name} aria-current={page===name?'page':undefined} disabled={locked&&name==='Business configuration'} onClick={()=>selectPage(name)}><Icon name={item.icon}/>{item.label}</button>}
  const current = recent.find(t=>t.id===activeThread)?.title;
  return <div className={'studio'+(collapsed?' side-collapsed':'')+(drawer?' drawer-open':'')}>
    <a className="skip" href="#workspace-content">Skip to workspace</a>
    {drawer&&<button className="drawer-backdrop" tabIndex={-1} aria-label="Close navigation" onClick={()=>{setDrawer(false);requestAnimationFrame(()=>menuToggle.current?.focus())}}/>}
    <aside ref={side} className="studio-side" aria-label="Workspace sidebar">
      <div className="side-brand"><Mark/><span>Workforce <b>AI</b></span><button className="icon-btn" aria-label="Collapse sidebar" onClick={toggle}><Icon name="panel" size={17}/></button></div>
      <div className="space-picker"><span className="space-icon"><Icon name="layers" size={17}/></span><div><small>Workspace</small><strong>{workspace.name}</strong></div><Icon name="chevrons" size={14}/>
        <select aria-label="Business workspace" value={workspace.id} disabled={locked} onChange={e=>{if(e.target.value==='+'){setName('');show('create')}else {setDrawer(false);onSelect(e.target.value)}}}>
          {workspaces.map(w=><option key={w.id} value={w.id}>{w.name}</option>)}<option value="+">Create workspace…</option>
        </select></div>
      <nav aria-label="Main navigation" className="side-navigation">
        <button className="new-thread" onClick={()=>selectThread(null)}><Icon name="compose"/>New conversation</button>
        <button className="side-link search-link" onClick={()=>show('search')}><Icon name="search"/>Search conversations<kbd>⌘ K</kbd></button>
        <div className="side-caption">Workspace</div>
        {nav('Ask the planner')}{nav('Results')}{nav('Import data')}{nav('Employee rosters')}
        <div className="side-caption">Planning tools</div>
        {['Dashboard','Business configuration','Demand & risk','Generate plan','Results & Analysis'].map(nav)}
        <div className="side-caption recent-caption">Recent conversations</div>
        {historyError?<button className="side-link" onClick={()=>setRefresh(n=>n+1)}>Retry history</button>:recent.length?recent.slice(0,8).map(t=><div className={'thread-row'+(t.id===activeThread?' selected':'')} key={t.id}>
          <button aria-label={'Open '+t.title} title={t.title} onClick={()=>selectThread(t.id)}>{t.title}</button><button className="icon-btn" aria-label={'Manage '+t.title} onClick={()=>manage(t)}><Icon name="more" size={15}/></button>
        </div>):<p className="empty-history">Your conversations appear here.</p>}
      </nav>
      <nav className="side-foot" aria-label="Workspace preferences">{nav('Planning guide')}<button className="side-link" onClick={()=>{setName(workspace.name);show('settings')}}><Icon name="settings"/>Settings</button></nav>
    </aside>
    <main inert={drawer} className="studio-main" id="workspace-content" tabIndex={-1}>
      <header className="studio-top"><button ref={menuToggle} className="icon-btn sidebar-opener" aria-label="Open sidebar" aria-expanded={drawer||(!collapsed&&!narrow())} onClick={toggle}><Icon name="panel"/></button>
        <div className="crumb"><Icon name={pages[page]?.icon||'chat'} size={16}/><span>{pages[page]?.label??page}</span>{page==='Ask the planner'&&<><i>/</i><strong>{current||'New conversation'}</strong></>}</div>
        <button className="source-pill" title="Review workspace data" onClick={()=>selectPage('Import data')}><span/>{source}</button></header>
      {children}
    </main>
    {modal&&<Dialog title={modal==='search'?'Search conversations':modal==='settings'?'Workspace settings':modal==='create'?'Create a workspace':'Manage conversation'} close={close}>
      {modal==='search'&&<><label>Search this workspace<input autoFocus type="search" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search titles and messages"/></label>
        <label className="check"><input type="checkbox" checked={archived} onChange={e=>setArchived(e.target.checked)}/>Archived conversations</label>
        <div className="search-results">{found.map(t=><div className="thread-row" key={t.id}><button onClick={()=>selectThread(t.id)}><Icon name="chat" size={15}/>{t.title}</button><button className="icon-btn" aria-label={'Manage '+t.title} onClick={()=>manage(t)}><Icon name="more"/></button></div>)}
        {!found.length&&<p className="muted">No matching conversations.</p>}</div></>}
      {modal==='settings'&&<><label>Appearance<select value={theme} onChange={e=>setTheme(e.target.value)}><option value="system">Follow device</option><option value="light">Light</option><option value="dark">Dark</option></select></label>
        <form onSubmit={e=>{e.preventDefault();void action(()=>onWorkspaceAction('rename',name.trim()))}}><label>Workspace name<input required maxLength={100} value={name} onChange={e=>setName(e.target.value)}/></label><button disabled={working||!name.trim()} type="submit">Save name</button></form>
        {modelSettings}
        <div className="dialog-actions"><button onClick={()=>{setName('');show('create')}}><Icon name="plus" size={15}/>Create workspace</button><button className="danger" onClick={()=>setDeleting(true)}>Delete workspace</button></div>
        {deleting&&<div className="delete-review"><p>Delete {workspace.name} and its saved conversations, datasets and plans?</p><button disabled={working} onClick={()=>void action(()=>onWorkspaceAction('delete'))}>Confirm workspace deletion</button></div>}</>}
      {modal==='create'&&<form onSubmit={e=>{e.preventDefault();void action(()=>onWorkspaceAction('create',name.trim()))}}><label>Workspace name<input autoFocus required maxLength={100} value={name} onChange={e=>setName(e.target.value)} placeholder="Business or team name"/></label><button className="primary" disabled={working||!name.trim()}>Create workspace</button></form>}
      {modal==='manage'&&edit&&<><form onSubmit={e=>{e.preventDefault();mutateThread({title:name.trim()})}}><label>Conversation title<input autoFocus required maxLength={80} value={name} onChange={e=>setName(e.target.value)}/></label><button className="primary" disabled={working||!name.trim()}>Save title</button></form>
        <div className="dialog-actions"><button disabled={working} onClick={()=>mutateThread({archived:!edit.archived})}>{edit.archived?'Restore':'Archive'} conversation</button><button disabled={working} className="danger" onClick={()=>setDeleting(true)}>Delete conversation</button></div>
        {deleting&&<div className="delete-review"><p>Permanently delete this conversation?</p><button disabled={working} onClick={()=>mutateThread('delete')}>Confirm conversation deletion</button></div>}</>}
      {error&&<p role="alert" className="error">{error}</p>}
    </Dialog>}
  </div>;
}
