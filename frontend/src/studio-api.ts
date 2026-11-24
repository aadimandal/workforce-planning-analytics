export const base = import.meta.env.VITE_API_BASE ?? '';
export class ApiError extends Error {
  constructor(public status:number, message:string) {super(message)}
}
export async function api<T>(path:string, init?:RequestInit):Promise<T> {
  const response = await fetch(base + path, {credentials:'include',...init});
  const body = response.status === 204 ? null : await response.json().catch(()=>null);
  if (!response.ok) {
    const detail = body?.detail;
    const message = typeof detail === 'string' ? detail : typeof detail?.message === 'string' ? detail.message : 'Request failed ('+response.status+')';
    throw new ApiError(response.status, message);
  }
  return body;
}
export function json(data:unknown, method='POST'):RequestInit {
  return {method, headers:{'Content-Type':'application/json'},body:JSON.stringify(data)};
}
export type Workspace = {id:string;name:string};
export type Thread = {id:string;title:string;updated_at:string;archived:boolean};
export const threadPath = (workspace:string,id='')=>'/api/chat/conversations'+(id?'/'+encodeURIComponent(id):'')+'?workspace_id='+encodeURIComponent(workspace);
