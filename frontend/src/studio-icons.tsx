import React from 'react';

const paths = {
  chat: 'M20 11a7 7 0 0 1-7 7H8l-4 3v-5a8 8 0 1 1 16-5Z',
  compose: 'M13 5H6a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-7 M10 14l1-4L18 3l3 3-7 7-4 1Z',
  search: 'M16 16l5 5 M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0Z',
  library: 'M3 5h5v15H3z M11 5h4v15h-4z M17 6l3-1 3 14-3 1z',
  sliders: 'M4 7h8m4 0h4M4 17h3m4 0h9 M16 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0ZM11 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
  guide: 'M3 5c3-1 6-1 9 1 3-2 6-2 9-1v14c-3-1-6-1-9 1-3-2-6-2-9-1V5Zm9 1v14',
  data: 'M4 7c0-5 16-5 16 0s-16 5-16 0Zm0 0v5c0 5 16 5 16 0V7m-16 5v5c0 5 16 5 16 0v-5',
  building: 'M4 21V5h12v16M2 21h20m-6-10h4v10M8 9h1m3 0h1m-5 4h1m3 0h1m-4 8v-4h3v4',
  diagram: 'M6 7v9h12M6 12h9m3-8 3 3-3 3-3-3 3-3ZM8 5H4v4h4z M20 14h-4v4h4z',
  bars: 'M3 20h18M6 16v-5m5 5V7m5 9v-3m4 3V4',
  calendar: 'M4 6h16v15H4z M8 3v6m8-6v6M4 11h16m-12 4h2m3 0h3',
  home: 'm3 11 9-8 9 8m-2-1v10h-5v-6h-4v6H5V10',
  plans: 'M5 5h5l2 2h7a2 2 0 0 1 2 2v10H3V7a2 2 0 0 1 2-2Z',
  panel: 'M3 5h18v14H3z M9 5v14',
  attach: 'm8 13 7-7a2.3 2.3 0 0 1 3.2 3.2L9 18.4a4.1 4.1 0 0 1-5.8-5.8L13 2.8',
  down: 'm7 10 5 5 5-5', next: 'm9 5 7 7-7 7', arrow: 'M5 12h14m-6-6 6 6-6 6', up: 'M12 19V5m-6 6 6-6 6 6',
  more: 'M5 12h.1m6.9 0h.1m6.9 0h.1', close: 'm6 6 12 12m0-12L6 18', plus:'M12 5v14M5 12h14',
  check:'m4 12 5 5L20 6', file:'M5 3h9l5 5v13H5z M14 3v6h5M8 13h8m-8 4h5',
  layers: 'm12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5m-18 4 9 5 9-5',
  copy: 'M8 8h12v13H8z M5 17H3V3h12v2', sun: 'M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Zm-3-9v2m0 14v2M3 12h2m14 0h2M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2',
  moon: 'M20 15a8.5 8.5 0 0 1-11-11 9 9 0 1 0 11 11Z', settings: 'M12 3l2 2 3-.1 1 3 2 2-.8 3 .3 3-3 1.5-1.5 2.5-3-.5-3 1-2-2.5-3-.5v-3l-2-2 1.5-2.5V7l3-1 2-2.5 2.5.5ZM15.2 11.8a3.2 3.2 0 1 1-6.4 0 3.2 3.2 0 1 1 6.4 0Z',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v6l4 2', chevrons:'m8 9 4-4 4 4m-8 6 4 4 4-4',
  dots: 'M4 8h16M4 16h16', keyboard:'M2 6h20v12H2z M5 10h1m2 0h1m2 0h1m2 0h1m2 0h1m-10 4h8',
} as const;
export type IconName = keyof typeof paths;
export function Icon({name,size=18}:{name:IconName;size?:number}) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={name==='more'?3.8:1.65} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]}/></svg>;
}
// A woven W: parallel bands connect demand, capacity and the schedule.
export function Mark({large=false}:{large?:boolean}) {
  return <svg className={large?'weave-mark large':'weave-mark'} viewBox="0 0 64 46" fill="none" aria-hidden="true">
    {[0,1,2,3,4].map(i=><path key={i} d={'M'+(2+i*2.4)+' '+(13-i*2.3)+' C'+(8+i)+' '+(13-i*2.3)+' '+(14+i)+' '+(40-i*2.5)+' '+(20+i*1.2)+' '+(39-i*2.3)+' S'+(28+i)+' '+(10-i*1.6)+' '+(32+i)+' '+(10-i*1.6)+' S'+(38+i)+' '+(39-i*2.3)+' '+(44+i)+' '+(37-i*2.3)+' S'+(54+i)+' '+(9-i*1.3)+' '+(60+i*.3)+' '+(9-i*1.3)} stroke="currentColor" strokeWidth="2.1" strokeLinecap="round"/> )}
  </svg>;
}
