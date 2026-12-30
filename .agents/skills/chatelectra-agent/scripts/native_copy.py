"""Project-specific identity stays on the destination. No file I/O or editor calls here."""
import hashlib
import json
from collections import Counter


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def records(source):
    if not isinstance(source, str) or not source.strip():
        raise ValueError('Empty document')
    for line in source.split('\n'):
        line = line.strip()
        if not line:
            continue
        left, sep, right = line.partition('||')
        if not sep:
            raise ValueError('Invalid native source')
        h, d = json.loads(left), json.loads(right.removesuffix('|'))
        if not isinstance(h, dict) or not isinstance(d, dict) or not h.get('type'):
            raise ValueError('Invalid native record')
        yield h, d


def split(source):
    docs = {}
    active = None
    for h, d in records(source):
        if h['type'] == 'DOCHEAD':
            name = (d['docType'], d.get('uuid', ''))
            if name in docs:
                raise ValueError('Duplicate document')
            active = docs[name] = []
        if active is None:
            raise ValueError('Missing DOCHEAD')
        active.append((h, d))
    return docs


def render(rows):
    def encode(obj):
        return json.dumps(obj, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    return ''.join(encode(h) + '||' + encode(d) + '|\n' for h, d in rows)


def canvas(rows):
    result = {}
    for h, d in rows:
        if h['type'] in {'DOCHEAD', 'META'}:
            continue
        key = (h['type'], json.dumps(h['id'], ensure_ascii=False, sort_keys=True))
        if key in result:
            raise ValueError('Duplicate primitive identity')
        result[key] = d
    return result


def compare(expected, actual):
    left, right = canvas(records(expected)), canvas(records(actual))
    changes = {}
    for key in sorted(left.keys() | right.keys()):
        if left.get(key) != right.get(key):
            changes.setdefault(key[0], []).append(key[1])
    return {'equal': not changes, 'changes': changes, 'counts': dict(Counter(t for t, _ in right))}


def prepare(source, snapshot, source_id):
    """Extract exactly one design section from a folder export, excluding library documents."""
    kind = snapshot['kind']
    if kind not in ('PCB', 'SCH_PAGE') or not source_id:
        raise ValueError('Expected PCB or SCH_PAGE')
    if digest(snapshot['source']) != snapshot['sha256']:
        raise ValueError('Stale snapshot')
    documents = split(source)
    rows = documents.get((kind, source_id))
    if not rows or source_id == snapshot['documentId']:
        raise ValueError('Source document identity mismatch')
    dest = split(snapshot['source'])
    if len(dest) != 1:
        raise ValueError('Target must be a single document')
    (dtype, target), current = next(iter(dest.items()))
    if dtype != kind or target not in ('', snapshot['documentId']):
        raise ValueError('Target document identity mismatch')
    # Keep the destination's own header, title and Board / schematic association.
    new = [current[0]] + [(h,d) for h,d in rows[1:] if h['type'] != 'META']
    new.extend((h,d) for h,d in current[1:] if h['type'] == 'META')
    result = render(new)
    if not compare(render(rows), result)['equal']:
        raise ValueError('Source primitive mismatch')
    return {'projectId': snapshot['projectId'], 'documentId': snapshot['documentId'],
            'expected': snapshot.get('guard', snapshot['sha256']), 'source': result}
