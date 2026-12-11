"""Stable command signature for LCEDA bottom Gerbers from independent exports."""

from hashlib import sha256
import json
import re


def drawing_signature(plot: bytes) -> dict:
    """Preserve every plot command and macro, resolving only aperture selection and build time."""
    apertures = {}
    used = set()
    commands = []
    timestamps = 0
    for line in plot.decode("ascii").rstrip("\r\n").splitlines():
        if re.fullmatch(r"G04 EasyEDA Pro v[0-9.]+, [0-9 :\-]+\*", line):
            timestamps += 1
        elif m := re.fullmatch(r"%ADD([1-9]\d+)([^*]+)\*%", line):
            if m[1] in apertures:
                raise ValueError("Redefined aperture")
            apertures[m[1]] = m[2]
        elif m := re.fullmatch(r"(?:G54)?D([1-9]\d+)\*", line):
            used.add(m[1])
            if m[1] not in apertures:
                raise ValueError("Selected undefined aperture")
            commands.append(["select", apertures[m[1]]])
        else:
            if re.search(r"D[1-9]\d+", line) or line.startswith(("%ADD", "%AB")):
                raise ValueError("Unrecognized aperture use or definition")
            commands.append(["verbatim", line])
    if timestamps != 1 or not used or not commands or commands[-1] != ["verbatim", "M02*"]:
        raise ValueError("Incomplete LCEDA copper plot")
    encoded = json.dumps(commands, separators=(",", ":")).encode()
    return {
        "commandCount": len(commands),
        "sha256": sha256(encoded).hexdigest(),
        "unusedDefinitions": {code: definition for code, definition in apertures.items() if code not in used},
    }
