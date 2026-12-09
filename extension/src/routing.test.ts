import { describe, expect, it, vi } from 'vitest';
import { createRouting } from './routing';

function fixture() {
  let current = 'source';
  let sequence = 0;
  let nativeState = 'running';
  const api = {
    dmt_SelectControl: { getCurrentDocumentInfo: vi.fn(async () => ({
      uuid: current, tabId: 'tab-' + current, documentType: 3, parentProjectUuid: 'project',
    })) },
    pcb_Net: { getAllNetsName: vi.fn(async () => ['GPIO', 'UART']) },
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
      startAutoRouting: vi.fn(async () => ({ jobId: 'job-' + sequence })),
      getAutoJobStatus: vi.fn(async (jobId: string) => ({ jobId, state: nativeState, progress: 20 })),
      cancelAutoJob: vi.fn(async () => { nativeState = 'canceled'; return true; }),
    },
  };
  const input = { boardId: 'source', nets: ['UART', 'GPIO'], requestId: 'r1' };
  return {
    api, input, routing: createRouting(api as unknown as EDA),
    focus: (uuid: string) => { current = uuid; },
    changeState: (state: string) => { nativeState = state; },
  };
}

describe('copy-scoped routing', () => {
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
