import { activeCanvas, boardBounds, type CanvasTarget } from './board-context';
import { readViewport } from './capture';
import type { OnlineMethods } from './online';

interface Capture extends CanvasTarget {
  region?: IDMT_ViewportBounds;
  fit?: boolean;
  net?: string;
}

// Zoom and screenshots address a tab. pcb_Net, however, always acts on the active PCB.
async function bind(api: EDA, target: CanvasTarget, net?: string) {
  const doc = await activeCanvas(api, target);
  const pcb = doc.documentType === 3;
  const check = async () => {
    const current = await activeCanvas(api, target);
    if (current.tabId !== doc.tabId || current.documentType !== doc.documentType) {
      throw Error('画布标签已切换，请重新绑定');
    }
  };
  if (net !== undefined) {
    if (!pcb || typeof net !== 'string' || !net.trim()) throw Error('高亮需要 PCB 和非空网络名');
    if ((await api.pcb_Net.getNet(net))?.net !== net) throw Error('未找到指定网络');
    await check();
  }
  return { pcb, check, tabId: doc.tabId, projectId: target.projectId, documentId: target.documentId };
}

function regionBounds(value: IDMT_ViewportBounds, pcb: boolean) {
  if (pcb) return boardBounds(value, 'region');
  // Schematic coordinates use 0.01 inch and may run downwards in the editor.
  if (!value || typeof value !== 'object' || Array.isArray(value) || Object.keys(value).length !== 4 ||
      !['left', 'right', 'top', 'bottom'].every(k => Object.hasOwn(value, k)) ||
      !Object.values(value).every(Number.isFinite) || value.left >= value.right || value.top === value.bottom) {
    throw Error('原理图 region 需要四个有限坐标，left < right，top 与 bottom 不同');
  }
  return value;
}

async function changeHighlight(api: EDA, check: () => Promise<void>, net: string, enabled: boolean) {
  await check();
  const ok = enabled ? await api.pcb_Net.highlightNet(net) : await api.pcb_Net.unhighlightNet(net);
  if (!ok) throw Error(enabled ? '宿主未确认高亮' : '宿主未确认取消高亮');
  await check();
}

export async function captureCanvas(api: EDA, input: Capture) {
  const { fit = false, region, net } = input;
  if (typeof fit !== 'boolean' || (fit && region !== undefined)) throw Error('fit 须为布尔值，适应全部与区域缩放不能并用');
  const { pcb, check, ...identity } = await bind(api, input, net);
  const { tabId } = identity;
  const editor = api.dmt_EditorControl;
  if (net !== undefined && (typeof api.pcb_Net.highlightNet !== 'function' ||
      typeof api.pcb_Net.unhighlightNet !== 'function')) {
    throw Error('宿主不支持成对高亮和取消，请去掉 net 查看普通画布');
  }
  if (region !== undefined) {
    const box = regionBounds(region, pcb);
    if (!await editor.zoomToRegion(box.left, box.right, box.top, box.bottom, tabId)) throw Error('区域缩放失败');
  } else if (fit && !await editor.zoomToAllPrimitives(tabId)) {
    throw Error('全图缩放失败');
  }
  const frame = async (settle: boolean) => {
    if (settle) await new Promise(resolve => setTimeout(resolve, 150));
    await check();
    const image = await readViewport(api, tabId);
    await check();
    return image;
  };
  const meta = { ...identity, kind: pcb ? 'PCB' : 'SCH_PAGE', unit: pcb ? 'mil' : '0.01in', fit, region };
  const before = await frame(fit || region !== undefined);
  if (net === undefined) return { ...meta, image: before };

  // No SDK getter for prior highlights. This explicit option is for a clean review tab only.
  // Never clear all highlights or accidentally unhighlight a net on a different tab.
  try {
    await changeHighlight(api, check, net, true);
    let image = await frame(true);
    if (image.base64 === before.base64) image = await frame(true);
    const frameChanged = image.base64 !== before.base64;
    return { ...meta, net, image, frameChanged,
      warning: frameChanged ? undefined : '两帧图像字节相同，未确认高亮进入截图。请查看可见画布并核对 inspectNet。' };
  } finally {
    try {
      await changeHighlight(api, check, net, false);
    } catch (error) {
      throw Error('无法确认原标签的高亮已取消，请在原板核对 ' + net + '。' + String(error));
    }
  }
}

export function installCanvasReview(api: EDA, methods: OnlineMethods) {
  const target = [['projectId', 'string', '当前工程 UUID', true], ['documentId', 'string', '当前 PCB 或原理图页 UUID', true]];
  methods.set('captureCanvas', {
    description: '查看当前 PCB 或原理图页，直接返回图片。定位会改变视口。仅在专用、无高亮 PCB 上使用 net。',
    params: [...target, ['fit', 'boolean', '适应全部图元，不能同时传 region'],
      ['region', 'object', '{left,right,top,bottom}，PCB 用 mil，原理图用 0.01 inch'],
      ['net', 'string', '临时高亮后取消该网。frameChanged 只比较两帧字节，仍需看图核实']],
    invoke: input => captureCanvas(api, input as Capture),
  });
  methods.set('setNetHighlight', {
    description: '在当前 PCB 显示或取消指定整网的高亮，不选中图元，不改铜。',
    params: [...target, ['net', 'string', '完整网络名', true], ['enabled', 'boolean', 'true 开启，false 取消', true]],
    invoke: async input => {
      const args = input as CanvasTarget & { net: string; enabled: boolean };
      if (typeof args?.enabled !== 'boolean' || typeof args.net !== 'string') throw Error('需要 net 和布尔值 enabled');
      const { check, tabId } = await bind(api, args, args.net);
      await changeHighlight(api, check, args.net, args.enabled);
      return { tabId, projectId: args.projectId, documentId: args.documentId, net: args.net, enabled: args.enabled };
    },
  });
}
