"""Check whether LCEDA's named two-net, layer-specific clearance affects the Qwiic copper fill."""

import argparse
import json
from pathlib import Path
import shutil
import tempfile

from import_live import hidden
from probe_poured import copy_native_project, directory_digest
from probe_qwiic_top_gap import (
    bound,
    candidate,
    changes,
    export,
    inventory,
    prospective,
    read_stage,
    refill,
    run,
    summary,
    write_json,
)
from review_qwiic_pair_rule import review

RULE_NAME = "Qwiic_GND_ENCODER_A_top"
READ = """
const rules=(await eda.pcb_Drc.getCurrentRuleConfiguration()).config, pairs=await eda.pcb_Drc.getNetByNetRules(),
  assignments=await eda.pcb_Drc.getNetRules(), regions=await eda.pcb_Drc.getRegionRules();
return {rules,pairs,assignments,regions};"""


def rule_experiment(work, out, source_folder, board, key):
    src = work / source_folder
    p, fingerprint = copy_native_project(src, next(src.rglob("*.eprj3")), work / ("rule-" + key))
    arm = out / key
    arm.mkdir(parents=True)
    with hidden(p) as session:
        before = read_stage(work, session, board)
        rules = bound(work, session, board, READ)
        base = rules["rules"]["Spacing"]["Safe Spacing"]
        if (
            list(base) != ["safeClearance"]
            or base["safeClearance"]["unit"] != "mm"
            or rules["pairs"] != {"Safe Spacing": [], "Creepage Distance": []}
            or rules["regions"]
        ):
            raise ValueError("Unexpected baseline rule scope")
        changed = bound(
            work,
            session,
            board,
            "const key="
            + json.dumps(RULE_NAME)
            + ";"
            + """
          const rules=(await eda.pcb_Drc.getCurrentRuleConfiguration()).config;
          const set=rules.Spacing['Safe Spacing'], base=set.safeClearance;
          const custom=JSON.parse(JSON.stringify(base)), row=custom.row.indexOf('Copper/Plane Zone'), col=custom.column.indexOf('Track');
          if(row<0||col<0||custom.status!==0||Object.keys(custom.tables).join()!=='1'||
             Math.abs(custom.tables[1].content[row][col]-.1524)>1e-10)throw Error('Unexpected base spacing table');
          custom.editName=key; custom.isSetDefault=false; custom.status=1;
          custom.tables[2]=JSON.parse(JSON.stringify(custom.tables[1]));
          custom.tables[1].content[row][col]=.254;
          set[key]=custom;
          if(!await eda.pcb_Drc.overwriteCurrentRuleConfiguration(rules))throw Error('Named rule rejected');
          const pairs=await eda.pcb_Drc.getNetByNetRules();
          pairs['Safe Spacing'].push({net1:{type:'net',name:'GND'},net2:{type:'net',name:'ENCODER_A'},
              rule:'safeClearance',copperRuleName:key,planeRuleName:null});
          if(!await eda.pcb_Drc.overwriteNetByNetRules(pairs))throw Error('Pair rejected');
          return {row,col,pairs,expectedCustom:custom};""",
        )
        if not bound(work, session, board, "return await eda.pcb_Document.save();"):
            raise ValueError("Rule save rejected")
    with hidden(p) as session:
        saved = read_stage(work, session, board)
        again = bound(work, session, board, READ)
        write_json(arm / "before-config.json", rules)
        write_json(arm / "saved-config.json", again)
        write_json(arm / "assignment.json", changed)
        changes_after_rules = changes(before["recordHashes"], saved["recordHashes"])
        rebuilt = refill(work, session, board)
    with hidden(p) as session:
        end = read_stage(work, session, board)
        inv = inventory(work, session, board)
        gerber = export(work, session, board, arm)
        confirmed = read_stage(work, session, board)
        final_rules = bound(work, session, board, READ)
        if (
            end["recordHashes"] != confirmed["recordHashes"]
            or again != final_rules
            or inv != inventory(work, session, board)
        ):
            raise ValueError("Capture design or rules changed during scoped refill")
    values = {
        "baseline": summary(before),
        "afterRule": summary(saved),
        "reopened": summary(end),
        "exportWindowStable": True,
        "changedOnRule": changes_after_rules,
        "changedOnRefill": changes(saved["recordHashes"], end["recordHashes"]),
        "rebuilt": rebuilt,
        "topGround": inv,
        "gerber": gerber,
        "sourceDirectorySha256": fingerprint,
    }
    if directory_digest(src)[0] != fingerprint:
        raise ValueError("Rule experiment mutated the isolated source directory")
    if key == "masked":
        values["candidate"] = candidate(end)
    write_json(arm / "capture.json", values)
    return p, values


def trace_inventory(work, project, arm):
    saved = json.loads((arm / "capture.json").read_bytes())["reopened"]
    with hidden(project) as session:
        read = read_stage(work, session, saved["boardId"])
    if read["normalizedRecordSha256"] != saved["designSha256"]:
        raise ValueError("Reference tracks belong to a different design")
    write_json(
        arm / "target-top.json",
        {
            "boardId": saved["boardId"],
            "designSha256": saved["designSha256"],
            "net": "ENCODER_A",
            "layer": 1,
            "lines": [r for r in read["lines"] if r["net"] == "ENCODER_A" and r["layer"] == 1],
            "otherSignalLines": [
                r for r in read["lines"] if r["layer"] == 1 and r["net"] not in ("", "ENCODER_A", "GND")
            ],
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    baseline = args.output / "unscoped"
    scoped = args.output / "scoped"
    baseline.mkdir()
    scoped.mkdir()
    with tempfile.TemporaryDirectory(prefix="ce-holdout-native-") as root:
        work = Path(root)
        run(work, baseline)
        shutil.copyfile(baseline / "source.json", scoped / "source.json")
        for name in ("original", "masked"):
            read = json.loads((baseline / name / "capture.json").read_bytes())["reopened"]
            project, _ = rule_experiment(work, scoped, name, read["boardId"], name)
            trace_inventory(work, project, scoped / name)
        prospective(work, project, scoped, source_folder="rule-masked", clone_folder="rule-prospective")
        trace_inventory(work, next((work / "rule-prospective").rglob("*.eprj3")), scoped / "prospective")
    write_json(scoped / "review.json", review(scoped, baseline))
