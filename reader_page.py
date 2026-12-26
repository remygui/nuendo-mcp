"""Read-only paging of Reader mixer channels. Never send MIDI bank commands."""
import hashlib
import json


def mixer_page(snapshot, page=0, size=32, expected_layout=None):
    if type(page) is not int or page < 0 or type(size) is not int or not 1 <= size <= 64:
        raise ValueError('page >= 0 and size 1..64 must be integers')
    rows = snapshot['channels']
    ids = [row['id'] for row in rows]
    if not all(ids) or len(set(ids)) != len(rows):
        raise ValueError('missing or duplicate channel IDs')
    layout = hashlib.sha256(json.dumps([(r['id'],r['track']) for r in rows]).encode()).hexdigest()
    if expected_layout is not None and expected_layout != layout:
        raise ValueError('channel layout changed; restart at page 0')
    start = page * size
    if page and start >= len(rows):
        raise ValueError('page out of range')
    return dict(page=page,size=size,total=len(rows),layout=layout,
                more=start+size<len(rows),channels=rows[start:start+size])
