export type Transfer = {loaded:number; total?:number};

// ProgressEvent counts multipart request bytes, including the form envelope.
// File.size is displayed separately. Only the server response completes an import.
export function uploadFile<T>(url:string, file:File, onProgress:(value:Transfer)=>void,
                              onTransferred:()=>void):Promise<T> {
  return new Promise((resolve,reject)=>{
    const request = new XMLHttpRequest();
    request.open('POST',url);
    request.responseType = 'json';
    request.withCredentials = true;
    request.timeout = 180_000;
    let lastPercent = -1;
    let lastBytes = -1;
    let transferred = false;
    function finishTransfer(){
      if (!transferred) {
        transferred = true;
        onTransferred();
      }
    }
    request.upload.onprogress = event=>{
      if (transferred) return;
      const total = event.lengthComputable && event.total > 0 ? event.total : undefined;
      if (total && event.loaded >= total) { finishTransfer(); return; }
      const percent = total ? Math.floor(100 * event.loaded / total) : undefined;
      if (percent !== undefined && percent === lastPercent) return;
      if (percent === undefined && lastBytes >= 0 && event.loaded-lastBytes < 65536) return;
      lastPercent = percent ?? -1;
      lastBytes = event.loaded;
      onProgress({loaded:event.loaded,total});
    };
    request.upload.onload = finishTransfer;
    request.onload = ()=>{
      if (request.status >= 200 && request.status < 300 && request.response?.id) {
        resolve(request.response as T);
      } else {
        const detail = request.response?.detail;
        reject(new Error(typeof detail==='string' ? detail :
          'The server could not read this file (HTTP '+request.status+'). Check the file and try again.'));
      }
    };
    request.onerror = ()=>reject(new Error('Connection lost. Check the connection and select the file again.'));
    request.ontimeout = ()=>reject(new Error('The import request timed out. Select the file again to retry.'));
    request.onabort = ()=>reject(new Error('Upload interrupted. Select the file again.'));
    const form = new FormData();
    form.append('file',file);
    request.send(form);
  });
}
