import assert from 'node:assert/strict';

// Use the official SDK sample's library part. Keeping this an optional test lets
// the normal offline fixture run even when the system library is unavailable.
export async function verifyPlacement(invoke, bridge, sourceId) {
  const parts = await invoke(`
    const {sourceId} = __CLI__.args;
    const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if (doc?.uuid !== sourceId) throw Error('wrong board for placement setup');
    const devices = await eda.lib_Device.searchByProperties({supplierId:'C1523'}, undefined, undefined, undefined, 5, 1);
    const libraryUuid = await eda.lib_LibrariesList.getSystemLibraryUuid();
    if (!devices?.[0]?.uuid || !libraryUuid) throw Error('system library fixture C1523 is unavailable');
    const part = {libraryUuid, uuid: devices[0].uuid};
    const a = await eda.pcb_PrimitiveComponent.create(part, 1, 650, 700, 0, false);
    const b = await eda.pcb_PrimitiveComponent.create(part, 1, 850, 700, 90, true);
    if (!a || !b || !await eda.pcb_Document.save()) throw Error('cannot create or save library fixture');
    // Loading the persisted source also loads the same project rule defaults
    // and layer-display preferences that the host uses when loading a copy.
    if (!await eda.dmt_EditorControl.closeDocument(doc.tabId)) throw Error('cannot close saved fixture');
    const tab = await eda.dmt_EditorControl.openDocument(sourceId);
    if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab, 15000)) throw Error('cannot reload saved fixture');
    return { movable: a.getState_PrimitiveId(), locked: b.getState_PrimitiveId() };
  `, { sourceId });

  const boardIds = () => invoke('return (await eda.dmt_Pcb.getAllPcbsInfo()).map(p => p.uuid).sort();');
  const readParts = boardId => invoke(`
    if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== __CLI__.args.boardId) throw Error('wrong placement readback board');
    const components = {};
    for (const c of await eda.pcb_PrimitiveComponent.getAll()) {
      const id = c.getState_PrimitiveId();
      const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
      components[id] = { x:c.getState_X(), y:c.getState_Y(), rotation:c.getState_Rotation(), layer:c.getState_Layer(),
        designator:c.getState_Designator(), locked:c.getState_PrimitiveLock(), pins: pins.map(p => ({
          number:p.getState_PadNumber(), net:p.getState_Net(), x:p.getState_X(), y:p.getState_Y()
        })).sort((a,b) => a.number.localeCompare(b.number)) };
    }
    return components;
  `, {boardId});
  const beforeBoards = await boardIds();
  const original = await readParts(sourceId);
  assert.equal(Object.keys(original).length, 2);
  assert.equal(original[parts.locked].locked, true);
  assert.equal(original[parts.movable].pins.length, 2);
  const area = await bridge('inspectRegion', { boardId: sourceId,
    bbox: { left: 580, right: 720, bottom: 640, top: 760 }, limit: 100 });
  const pads = area.items.filter(item => item.componentId === parts.movable && item.type === 'ComponentPad');
  assert.deepEqual(pads.map(item => item.detail.padNumber).sort(), original[parts.movable].pins.map(pin => pin.number));

  await assert.rejects(() => bridge('previewPlacement', { boardId: sourceId, moves: [{ id: parts.locked, x: 800, y: 700 }] }),
    /LOCKED_COMPONENT/);
  const move = { id: parts.movable, x: 670, y: 750, rotation: 90 };
  const preview = await bridge('previewPlacement', { boardId: sourceId, moves: [move] });
  assert.deepEqual(await boardIds(), beforeBoards);
  const request = { boardId: sourceId, previewId: preview.previewId, requestId: 'move-' + sourceId };
  const result = await bridge('applyPlacementCopy', request);
  assert.equal(result.state, 'completed', JSON.stringify(result));
  assert.ok(result.verified);
  assert.deepEqual(result.confirmedIds, [parts.movable]);
  assert.ok(result.copyBoardId && result.copyBoardId !== sourceId);
  const added = await boardIds();
  assert.deepEqual(added, [...beforeBoards, result.copyBoardId].sort());
  assert.deepEqual(await bridge('applyPlacementCopy', request), result);
  assert.deepEqual(await boardIds(), added);
  const changed = await readParts(result.copyBoardId);
  assert.deepEqual(changed[parts.locked], original[parts.locked]);
  const component = changed[parts.movable], start = original[parts.movable];
  assert.deepEqual([component.x, component.y, component.rotation], [move.x, move.y, move.rotation]);
  assert.equal(component.designator, start.designator);
  assert.deepEqual(component.pins.map(p => [p.number,p.net]), start.pins.map(p => [p.number,p.net]));
  for (const [i, pin] of component.pins.entries()) {
    const old = start.pins[i];
    assert.ok(Math.abs(pin.x - (move.x - (old.y - start.y))) < 0.001);
    assert.ok(Math.abs(pin.y - (move.y + (old.x - start.x))) < 0.001);
  }
  await invoke(`const tab = await eda.dmt_EditorControl.openDocument(__CLI__.args.sourceId);
    if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab)) throw Error('source failed to reopen');
    return true;`, { sourceId });
  assert.deepEqual(await readParts(sourceId), original);
  return { state: result.state, from: [start.x,start.y,start.rotation], to: [component.x,component.y,component.rotation],
    pinsReadBack: component.pins.length, sourceUnchanged: true, lockedComponentUnchanged: true, additionalCopiesOnRetry: 0 };
}
