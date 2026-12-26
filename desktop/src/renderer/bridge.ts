import { invoke } from '@tauri-apps/api/core'
import { listen } from '@tauri-apps/api/event'
import type { DesktopBridge, DesktopState, DesktopUpdateState } from '../shared/protocol'

/** Tauri 命令与事件桥接，保持与旧桌面桥接相同的前端接口。 */
export const desktopBridge: DesktopBridge = {
  state: () => invoke<DesktopState>('device_state'),
  pair: (server, code, name) => invoke<void>('device_pair', { server, code, name }),
  policy: change => invoke<void>('device_policy', { input: change }),
  addRoot: () => invoke<void>('device_add_root'),
  removeRoot: root => invoke<void>('device_remove_root', { root }),
  decide: (taskId, approve) => invoke<void>('device_decide', { id: taskId, approve }),
  cancel: taskId => invoke<void>('device_cancel', { id: taskId }),
  unpair: () => invoke<void>('device_unpair'),
  updateState: () => invoke<DesktopUpdateState>('device_update_state'),
  checkUpdate: () => invoke<void>('device_check_update'),
  downloadUpdate: () => invoke<void>('device_download_update'),
  installUpdate: () => invoke<void>('device_install_update'),
  subscribeUpdate: listener => {
    let unlisten: (() => void) | undefined
    let active = true
    void listen<DesktopUpdateState>('device:update-changed', event => listener(event.payload)).then(stop => {
      if (active) unlisten = stop
      else stop()
    })
    return () => { active = false; unlisten?.() }
  },
  subscribe: listener => {
    let unlisten: (() => void) | undefined
    let active = true
    void listen<DesktopState>('device:changed', event => listener(event.payload)).then(stop => {
      if (active) unlisten = stop
      else stop()
    })
    return () => { active = false; unlisten?.() }
  },
}
