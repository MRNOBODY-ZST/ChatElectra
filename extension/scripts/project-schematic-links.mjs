// Passed through the official LCEDA invoke entry; this function runs in the editor.
async function readLinks({boardId, projectId}) {
  const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (doc?.documentType !== 3 || doc.uuid !== boardId || !doc.tabId) throw Error('wrong-active-pcb');
  const pcb = await eda.dmt_Pcb.getPcbInfo(boardId);
  if (pcb?.uuid !== boardId || !pcb.parentProjectUuid ||
      (projectId && pcb.parentProjectUuid !== projectId) ||
      (doc.parentProjectUuid && doc.parentProjectUuid !== pcb.parentProjectUuid) ||
      !await eda.dmt_Project.waitForReady(pcb.parentProjectUuid)) throw Error('project-binding-unavailable');
  const [boards, schematics] = await Promise.all([
    eda.dmt_Board.getAllBoardsInfo(), eda.dmt_Schematic.getAllSchematicsInfo(),
  ]);
  if (!Array.isArray(boards) || !Array.isArray(schematics) || schematics.some(s=>!Array.isArray(s.page))) {
    throw Error('incomplete-project-relationship-inventory');
  }
  const after = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (after?.documentType !== 3 || after.uuid !== boardId || after.tabId !== doc.tabId ||
      after.parentProjectUuid !== doc.parentProjectUuid) throw Error('active-pcb-changed-during-relation-read');
  return {
    pcb:pcb.uuid, project:pcb.parentProjectUuid, parentBoardName:pcb.parentBoardName ?? null,
    boards:boards.map(b=>({name:b.name, project:b.parentProjectUuid, pcb:b.pcb?.uuid ?? null,
      schematic:b.schematic?.uuid ?? null})),
    schematics:schematics.map(s=>({uuid:s.uuid, project:s.parentProjectUuid, parentBoardName:s.parentBoardName ?? null,
      pages:s.page.map(p=>({uuid:p.uuid,parentSchematicUuid:p.parentSchematicUuid}))})),
  };
}

export function readProjectLinks(invoke, boardId, projectId) {
  return invoke('return await ('+readLinks.toString()+')(__CLI__.args);', {boardId,projectId});
}
