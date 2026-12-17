// 화면(웹)이 쓰는 파일 기능. 저장 창과 탐색기 열기는 메인 프로세스가 한다.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('caretraceShell', {
  /** 저장 창을 띄워 파일을 쓴다. 저장한 경로, 취소하면 null */
  saveFile: (bytes, name) => ipcRenderer.invoke('caretrace:save-file', bytes, name),
  /** 탐색기(Finder)에서 그 파일을 고른 채로 연다 */
  reveal: (p) => ipcRenderer.invoke('caretrace:reveal', p),
});
