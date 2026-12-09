import { activeBoard, BoardAccessError, verifyFocus } from './board-context';

interface Bounds { left: number; right: number; bottom: number; top: number }

function captureBounds(value: unknown): Bounds | undefined {
  if (value === undefined) return undefined;
  const keys = ['left', 'right', 'bottom', 'top'] as const;
  if (!value || typeof value !== 'object' || Array.isArray(value) ||
      Object.keys(value).length !== keys.length ||
      !keys.every(key => Object.hasOwn(value, key) && Number.isFinite((value as Bounds)[key]))) {
    throw new BoardAccessError('INVALID_INPUT', 'region 需要四个有限 mil 坐标 left、right、bottom、top。');
  }
  const bounds = value as Bounds;
  if (bounds.left >= bounds.right || bounds.bottom >= bounds.top) {
    throw new BoardAccessError('INVALID_INPUT', 'region 需要 left < right、bottom < top（PCB 工程坐标）。');
  }
  return bounds;
}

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
  const bounds = captureBounds(region);
  const doc = await activeBoard(api, boardId);
  if (bounds) {
    const zoomed = await api.dmt_EditorControl.zoomToRegion(bounds.left, bounds.right, bounds.top, bounds.bottom, doc.tabId);
    if (!zoomed) throw new BoardAccessError('ZOOM_FAILED', '宿主未能定位截图区域。');
    await verifyFocus(api, doc);
  }
  const blob = await api.dmt_EditorControl.getCurrentRenderedAreaImage(doc.tabId);
  if (!blob || !blob.size) throw new BoardAccessError('CAPTURE_UNAVAILABLE', '画布尚未返回图像，待编辑页渲染后重试。');
  if (blob.type !== 'image/png' && blob.type !== 'image/jpeg') {
    throw new BoardAccessError('CAPTURE_FORMAT', '宿主返回了未支持的画布格式：' + blob.type);
  }
  if (blob.size > 4 * 1024 * 1024) {
    throw new BoardAccessError('CAPTURE_TOO_LARGE', '画布图像超过 4 MiB，请缩小编辑器窗口后重试。');
  }
  const base64 = await encodeImage(blob);
  await verifyFocus(api, doc);
  return { boardId: doc.uuid, region: bounds, unit: 'mil',
    image: { mimeType: blob.type, byteLength: blob.size, base64 } };
}
