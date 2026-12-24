import { describe, expect, it, vi } from 'vitest';
import { createRouting } from './routing';
import { createBoardWriteGate } from './board-copy';

function fixture() {
  let current = 'source';
  let sequence = 0;
  let nativeState = 'running';
  const api = {
    sys_FileManager: { getDocumentSource: vi.fn(async () =>
      '{"type":"DOCHEAD"}||{"docType":"PCB","uuid":"' + current + '"}|\n' +
      '{"type":"LINE","id":"locked","ticket":' + (current === 'source' ? 1 : 2) + '}||{"x":10,"locked":true}') },
    dmt_SelectControl: { getCurrentDocumentInfo: vi.fn(async () => ({
      uuid: current, tabId: 'tab-' + current, documentType: 3, parentProjectUuid: 'project',
    })) },
    pcb_Net: { getAllNetsName: vi.fn(async () => ['GPIO', 'UART']) },
    sys_Log: { sort: vi.fn(async (): Promise<{ timestamp:number; message:string }[]> => []) },
    pcb_Layer: { getAllLayers: vi.fn(async () => [
      { id: 1, type: 'SIGNAL', layerStatus: 1 }, { id: 2, type: 'SIGNAL', layerStatus: 2 },
      { id: 15, type: 'PLANE', layerStatus: 1 }, { id: 16, type: 'SIGNAL', layerStatus: 0 },
      { id: 17, type: 'SIGNAL', layerStatus: 1, locked: true }]) },
    dmt_Project: { waitForReady: vi.fn(async () => true) },
    dmt_Pcb: {
      copyPcb: vi.fn(async () => 'copy-' + ++sequence),
      getPcbInfo: vi.fn(async (uuid: string) => ({ uuid, parentProjectUuid: 'project' })),
    },
    dmt_EditorControl: {
      openDocument: vi.fn(async (uuid: string) => { current = uuid; return 'tab-' + uuid; }),
      waitForDocumentReady: vi.fn(async () => true),
    },
    pcb_Document: {
      save: vi.fn(async () => true),
      startAutoRouting: vi.fn(async () => ({ jobId: 'job-' + sequence })),
      getAutoJobStatus: vi.fn(async (jobId: string) => ({ jobId, state: nativeState, progress: 20 })),
      cancelAutoJob: vi.fn(async () => { nativeState = 'canceled'; return true; }),
    },
  };
  const input = { boardId: 'source', nets: ['UART', 'GPIO'], requestId: 'r1' };
  const gate = createBoardWriteGate();
  return {
    api, input, gate, routing: createRouting(api as unknown as EDA, gate),
    focus: (uuid: string) => { current = uuid; },
    changeState: (state: string) => { nativeState = state; },
  };
}

describe('copy-scoped routing', () => {
  it('identifies recent import-rule errors without reclassifying a missing job or exposing unrelated logs', async () => {
    const {api,input,routing}=fixture();
    api.pcb_Document.startAutoRouting.mockRejectedValueOnce(new Error('untyped start rejection'));
    api.sys_Log.sort.mockImplementationOnce(async () => [
      {timestamp:0,message:'Found incorrect track width'},
      {timestamp:Date.now(),message:'<span>Found incorrect via size of</span> Design Rule'},
      {timestamp:Date.now(),message:'unrelated message'}]);
    const receipt=await routing.routeCopy(input);
    expect(receipt).toMatchObject({state:'unknown',startupRuleWarnings:['invalid-via-size']});
    expect(JSON.stringify(receipt)).not.toContain('unrelated message');
  });
  it('passes normalized conventional options to the router and compares them on retries', async () => {
    const { api, input, routing } = fixture();
    const request = { ...input, layers: [2, 1], cornerDegrees: 90, priority: 'speed' };
    expect(await routing.routeCopy(request)).toMatchObject({ state: 'submitted', options: { layers: [1, 2] } });
    expect(api.pcb_Document.startAutoRouting).toHaveBeenCalledExactlyOnceWith({ RoutingNets: ['GPIO', 'UART'],
      layers: [1, 2], cornerStyle: 1, optimization: 0, existingPrimitiveMode: 'keep' });
    expect((await routing.routeCopy({ ...request, layers: [1, 2] })).jobId).toBe('job-1');
    await expect(routing.routeCopy({ ...request, cornerDegrees: 45 })).rejects.toMatchObject({ code: 'REQUEST_CONFLICT' });
  });

  it('checks requested layers and rejects unsupported options before making any copy', async () => {
    const { api, input, routing } = fixture();
    for (const settings of [{ layers: [] }, { layers: [1, 1] }, { cornerDegrees: 36 }, { priority: 'ultra' }]) {
      await expect(routing.routeCopy({ ...input, ...settings })).rejects.toMatchObject({ code: 'INVALID_ROUTE_INPUT' });
    }
    for (const layer of [15, 16, 17, 101]) {
      expect(await routing.routeCopy({ ...input, layers: [layer], requestId: String(layer) }))
        .toMatchObject({ state: 'failed', error: { code: 'INVALID_ROUTE_LAYER' } });
    }
    expect(api.dmt_Pcb.copyPcb).not.toHaveBeenCalled();
  });
  it('checks the allowed nets on source and copy and enables the scoped conventional engine', async () => {
    const { api, input, routing } = fixture();
    expect(await routing.routeCopy(input)).toMatchObject({
      state: 'submitted', sourceBoardId: 'source', copyId: 'copy-1', jobId: 'job-1', verified: false,
    });
    expect(api.pcb_Net.getAllNetsName).toHaveBeenCalledTimes(2);
    expect(api.pcb_Document.startAutoRouting).toHaveBeenCalledWith({
      RoutingNets: ['GPIO','UART'], existingPrimitiveMode: 'keep', optimization: 1,
    });
    expect(api.dmt_EditorControl.openDocument).toHaveBeenCalledWith('copy-1');
  });

  it('rejects empty and ambiguous inputs; unknown nets cause no copy', async () => {
    const { api, input, routing } = fixture();
    for (const nets of [[], [' '], ['GPIO', 'GPIO'], 'GPIO', null]) {
      await expect(routing.routeCopy({ ...input, nets })).rejects.toThrow();
    }
    await expect(routing.routeCopy({ ...input, extra: true })).rejects.toThrow();
    await expect(routing.routeCopy({ ...input, nets: ['unlisted'] })).resolves.toMatchObject({
      state: 'failed', error: { code: 'UNKNOWN_NETS' },
    });
    expect(api.dmt_Pcb.copyPcb).not.toHaveBeenCalled();
    expect(api.pcb_Document.startAutoRouting).not.toHaveBeenCalled();
  });

  it('deduplicates in-flight requests and rejects request ID reuse for other inputs', async () => {
    const { api, input, routing, changeState } = fixture();
    const first = routing.routeCopy(input);
    const repeat = routing.routeCopy({ ...input, nets: [...input.nets].reverse() });
    await expect(routing.routeCopy({ ...input, requestId: 'different' })).rejects.toMatchObject({ code: 'ROUTER_BUSY' });
    await expect(routing.routeCopy({ ...input, nets: ['GPIO'] })).rejects.toMatchObject({ code: 'REQUEST_CONFLICT' });
    const results = await Promise.all([first, repeat]);
    expect(results.every(result => result.jobId === 'job-1')).toBe(true);
    changeState('completed');
    await expect(routing.routeCopy(input)).resolves.toMatchObject({ state: 'completed', verified: false });
    expect(api.dmt_Pcb.copyPcb).toHaveBeenCalledTimes(1);
    expect(api.pcb_Document.startAutoRouting).toHaveBeenCalledTimes(1);
  });

  it('refuses stale source, unready copy, and a switch back to the source after copy inspection', async () => {
    const { api, input, routing, focus } = fixture();
    focus('other');
    await expect(routing.routeCopy(input)).resolves.toMatchObject({ state: 'failed', error: { code: 'BOARD_CHANGED' } });
    focus('source');
    api.dmt_Project.waitForReady.mockResolvedValueOnce(false);
    const second = { ...input, requestId: 'r2' };
    const result = await routing.routeCopy(second);
    expect(result).toMatchObject({ state: 'failed', copyId: 'copy-1', error: { code: 'COPY_NOT_READY' } });
    expect(await routing.routeCopy(second)).toEqual(result);
    api.pcb_Net.getAllNetsName.mockResolvedValueOnce(input.nets).mockImplementationOnce(async () => {
      focus('source');
      return input.nets;
    });
    await expect(routing.routeCopy({ ...input, requestId: 'r3' })).resolves.toMatchObject({
      state: 'failed', copyId: 'copy-2', error: { code: 'BOARD_CHANGED' },
    });
    expect(api.pcb_Document.startAutoRouting).not.toHaveBeenCalled();
  });

  it('preserves unknowable submissions and never submits the same request again', async () => {
    const { api, input, routing } = fixture();
    api.pcb_Document.startAutoRouting.mockRejectedValueOnce(new Error('response lost'));
    const result = await routing.routeCopy(input);
    expect(result).toMatchObject({ state: 'unknown', copyId: 'copy-1', error: { message: 'response lost' } });
    expect(await routing.routeCopy(input)).toEqual(result);
    await expect(routing.routeCopy({ ...input, requestId: 'r2' })).rejects.toMatchObject({ code: 'ROUTER_BUSY' });
    expect(api.pcb_Document.startAutoRouting).toHaveBeenCalledTimes(1);
  });

  it.each(['DOCUMENT_NOT_ACTIVE', 'INVALID_PARAM'])('releases the write lease for typed preflight rejection %s', async code => {
    const { api, input, routing, focus, gate } = fixture();
    api.pcb_Document.startAutoRouting.mockRejectedValueOnce({ code, message: 'validation stopped startup' });
    const result = await routing.routeCopy(input);
    expect(result).toMatchObject({ state: 'failed', copyId: 'copy-1', error: { code } });
    expect(await routing.routeCopy(input)).toEqual(result);
    const release = gate.acquire('placement');
    release();
    focus('source');
    await expect(routing.routeCopy({ ...input, requestId: 'r2' })).resolves.toMatchObject({ state: 'submitted' });
    expect(api.pcb_Document.startAutoRouting).toHaveBeenCalledTimes(2);
  });

  it('does not infer preflight rejection from a transport error message', async () => {
    const { api, input, routing, gate } = fixture();
    api.pcb_Document.startAutoRouting.mockRejectedValueOnce(new Error('DOCUMENT_NOT_ACTIVE?'));
    await expect(routing.routeCopy(input)).resolves.toMatchObject({ state: 'unknown' });
    expect(() => gate.acquire('placement')).toThrow();
  });

  it('saves a completed job on its verified copy once, returns its receipt after switching tabs', async () => {
    const { api, input, routing, changeState, focus, gate } = fixture();
    const job = { jobId: 'job-1' };
    await expect(routing.saveRouteCopy(job)).rejects.toMatchObject({ code: 'UNKNOWN_JOB' });
    await routing.routeCopy(input);
    await expect(routing.saveRouteCopy(job)).rejects.toMatchObject({ code: 'ROUTE_NOT_COMPLETED' });
    changeState('completed');
    focus('source');
    await expect(routing.saveRouteCopy(job)).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
    expect(api.pcb_Document.save).not.toHaveBeenCalled();
    focus('copy-1');
    const release = gate.acquire('other write');
    await expect(routing.saveRouteCopy(job)).rejects.toMatchObject({ code: 'BOARD_WRITE_BUSY' });
    release();
    const [first, retry] = await Promise.all([routing.saveRouteCopy(job), routing.saveRouteCopy(job)]);
    expect(first).toMatchObject({ state: 'completed', copyId: 'copy-1', saved: true, verified: false });
    expect(retry).toEqual(first);
    focus('source');
    expect(await routing.saveRouteCopy(job)).toEqual(first);
    expect(await routing.routeCopy(input)).toEqual(first);
    expect(api.pcb_Document.save).toHaveBeenCalledTimes(1);
  });

  it('refuses a completed job with a partial result, including retries after a status read', async () => {
    const { api, input, routing } = fixture();
    const job = { jobId: 'job-1' };
    await routing.routeCopy(input);
    api.pcb_Document.getAutoJobStatus.mockImplementation(async jobId =>
      ({ jobId, state: 'completed', progress: 100, partial: true }));
    expect(await routing.routeStatus(job)).toMatchObject({ state: 'completed', partial: true, saved: false });
    await expect(routing.saveRouteCopy(job)).rejects.toMatchObject({ code: 'ROUTE_NOT_COMPLETED' });
    await expect(routing.saveRouteCopy(job)).rejects.toMatchObject({ code: 'ROUTE_NOT_COMPLETED' });
    expect(api.pcb_Document.save).not.toHaveBeenCalled();
    expect(api.dmt_Pcb.copyPcb).toHaveBeenCalledOnce();
  });

  it.each(['canceled','failed','unknown'])('refuses to save a %s route', async state => {
    const { api, input, routing, changeState } = fixture();
    await routing.routeCopy(input);
    changeState(state);
    await expect(routing.saveRouteCopy({ jobId: 'job-1' })).rejects.toMatchObject({ code: 'ROUTE_NOT_COMPLETED' });
    expect(api.pcb_Document.save).not.toHaveBeenCalled();
  });

  it('can retry saving a completed job after the host refuses or focus switches during save', async () => {
    const { api, input, routing, changeState, focus } = fixture();
    const job = { jobId: 'job-1' };
    await routing.routeCopy(input);
    changeState('completed');
    api.pcb_Document.save.mockResolvedValueOnce(false);
    await expect(routing.saveRouteCopy(job)).rejects.toMatchObject({ code: 'COPY_SAVE_FAILED' });
    api.pcb_Document.save.mockImplementationOnce(async () => { focus('source'); return true; });
    await expect(routing.saveRouteCopy(job)).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
    expect(await routing.routeStatus(job)).toMatchObject({ saved: false, state: 'completed' });
    focus('copy-1');
    await expect(routing.saveRouteCopy(job)).resolves.toMatchObject({ saved: true, state: 'completed' });
    expect(api.pcb_Document.save).toHaveBeenCalledTimes(3);
    expect(api.pcb_Document.startAutoRouting).toHaveBeenCalledTimes(1);
  });

  it('refuses a saved copy that lost a same-ID unsaved edit, despite matching nets and record counts', async () => {
    const { api, input, routing } = fixture();
    api.sys_FileManager.getDocumentSource.mockResolvedValueOnce(
      '{"type":"DOCHEAD"}||{"docType":"PCB"}|\n{"type":"LINE","id":"locked","ticket":3}||{"x":20,"locked":true}|\n'
    );
    await expect(routing.routeCopy(input)).resolves.toMatchObject({
      state: 'failed', copyId: 'copy-1', error: { code: 'COPY_DIFFERS' },
    });
    expect(api.pcb_Document.startAutoRouting).not.toHaveBeenCalled();
  });

  it.each([
    ['0-DRC', true, 'submitted'], ['0-BOARDSHAPE', false, 'failed'], ['other', true, 'failed'],
  ] as const)('compares display defaults narrowly (%s, %s)', async (name, display, state) => {
    const { api, input, routing } = fixture();
    const head = JSON.stringify({ type: 'PRIMITIVE', id: JSON.stringify(['PRIMITIVE', name, 0]) });
    const base = '{"type":"DOCHEAD"}||{"docType":"PCB"}|\n' + head + '||';
    api.sys_FileManager.getDocumentSource
      .mockResolvedValueOnce(base + JSON.stringify({ display, color: '#123456' }))
      .mockResolvedValueOnce(base + JSON.stringify({ color: '#123456' }));
    expect((await routing.routeCopy(input)).state).toBe(state);
  });

  it('only cancels owned jobs when the copy is active and returns the actual native state', async () => {
    const { api, input, routing, focus } = fixture();
    await expect(routing.cancelRoute({ jobId: 'foreign' })).rejects.toMatchObject({ code: 'UNKNOWN_JOB' });
    await expect(routing.routeStatus({ jobId: 'foreign' })).rejects.toMatchObject({ code: 'UNKNOWN_JOB' });
    await routing.routeCopy(input);
    const job = { jobId: 'job-1' };
    focus('source');
    await expect(routing.cancelRoute(job)).rejects.toMatchObject({ code: 'BOARD_CHANGED' });
    expect(api.pcb_Document.cancelAutoJob).not.toHaveBeenCalled();
    focus('copy-1');
    await Promise.all([routing.cancelRoute(job), routing.cancelRoute(job)]);
    expect(await routing.cancelRoute(job)).toMatchObject({ state: 'canceled', cancellation: 'requested', verified: false });
    expect(api.pcb_Document.cancelAutoJob).toHaveBeenCalledExactlyOnceWith('job-1');
  });
});
