"""Create two independently coded, offline review forms from native project captures."""
import argparse
import base64
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from secrets import SystemRandom, token_hex

from PIL import Image


HERE=Path(__file__).resolve().parent
CASES={
    "eco-4l": {
        "folder":"eco-4l/bank","files":{"source-board":"source-board.png","north-east":"north-east.png","south-east":"south-east.png"},
        "viewport":(737,402),"clips":{"board":(238,21,519,361),"detail":(238,285,365,351)},
        "title":"四层接口板 · 独立观感评阅","detail":"UART 局部",
    },
    "mcu-2l": {
        "folder":"mcu-2l/layout-pair",
        "files":{"source":"source.png","reference":"reference/after.png","alternate":"alternate/after.png"},
        "context":"source","viewport":(737,608),
        "clips":{"board":(78,24,680,563),"detail":(112,222,447,484)},
        "title":"两层 MCU 板 · 独立观感评阅","detail":"MCU 至左侧接口局部",
    },
}


def prepare(output, case):
    spec=CASES[case]
    output.mkdir(parents=True,exist_ok=False)
    template=(HERE/"reviewer.template.html").read_text(encoding="utf8")
    intent=(HERE/f"intent-{case}.html").read_text(encoding="utf8").strip()
    template=template.replace("__TITLE__",spec["title"]).replace("__INTENT__",intent)
    template=template.replace("__DETAIL__",json.dumps(spec["detail"],ensure_ascii=False))
    encoded={}
    hashes={}
    for name,filename in spec["files"].items():
        path=HERE.parents[1]/"tests/cases"/spec["folder"]/filename
        hashes[name]=sha256(path.read_bytes()).hexdigest()
        with Image.open(path) as image:
            if image.size!=spec["viewport"]:
                raise ValueError("Viewport changed; reselect identical crops")
            encoded[name]={}
            for label,box in spec["clips"].items():
                stream=BytesIO()
                image.convert("RGB").crop(box).save(stream,format="PNG")
                encoded[name][label]="data:image/png;base64,"+base64.b64encode(stream.getvalue()).decode()
    context=spec.get("context")
    context_html=""
    if context:
        context_html=('<details><summary>查看初始板（仅供定位）</summary>'
            +'<img style="max-width:100%" alt="初始板固定器件、通道和飞线" src="'+encoded[context]["board"]+'"></details>')
    first=[name for name in encoded if name!=context]
    template=template.replace("__CONTEXT__",context_html).replace("__COLS__",str(len(first)))
    template=template.replace("__COUNT__",str(len(first)))
    SystemRandom().shuffle(first)
    second=first[1:]+first[:1]
    key={"case":case,"sourceSha256":hashes,"cropPixels":spec["clips"],"forms":{}}
    if context:
        key["contextImages"]=[context]
    for i,order in enumerate((first,second),1):
        packet_id=token_hex(6)
        codes=dict(zip(("K","M","T"),order))
        packet={"id":packet_id,"samples":[{"code":c,**encoded[n]} for c,n in codes.items()]}
        file=f"reviewer-{i}.html"
        result=template.replace("__PACKET__",json.dumps(packet,separators=(",",":")))
        (output/file).write_text(result,encoding="utf8",newline="\n")
        key["forms"][packet_id]={"file":file,"mapping":codes,"sha256":sha256((output/file).read_bytes()).hexdigest()}
    (output/"organizer-key.json").write_text(json.dumps(key,indent=2)+"\n",encoding="utf8",newline="\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path,help="New output folder")
    parser.add_argument("--case",choices=CASES,default="eco-4l")
    args=parser.parse_args()
    prepare(args.output,args.case)
