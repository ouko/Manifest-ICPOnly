import hashlib
import json


def audit_entry_hash(prev_hash, seq, ts, actor, event):
    digest = hashlib.sha256()
    for value in (prev_hash, str(seq), str(ts), actor, event):
        digest.update(value.encode("utf-8"))
        digest.update(b"\x00")
    return digest.hexdigest()


def canonical_entry(entry):
    return json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def merkle_root(entries):
    if not entries:
        raise ValueError("cannot anchor an empty segment")
    level = [hashlib.sha256(b"\x00" + canonical_entry(entry)).digest() for entry in entries]
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [
            hashlib.sha256(b"\x01" + level[index] + level[index + 1]).digest()
            for index in range(0, len(level), 2)
        ]
    return level[0].hex()
