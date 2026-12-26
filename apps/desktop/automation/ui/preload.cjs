/** 沙箱页只通过此单一 IPC 通道操作记忆；文件选择、删除确认和来源校验均在主进程。 */
const { contextBridge, ipcRenderer } = require('electron')
contextBridge.exposeInMainWorld('memory', { request: command => ipcRenderer.invoke('harness:memory', command) })
