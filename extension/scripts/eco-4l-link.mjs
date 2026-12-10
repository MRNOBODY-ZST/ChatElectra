// LCEDA Pro 4.1.128 serializes components under Unique ID and pins under pinInfoMap.
export function netlistSignature(document) {
  if(!document?.components || Array.isArray(document.components))throw Error('native netlist dictionary unavailable');
  return Object.entries(document.components).map(([uid,component])=>{
    const props=component.props;
    if(!uid || uid!==props['Unique ID'] || !props.Designator || !component.pinInfoMap)throw Error('invalid native component identity');
    const pins=Object.entries(component.pinInfoMap).map(([number,p])=>{
      if(!number || String(p.number)!==number || !p.net)throw Error('incomplete mapped pin on '+props.Designator);
      return [number,p.net];
    }).sort(([a],[b])=>a.localeCompare(b));
    return {uid,ref:props.Designator,part:props['Manufacturer Part'],footprint:props.FootprintName,pins};
  }).sort((a,b)=>a.ref.localeCompare(b.ref));
}
