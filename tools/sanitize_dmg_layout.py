#!/usr/bin/env python3
"""Remove machine identifiers from the Finder layout of the disk image.

Finder records a bookmark of the background picture (the ``pBBk`` record) that
identifies the recording Mac, and leaves stale copies of it in free space. The
alias kept in the view options already locates the picture, so the record is
removed and every unused byte is cleared. Only the single-node layout written
for a disk image window is supported; anything else is rejected.
"""
from __future__ import annotations

from pathlib import Path
import struct
import sys

PAGE_SIZE = 0x1000
FIXED_VALUES = {b"long": 4, b"shor": 4, b"bool": 1, b"type": 4, b"comp": 8, b"dutc": 8}


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from(">I", data, offset)[0]


def _blocks(data: bytes) -> list[tuple[int, int]]:
    """Return (file offset, size) of every allocated block."""
    if data[:8] != b"\x00\x00\x00\x01Bud1" or _u32(data, 8) != _u32(data, 16):
        raise ValueError("Not a Finder layout file")
    info = _u32(data, 8) + 4
    addresses = [_u32(data, info + 8 + 4 * index) for index in range(_u32(data, info))]
    return [((address & ~0x1F) + 4, 1 << (address & 0x1F)) for address in addresses]


def _info_length(data: bytes) -> int:
    """Return the used length of the allocator block: addresses, names, free lists."""
    start = _u32(data, 8) + 4
    position = start + 8 + 4 * 256 * -(-_u32(data, start) // 256)
    entries = _u32(data, position)
    position += 4
    for _ in range(entries):
        position += 1 + data[position] + 4
    for _ in range(32):
        position += 4 + 4 * _u32(data, position)
    return position - start


def _superblock(data: bytes, blocks: list[tuple[int, int]]) -> tuple[int, int]:
    """Return the offsets of the tree header and of its single leaf node."""
    info_offset = _u32(data, 8) + 4
    marker = data.index(b"\x04DSDB", info_offset)
    header = blocks[_u32(data, marker + 5)][0]
    root, levels, nodes, page_size = (_u32(data, header + 4 * index) for index in (0, 1, 3, 4))
    if levels != 0 or nodes != 1 or page_size != PAGE_SIZE:
        raise ValueError("Unsupported multi-node Finder layout")
    return header, blocks[root][0]


def records(data: bytes) -> list[tuple[str, bytes, bytes]]:
    """Return (file name, record id, raw bytes) for each record."""
    node = _superblock(data, _blocks(data))[1]
    if _u32(data, node) != 0:
        raise ValueError("Unsupported internal node")
    position, result = node + 8, []
    for _ in range(_u32(data, node + 4)):
        start = position
        length = 2 * _u32(data, position)
        file_name = data[position + 4:position + 4 + length].decode("utf-16-be")
        position += 4 + length
        record, kind = data[position:position + 4], data[position + 4:position + 8]
        position += 8
        if kind == b"blob":
            position += 4 + _u32(data, position)
        elif kind == b"ustr":
            position += 4 + 2 * _u32(data, position)
        else:
            position += FIXED_VALUES[kind]
        result.append((file_name, record, data[start:position]))
    return result


def sanitize(data: bytes) -> bytes:
    blocks = _blocks(data)
    header, node = _superblock(data, blocks)
    kept = [entry[2] for entry in records(data) if entry[1] != b"pBBk"]
    body = struct.pack(">II", 0, len(kept)) + b"".join(kept)
    node_size = next(size for offset, size in blocks if offset == node)
    if len(body) > node_size:
        raise ValueError("Finder layout node overflow")
    # Start from zeros and copy only what the format uses.
    result = bytearray(len(data))
    result[:36] = data[:36]
    info_offset, info_length = _u32(data, 8) + 4, _info_length(data)
    result[info_offset:info_offset + info_length] = data[info_offset:info_offset + info_length]
    result[header:header + 20] = data[header:header + 20]
    struct.pack_into(">I", result, header + 8, len(kept))
    result[node:node + len(body)] = body
    return bytes(result)


def main(arguments: list[str] | None = None) -> int:
    source, destination = (Path(value) for value in (arguments or sys.argv[1:]))
    destination.write_bytes(sanitize(source.read_bytes()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
