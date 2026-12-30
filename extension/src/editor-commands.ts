import { BoardAccessError } from './board-context';
import { editorUi, ensureNoDialog, pcbBridge, unavailable } from './editor-bridge';
import { listEditorPages } from './editor-pages';

type Fields = Record<string, unknown>;
type Flag = boolean | (() => boolean);
type Item = {
  id?: string;
  title?: string | {value?: string};
  command?: string;
  args?: unknown;
  children?: Menu;
  disable?: Flag;
  isHide?: Flag;
};
type Menu = { menuId?: string; defaultConfig?: (Item | null)[]; modeConfig?: Record<string, unknown[]> };
type Props = { menuMode?: string; menuConfig?: Menu; menuItems?: Menu; props?: Item };
type Fiber = { memoizedProps?: Props; return?: Fiber; child?: Fiber; alternate?: Fiber };
type Source = 'menu' | 'toolbar';
type Entry = { command: string; title: string; label: string; path: string[]; source: Source;
  disabled: boolean; effect: ReturnType<typeof effect>; runnable: boolean; requiresConfirmation: boolean };
const modes = { 1: '3', 3: '16', 12: '18', 15: '19' };

// Membership in the current menu *and* this reviewed set is required. In
// particular, a newly installed extension cannot supply executable code or
// command arguments. "edit" is never granted to a paired read/copy client.
function words(names: string) {
  return new Set(names.trim().split(/\s+/));
}
const view = words(`
  convert2DMode convert3DMode Preview2D Preview3D Preview3DRaytracer Preview3DInNewWindow
  set3DPreviewMode(native) set3DPreviewMode(lighting) set3DPreviewMode(raytracer)
  zoom(in) zoom(out) fitview fitBoard adaptSelectionView adaptAreaSelectionView fullScreen
  toggleOutlineView(ALL) toggleOutlineView(PAD) toggleOutlineView(VIA) toggleOutlineView(PADMETALLICDRILLING)
  toggleOutlineView(PADNONMETALLICDRILLING) toggleOutlineView(VIADRILLING) toggleOutlineView(COPPEROUTLINE)
  toggleOutlineView(FILLREGIEN) openVisibilityPanel pcbShapeDisplayColor brightness(0) brightness(1) brightness(2)
  flipBoard unit(mm) unit(mil) unit(inch) swithCoordinate(cartesian) swithCoordinate(polar)
  switchGridType(outlets) switchGridType(grid) switchGridType(none) switchGridType(dot) switchGridType(line) switchGridType(not)
  hideSelectedObjRatline hideSelectedComponentRatline hideAllRatline showSelectedObjRatline
  showSelectedComponentRatline showAllRatline HIGHLIGHT_NET HIGHLIGHT_COMPONENT HIGHLIGHT_SELECTED_OBJECTS
  HIGHLIGHT_CANCEL_NET HIGHLIGHT_CANCEL_COMPONENT HIGHLIGHT_CANCEL_SELECTED_OBJECTS HIGHLIGHT_CANCELALL
  INCREASE_BRIGHTNESS DECREASE_BRIGHTNESS globalHighlightNetSelected globalUnhighlightNetSelected hoverHighlightNet showRatline
  toolbar_toggle(topbar) toolbar_toggle(leftbar) toolbar_toggle(rightbar) toolbar_toggle(bottombar)
  horizontal_tile_tab vertical_tile_tab tile_all__tab merge_all_tab toggleLayerBottomBar togglePCBD3ViewToolbarBar resetDragOutTab
  showOrHideTab(project_list) showOrHideTab(projectDesign) showOrHideTab(basicLibrary) showOrHideTab(bottomBar)
  showOrHideTab(primaryLog) showOrHideTab(device-standardization) showOrHideTab(drcPrimaryLog) showOrHideTab(findResult)
  showOrHideTab(propertyList) showOrHideTab(multi-attr) showOrHideTab(multi-filter) showOrHideTab(multi-layer)
  showOrHideTab(visibility) showOrHideTab(annotation) select_all rectangleInside rectangleOutside polygonInside
  polygonOutside lineTouched connectedCopper continuousSelection toggleAdsorb goto_canvas_origin crossProbe switchCrossProbeMode
  checkDRC checkERC clearMeasureResults
`);
const dialogs = words(`
  findObjects findSimilar goto_component goto_coordinate goto_net goto_page netClassManager differentialPairManager
  equalLengthGroupManager open-xsignalgroup xSignalGroupManager(Component) xSignalGroupManager(Pad) EditPadsPairGroupDialog
  pcb_DRC checkDRCCustom openElecRule openProjectSettingDialog OPEN_PARTITION_MANAGER openPanelizeDlg
  openMergeBoardsDlg removeUnusedPadDlg log-tool openDeviceManager openDeviceStandardizationTab openIpcDac2552Dlg
  layerOptionsSet viewCopperAreaManager view3DModelManager viewPinDelayManager PinSwapConfigure openPcbComparisonDlg
  compareNetlist compareSchematic openFootPrintManager openAssemblyVariants viewPCBInformation show_about
  openAutoDesignatorPlacementDlg openSetComponentMaskDialog setOriginByCoordinate showTextDialog showTextDialog_pcb
  pcbBatchFanout auto-routing layerOptionsSetImpedance openProject open_create_panel_lib_dialog
  showExtensionsManager show_performancetool source(easyEDA) openDxfExportDlg
`);
const tools = words(`
  equalLengthTuning diffPairEqualLengthTuning MeasureDistance MeasureObjectDistance CreepageDistance
  PlaceSinglePad PlaceViaFence placeDevice ADD_FILLET ADD_CHAMFER
  routeMode(WIRING_MODE_PUSHAWAY) routeMode(WIRING_MODE_SURROUND_AND_PUSHAWAY) routeMode(WIRING_MODE_SURROUND)
  routeMode(WIRING_MODE_OBSTRUCT) routeMode(WIRING_MODE_IGNORE) routeLine(WIRING_CORNER_LINE45)
  routeLine(WIRING_CORNER_LINE90) routeLine(WIRING_CORNER_ARC45) routeLine(WIRING_CORNER_ARC90)
  routeLine(WIRING_CORNER_ARC) routeLine(WIRING_CORNER_FREEANGLE)
`);
const edits = words(`
  undo redo copy cut paste copySpecial copyToSvg copyToPng duplicateToCursor duplicateToOtherLayer
  MOVE_BY_CENTER_POINT MOVE_BY_ORIGIN_POINT MOVE_BY_REFERENCE_POINT MOVE_SEQUENTIAL delete delete-target
  mergeAsClosedLine dispersedAsIndependentLine EDIT_BOUNDARY Split avoidSlots avoidPads editArray
  boolIntersection boolAggregate boolSubtraction boolExclusive boolSplit editTable convertToBoard convertToLineFromBoard
  clearErrors toggleRealTimeDRC editTag insertImage pcbOptimizedPath removeLoop unrouteClearConnect unrouteClearNetwork
  groupSelected joinGroup removeFromGroup reuseLayoutRoute ungroupSelected ungroupAllEmpty set-attr-text-position
  swapLocation flip2OppositeSide absoluteOffset relativeOffset align_left align_right align_top align_bottom
  checkIfSelectAlignRefObject align_horizontal_center align_vertical_center checkIfSelectAlignRefObjectForCenters align_grid
  distribute_horizontal_equidistant distribute_vertical_equidistant distribute_left_side_edge_equidistant
  distribute_top_side_edge_equidistant distribute_horizontal_by_center_distance distribute_vertical_by_center_distance
  distribute_horizontal_by_edges_distance distribute_vertical_by_edges_distance distribute component_distribute_by_region
  rotate_left rotate_right rotate_ccw rotate_reference_point fliph flipv fliph_reference_point flipv_reference_point
  raise_one_level lower_one_level bring_to_front send_to_back teardrop connectPads Swap PinSwap DifferentialPairSwap
  ref_designator_annotate placeTransfer repeat importChangesFromSch importChangesFromPcb
  new_project new_board new_schematic new_page new_PCB new_Panel new_Simulation new_library new_device
  new_footprint new_3D_model new_Sim_Model new_CBB docSaveAsLocal projectSaveAsLocal bsSaveAsLocal
  selectedBSSaveAsLocal backup backup_project projectsBackup importDXF importEDAPro importSpecctraSession
  importNetlist PickAndPlaceFile printPDF importFile(easyeda) importFile(altium) importFile(allegro_orcad)
  importFile(eagle) importFile(kicad) importFile(pads) importFile(protel) importFile(ltspice) importFile(disa-4001)
  pcb_fabrication pcb_export_coordinate_file exportBOM pcb_IPC-D-356A pcb_odb++ exportInteractiveBOM
  exportFlyingProbeFile export3DFile export3DShellFile exportTestPointReport export(filePdf) export(fileImage)
  export(fileSVG) exportNetlist export(altium) export(pads) exportSpecctraFile export(disa-4001) export(SimulationList)
`);
function effect(cmd: string) {
  if (view.has(cmd)) return 'view';
  if (dialogs.has(cmd) || /^commonButtonsSetting\([A-Z_]+\)$/.test(cmd)) return 'dialog';
  if (tools.has(cmd) || /^(draw|drawpartition|place_part|place_special_part|place_shortcut_device)\([a-zA-Z0-9_]+\)$/.test(cmd)) return 'tool';
  if (edits.has(cmd) || /^CONVERT_TO_[A-Z0-9_]+$/.test(cmd)) return 'edit';
  return 'unavailable';
}

function flag(value: Flag | undefined) {
  if (value === undefined) return false;
  try {
    const result = typeof value === 'function' ? value() : value;
    return result !== false && result !== undefined;
  } catch { return true; }
}

// Read the mounted controls on every call. Never assume a translated caption,
// generated CSS class or a previously enumerated command is still applicable.
function fiber(element: Element) {
  const key = Object.keys(element).find(k => k.startsWith('__reactFiber$'));
  return key ? (element as unknown as Record<string, Fiber>)[key] : undefined;
}

function catalogue(mode: string) {
  const { document, gVars } = editorUi();
  const entries = new Map<string, Entry>();
  const actions = new Map<string, Item>();
  const label = (text: string) => {
    try { return gVars.translate?.(text) || text; } catch { return text; }
  };
  function add(item: Item, path: string[], source: Source, disabled: boolean) {
    const cmd = item.command;
    if (typeof cmd !== 'string' || !cmd || cmd.startsWith('__')) return;
    const title = (typeof item.title === 'string' ? item.title : item.title?.value) || item.id || cmd;
    const kind = effect(cmd);
    const previous = entries.get(cmd);
    if (previous && (source === 'toolbar' || !previous.disabled || disabled)) return;
    entries.set(cmd, {command: cmd, title, label: label(title), path, source, disabled, effect: kind,
      runnable: !disabled && kind !== 'unavailable', requiresConfirmation: kind === 'edit'});
    actions.set(cmd, item);
  }
  function visit(menu: Menu, path: string[], source: Source, parentDisabled = false) {
    if (!Array.isArray(menu?.defaultConfig) || path.length > 8) return;
    const ids = menu.modeConfig?.[mode];
    for (const item of menu.defaultConfig) {
      if (!item || (Array.isArray(ids) && !ids.includes(item.id)) || flag(item.isHide)) continue;
      const disabled = parentDisabled || flag(item.disable);
      add(item, path, source, disabled);
      if (item.children) visit(item.children, [...path, label(item.id || '')], source, disabled);
    }
  }
  let matched = false;
  for (const element of Array.from(document.querySelectorAll('#top-bar-react [data-test]'))) {
    let node = fiber(element);
    while (node && !node.memoizedProps?.menuConfig) node = node.return;
    if (!node) continue;
    const props = [node.memoizedProps, node.alternate?.memoizedProps].find(p => p?.menuMode === mode);
    if (!props?.menuConfig?.menuId?.startsWith('mm-common-')) continue;
    matched = true;
    visit(props.menuConfig, [label(element.getAttribute('data-test') || '')], 'menu');
  }
  if (!matched) unavailable('找不到与当前文档类型匹配的菜单');
  for (const element of Array.from(document.querySelectorAll('#toolbar-bottom [data-name]'))) {
    const props = fiber(element)?.child?.memoizedProps;
    const path = [label('Toolbar'), label(element.getAttribute('data-name') || '')];
    if (props?.menuItems) visit(props.menuItems, path, 'toolbar');
    const item = props?.props;
    if (item && !flag(item.isHide)) add(item, path, 'toolbar', flag(item.disable));
  }
  if (!entries.size) unavailable('未识别到前端命令');
  return { entries, actions };
}

function required(fields: Fields, key: string) {
  const value = fields[key];
  if (typeof value !== 'string' || !value.trim()) throw new BoardAccessError('INVALID_INPUT', key + ' 须为非空字符串。');
  return value;
}

async function context(api: EDA, fields: Fields) {
  const projectId = required(fields, 'projectId');
  const documentId = required(fields, 'documentId');
  const { active } = await listEditorPages(api, projectId);
  if (!active || active.documentId !== documentId) throw new BoardAccessError('DOCUMENT_CHANGED', '当前活动文档与请求不符。');
  return { projectId, documentId, tabId: active.tabId, documentType: active.documentType };
}

export async function listEditorCommands(api: EDA, fields: Fields) {
  const offset = fields.offset === undefined ? 0 : fields.offset;
  const limit = fields.limit === undefined ? 50 : fields.limit;
  const query = fields.query === undefined ? '' : required(fields, 'query').trim().toLowerCase();
  if (typeof offset !== 'number' || !Number.isSafeInteger(offset) || offset < 0 ||
      typeof limit !== 'number' || !Number.isSafeInteger(limit) || limit < 1 || limit > 100 || query.length > 128) {
    throw new BoardAccessError('INVALID_INPUT', 'offset 为非负整数，limit 为 1–100，query 最长 128 字符。');
  }
  const target = await context(api, fields);
  const { entries } = catalogue(modes[target.documentType]);
  const results = [...entries.values()].filter(row => [row.command, row.title, row.label, ...row.path]
    .some(s => s.toLowerCase().includes(query)));
  const commands = results.slice(offset, offset + limit);
  const next = offset + commands.length;
  return { ...target, total: results.length, runnableCount: results.filter(c => c.runnable).length,
    commands, hasMore: next < results.length, nextOffset: next < results.length ? next : null };
}

export async function runEditorCommand(api: EDA, fields: Fields) {
  const command = required(fields, 'command');
  const target = await context(api, fields);
  if (target.documentType === 3) {
    const board = await pcbBridge(api, target.documentId);
    const scene = await board.rpc('getPcbScene', '');
    if (!Array.isArray(scene) || scene.length !== 1 || ![2, 3].includes(scene[0])) {
      throw new BoardAccessError('EDITOR_BUSY', '当前 PCB 正在交互或状态未知，请先核对画布。');
    }
  }
  if ((await context(api, fields)).tabId !== target.tabId) throw new BoardAccessError('DOCUMENT_CHANGED', '活动标签已改变。');
  const { document, gVars } = editorUi();
  ensureNoDialog(document);
  const { entries, actions } = catalogue(modes[target.documentType]);
  const entry = entries.get(command);
  if (!entry?.runnable || !gVars.messageBus?.publish) {
    throw new BoardAccessError('COMMAND_UNAVAILABLE', '当前菜单无此命令、按钮已禁用或未开放，请重新调用 listEditorCommands。');
  }
  if (entry.requiresConfirmation && fields.confirm !== command) {
    throw new BoardAccessError('CONFIRM_EDIT', '操作可能影响文档、文件或剪贴板，核对授权和选区后将 confirm 设为同一 command。');
  }
  // The UI owns arguments (e.g. conversion type). Never forward arbitrary
  // caller data or synthesize clicks on hidden HTML/extension callbacks.
  gVars.messageBus.publish('doCommand_ui', [command, actions.get(command)?.args]);
  return { ...target, command, effect: entry.effect, state: 'dispatched', verified: false,
    guidance: '已发出前端命令。对话框、交互工具或编辑结果需另行回读，未确认完成或保存。' };
}
