"""The file format of a square of land, read by studio/survey/squares.mjs.

A file is "VSQ1", the length of a JSON header, the header, then blocks of bytes. The header says where each block is.
Meshes and lists are gzipped. Numbers in them are stored as differences, low bytes first and high bytes after, which
packs far better than the numbers themselves.
"""

import gzip
import json
import struct

import numpy as np


def zigzag(values):
    values = values.astype(np.int64)
    return np.where(values < 0, -2 * values - 1, 2 * values)


def planes(values, width):
    """Unsigned numbers as `width` runs of bytes, lowest first."""
    values = values.astype(np.uint64)
    return b"".join(((values >> np.uint64(8 * k)) & np.uint64(255)).astype(np.uint8).tobytes() for k in range(width))


def deltas(column, width=2):
    """Differences from one number to the next. They wrap round, so that any step fits in the bytes."""
    half = 1 << (8 * width - 1)
    steps = np.diff(np.asarray(column, np.int64), prepend=0)
    return planes(zigzag((steps + half) % (2 * half) - half), width)


def mesh_block(q, y, normals, faces, wide):
    """q: points in storage units, y: height units, normals: two signed bytes, faces: three point numbers each."""
    highest = np.maximum.accumulate(np.r_[-1, faces.ravel()])[:-1]
    code = highest + 1 - faces.ravel()  # 0 for a new point
    return b"".join(
        [
            deltas(q[:, 0], 3 if wide else 2),
            deltas(q[:, 1], 3 if wide else 2),
            deltas(y, 3),
            deltas(normals[:, 0], 2),
            deltas(normals[:, 1], 2),
            planes(code, 3),
        ]
    )


def squeeze(data):
    return gzip.compress(bytes(data), compresslevel=9, mtime=0)


def container(header, blocks):
    """blocks: {name: bytes}"""
    where, at = {}, 0
    for name, data in blocks.items():
        where[name] = [at, len(data)]
        at += len(data)
    head = json.dumps({**header, "blocks": where}, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    return b"VSQ1" + struct.pack("<I", len(head)) + head + b"".join(blocks.values())
