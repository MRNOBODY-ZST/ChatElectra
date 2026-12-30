import { activeBoard, BoardAccessError, boardBounds, verifyFocus } from './board-context';

// An external API function returns JSON through official invoke. FileReader also
// runs inside the editor sandbox and converts the native Blob without a byte loop.
function encodeImage(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const failed = () => reject(new BoardAccessError('CAPTURE_FAILED', '画布图像编码失败。'));
    const reader = new FileReader();
    reader.onerror = reader.onabort = failed;
    reader.onload = () => {
      const data = reader.result;
      const prefix = 'data:' + blob.type + ';base64,';
      if (typeof data !== 'string' || !data.startsWith(prefix)) return failed();
      const base64 = data.slice(prefix.length);
      if (base64.length !== 4 * Math.ceil(blob.size / 3)) return failed();
      resolve(base64);
    };
    reader.readAsDataURL(blob);
  });
}

export async function captureBoard(api: EDA, boardId: string, region?: unknown) {
  const bounds = region === undefined ? undefined : boardBounds(region, 'region');
  const doc = await activeBoard(api, boardId);
  if (bounds) {
    const zoomed = await api.dmt_EditorControl.zoomToRegion(bounds.left, bounds.right, bounds.top, bounds.bottom, doc.tabId);
    if (!zoomed) throw new BoardAccessError('ZOOM_FAILED', '宿主未能定位截图区域。');
    await verifyFocus(api, doc);
  }
  const image = await readViewport(api, doc.tabId);
  await verifyFocus(api, doc);
  return { boardId: doc.uuid, region: bounds, unit: 'mil', image };
}

// Blob cannot pass through JSON-RPC. Both PCB and schematic tabs use this same SDK call.
export async function readViewport(api: EDA, tabId: string) {
  const blob = await api.dmt_EditorControl.getCurrentRenderedAreaImage(tabId);
  if (!blob || !blob.size) throw new BoardAccessError('CAPTURE_UNAVAILABLE', '画布尚未返回图像，待编辑页渲染后重试。');
  if (blob.type !== 'image/png' && blob.type !== 'image/jpeg') {
    throw new BoardAccessError('CAPTURE_FORMAT', '宿主返回了未支持的画布格式：' + blob.type);
  }
  if (blob.size > 4 * 1024 * 1024) {
    throw new BoardAccessError('CAPTURE_TOO_LARGE', '画布图像超过 4 MiB，请缩小编辑器窗口后重试。');
  }
  const base64 = await encodeImage(blob);
  return { mimeType: blob.type, byteLength: blob.size, base64 };
}
