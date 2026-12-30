import { sha256 } from 'js-sha256';

export type OnlineMethods = Map<string, {
  invoke: (input?: unknown) => Promise<unknown>;
  description: string;
  params: unknown[];
}>;

export const onlineReads: ReadonlySet<string> = new Set([
  'listEditorPages', 'switchEditorPage', 'openPcbPreview', 'listEditorCommands',
  'inspectSchematicFilters', 'inspectPcbFilters', 'inspectPcbLayers',
  'bridgeInfo', 'listProjectBoards', 'openProjectBoard', 'inspectBoard', 'inspectSelection',
  'inspectNet', 'inspectRegion', 'inspectNetRules', 'diagnoseConnection', 'locateObject',
  'captureBoard', 'runDrc', 'previewPlacement', 'previewEcoRoute', 'pinReviewSource', 'compareReviewBoard'
]);
const copies = new Set(['applyPlacementCopy', 'applyEcoRouteCopy', 'routePathCopy', 'routePathsCopy']);

export function createOnline(api: EDA, methods: OnlineMethods) {
  let current = '';
  let state = '未连接';
  let serial = 0;
  function close(message = '已断开') {
    const id = current;
    current = '';
    state = message;
    if (id) {
      try { api.sys_WebSocket.close(id); } catch { /* already closed */ }
    }
  }

  function connect(code: string, write = false) {
    const parts = /^(\d{4,5}):([a-f0-9]{32})$/.exec(code.trim());
    if (!parts || Number(parts[1]) > 65535 || Number(parts[1]) < 1024) throw Error('配对码格式错误');
    close();
    const [, port, key] = parts;
    const id = current = 'ChatElectra-' + Date.now() + '-' + (++serial);
    const allowed = new Map([...methods].filter(([name]) => onlineReads.has(name) || (write && copies.has(name))));
    const send = (data: unknown) => {
      if (id === current) api.sys_WebSocket.send(id, JSON.stringify(data));
    };
    let authenticated = false;
    let busy = false;
    let sequence = 0;
    state = '正在配对，请检查本机服务和外部交互权限';
    try {
      api.sys_WebSocket.register(id, 'ws://127.0.0.1:' + port + '/chat-electra', async event => {
        if (id !== current) return;
        try {
          const request = JSON.parse(event.data);
          if (!authenticated) {
            if (request.proof !== sha256('server:' + key)) return close('配对被拒绝');
            authenticated = true;
            state = write ? '已配对 · 允许副本写入' : '已配对 · 只读';
            send({write, methods: [...allowed].map(([name, {description, params}]) => ({name, description, params}))});
            return;
          }
          if (busy || request.id !== ++sequence) return close('请求顺序错误，已断开');
          busy = true;
          try {
            const method = allowed.get(request.method);
            if (!method) throw Error('当前连接未授权该方法');
            let data = await method.invoke(request.args);
            if (request.method === 'bridgeInfo') {
              // Report the same grants as the pairing handshake. The official bridge stays unchanged.
              const info = data as { capabilities: Record<string, boolean> };
              data = { ...info, tools: [...allowed.keys()], capabilities: {
                regionPourState: info.capabilities.regionPourState && allowed.has('inspectRegion'),
                schematicBoardCopy: info.capabilities.schematicBoardCopy && allowed.has('routePathCopy'),
                pairedCopyBottomRefill: info.capabilities.pairedCopyBottomRefill &&
                  allowed.has('previewRouteCopyRefill') && allowed.has('applyRouteCopyRefill'),
              } };
            }
            send({id: sequence, data});
          } catch (error) {
            send({id: sequence, error: String(error)});
          } finally { busy = false; }
        } catch { close('通信失败，请重新配对'); }
      }, () => {
        if (id !== current) return;
        if (authenticated) return close('连接中断，请重新配对');
        send({proof: sha256('plugin:' + key)});
      });
      setTimeout(() => {
        if (id === current && !authenticated) close('配对超时，请检查外部交互权限并重新获取配对码');
      }, 15000);
    } catch (error) {
      close('连接失败，请检查扩展的外部交互权限');
      throw error;
    }
  }
  return {connect, close, status: () => state};
}
