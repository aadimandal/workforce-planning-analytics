export type Arm = 'structured' | 'conversation';
export type Family = 'planning' | 'wage_floor' | 'repair';
type Variant = {
  code:'A'|'B'; site:string; name:string; from:string; wage:number; cap:number; shortCap:number;
  namedCap:number; cancellation:[number,number];
};
export type Task = {family:Family;arm:Arm;variant:Variant;id:string};

const labels = ['planning','wage_floor','repair'] as const;
const variants:Variant[] = [
  {code:'A',site:'studio',name:'Studio East',from:'2026-02-05',wage:18,cap:35000,shortCap:31499,namedCap:36500,cancellation:[1125,875]},
  {code:'B',site:'academy',name:'Training West',from:'2026-04-09',wage:22,cap:41000,shortCap:38499,namedCap:44000,cancellation:[1000,900]},
];
export type {Variant};

export function taskOrder(slot:number):Task[] {
  if (!Number.isInteger(slot) || slot < 1 || slot > 12) throw new Error('Use allocation slot 1 through 12.');
  const index = slot - 1;
  return Array.from({length:6},(_,position)=>{
    const family = labels[(Math.floor(index/4) + position)%3];
    const arm = (index + position)%2 ? 'conversation' : 'structured';
    const variant = variants[(Math.floor(index/2) + Math.floor(position/3))%2];
    return {family,arm,variant,id:family+'-'+variant.code};
  });
}
