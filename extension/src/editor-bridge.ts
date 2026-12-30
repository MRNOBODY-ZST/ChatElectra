import { activeBoard, BoardAccessError, verifyFocus } from './board-context';

// Only the adapter knows about Pro's private renderer objects. Never accept an
// event name, iframe selector or command payload from an external caller.
type WindowBridge = {
  publish(topic: string, data: unknown, target: Window): void;
  rpcCall(topic: string, data: unknown, target: Window): Promise<{message: unknown}>;
};
type EditorGlobals = {
  document?: Document;
  SCH?: {gVars?: {selectableObjMap?: {SCH?: Record<string, unknown>}}};
  gVars?: {
    windowBridge?: WindowBridge;
    messageBus?: {
      publish(topic: string, data: unknown): void;
      subscribe?(topic: string, listener: (event: {tabId?: string; command?: string}) => void): {cancel(): void};
    };
    translate?(text: string): string;
  };
};

export function unavailable(reason: string): never {
  throw new BoardAccessError('EDITOR_UI_UNAVAILABLE', reason + '。请核对客户端版本、活动页面与插件运行环境。');
}

export function editorUi() {
  const { document, gVars } = globalThis as EditorGlobals;
  if (!document?.getElementById || !gVars) unavailable('当前环境未提供编辑器前端');
  return { document, gVars, sch: (globalThis as EditorGlobals).SCH };
}

export function ensureNoDialog(document: Document) {
  // A tool change may implicitly accept an in-progress copper manager edit.
  const dialogs = document.querySelectorAll('dialog[open], [role="dialog"], [aria-modal="true"], [class*="dialog-mask"], [class*="copper-manager"]');
  if (Array.from(dialogs).some(element => element.getClientRects().length > 0)) {
    throw new BoardAccessError('EDITOR_BUSY', '请先确认或关闭当前对话框，再操作画布。');
  }
}

async function request(bus: WindowBridge, target: Window, topic: string, payload: unknown) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    const reply = await Promise.race([
      bus.rpcCall(topic, payload, target),
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new BoardAccessError('EDITOR_RPC_TIMEOUT',
          '画布未及时返回 ' + topic + '，请核查实际状态后再操作。')), 4000);
      }),
    ]);
    if (!reply || !Object.hasOwn(reply, 'message')) unavailable('画布响应格式不符');
    return reply.message;
  } finally {
    clearTimeout(timer);
  }
}

export async function pcbBridge(api: EDA, boardId: string) {
  const doc = await activeBoard(api, boardId);
  const { document, gVars } = editorUi();
  const bus = gVars.windowBridge;
  if (!bus?.rpcCall || !bus.publish) unavailable('当前窗口缺少 PCB 消息接口');
  const frameId = 'frame_' + doc.tabId;
  const frame = document.getElementById(frameId) as HTMLIFrameElement | null;
  const target = frame?.contentWindow;
  if (!doc.parentProjectUuid || !frame || !target) unavailable('无法绑定当前 PCB 画布');
  const verify = async () => {
    await verifyFocus(api, doc);
    if (document.getElementById(frameId) !== frame || frame.contentWindow !== target ||
        frame.getAttribute('c_dbid') !== doc.tabId || frame.getAttribute('c_doctype') !== '3') {
      throw new BoardAccessError('BOARD_CHANGED', 'PCB 画布已切换或重新加载，请重新读取。');
    }
  };
  const rpc = async (topic: string, payload: unknown) => {
    await verify();
    const message = await request(bus, target, topic, payload);
    await verify();
    return message;
  };
  const identity = await rpc('getTabIdAndDocType', '') as {tabId?: unknown; docType?: unknown} | null;
  if (identity?.tabId !== doc.tabId || identity.docType !== 3) unavailable('画布回读的 PCB 标签或类型不一致');
  return {
    verify, rpc,
    async publish(topic: string, payload: unknown): Promise<void | string> {
      await verify();
      ensureNoDialog(document);
      // Menu state is the renderer's own notification, scoped by tab. Both
      // single-ended and pair tuning report the same snake tool.
      let command: string | undefined;
      const observe = ['tool', 'toggle', 'equalLengthTuning', 'userCancelCurrentCommand'].includes(topic);
      const handle = observe ? gVars.messageBus?.subscribe?.('enablePcbMenuItem', event => {
        if (event?.tabId === doc.tabId && typeof event.command === 'string') command = event.command;
      }) : undefined;
      try {
        bus.publish(topic, payload, target);
        if (handle) await rpc('getPcbScene', '');
        await verify();
        return command;
      } finally {
        handle?.cancel();
      }
    },
  };
}
