"""Create two independently coded, offline review forms from native case B captures."""
import argparse
import base64
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from secrets import SystemRandom, token_hex

from PIL import Image


HERE=Path(__file__).resolve().parent
SOURCE=HERE.parents[1]/"tests/cases/eco-4l/bank"
CLIPS={"board":(238,21,519,361),"detail":(238,285,365,351)}


def prepare(output):
    output.mkdir(parents=True,exist_ok=False)
    template=(HERE/"reviewer.template.html").read_text(encoding="utf8")
    encoded={}
    hashes={}
    for name in ("source-board","north-east","south-east"):
        path=SOURCE/(name+".png")
        hashes[name]=sha256(path.read_bytes()).hexdigest()
        with Image.open(path) as image:
            if image.size!=(737,402):
                raise ValueError("Viewport changed; reselect identical crops")
            encoded[name]={}
            for label,box in CLIPS.items():
                stream=BytesIO()
                image.convert("RGB").crop(box).save(stream,format="PNG")
                encoded[name][label]="data:image/png;base64,"+base64.b64encode(stream.getvalue()).decode()
    first=list(encoded)
    SystemRandom().shuffle(first)
    second=first[1:]+first[:1]
    key={"sourceSha256":hashes,"cropPixels":CLIPS,"forms":{}}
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
    prepare(parser.parse_args().output)
