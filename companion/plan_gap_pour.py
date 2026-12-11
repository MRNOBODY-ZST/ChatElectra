"""Archive and measure the current routing candidate's two manufacturing plots."""
import json
from hashlib import sha256
import sys
from uuid import uuid4

from workbench_pour import capture_root
from capture_pour_clearance import publish_capture
from preview_gap_pour import preview_gap
from gerber_drawing_signature import drawing_signature
from gerber_rect_pad import rectangular_flashes, pad_clearance


def plan_measurement(capture, root, pads, clearance_mil):
    gap = capture["gap"]
    capture_id = uuid4().hex
    folder = root / capture_id
    publish_capture(folder, capture)
    review = preview_gap(folder, board_id=capture["boardId"], design_sha256=capture["designSha256"],
                         net=gap["net"], start_id=gap["startId"], end_id=gap["endId"],
                         pour_net=capture["pourNet"], additional_pour_nets=capture["additionalPourNets"])
    review["captureId"] = capture_id
    if review["status"] == "bounded":
        # Independent exports of one board renumber tools and timestamp their headers.
        signatures = {}
        for name, raw_sha in review["gerberSha256"].items():
            data = (folder / name).read_bytes()
            if sha256(data).hexdigest() != raw_sha:
                raise ValueError("Gerber changed after gap review")
            signatures[name] = drawing_signature(data)["sha256"]
            if name=="bottom-full.gbl":
                flashes=rectangular_flashes(data.decode("ascii").splitlines())
                review["registeredPads"]=[w for item in pads
                                          if (w := pad_clearance(item,flashes,gap,clearance_mil))]
        review["plotContentsSha256"] = signatures
    return review


if __name__ == "__main__":
    request=json.load(sys.stdin.buffer)
    print(json.dumps(plan_measurement(request["capture"], capture_root(), request["pads"], request["clearanceMil"]), ensure_ascii=True))
