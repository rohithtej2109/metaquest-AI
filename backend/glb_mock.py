"""Pure-Python glTF 2.0 (.glb) generator for MOCK_3D_MODE=true (no GPU, no bpy)."""

import json
import math
import os
import struct
from typing import Optional


COLOR_MAP = {
    "red": [0.88, 0.22, 0.22, 1.0],
    "blue": [0.22, 0.52, 0.95, 1.0],
    "green": [0.16, 0.72, 0.34, 1.0],
    "yellow": [0.96, 0.80, 0.16, 1.0],
    "orange": [0.96, 0.48, 0.12, 1.0],
    "purple": [0.58, 0.25, 0.86, 1.0],
    "pink": [0.95, 0.45, 0.70, 1.0],
    "cyan": [0.16, 0.82, 0.92, 1.0],
    "teal": [0.10, 0.70, 0.65, 1.0],
    "white": [0.94, 0.96, 0.98, 1.0],
    "black": [0.14, 0.16, 0.20, 1.0],
    "gray": [0.55, 0.60, 0.66, 1.0],
    "grey": [0.55, 0.60, 0.66, 1.0],
    "brown": [0.48, 0.30, 0.16, 1.0],
    "wood": [0.56, 0.36, 0.20, 1.0],
    "gold": [0.96, 0.78, 0.14, 1.0],
    "silver": [0.76, 0.80, 0.85, 1.0],
}


def _color_from_prompt(prompt: str, fallback: list[float]) -> list[float]:
    lower = prompt.lower()
    for name, rgba in COLOR_MAP.items():
        if f" {name} " in f" {lower} ":
            return rgba
    return fallback


def _box_mesh(cx: float, cy: float, cz: float, sx: float, sy: float, sz: float) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]], list[int]]:
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    faces = [
        # (normal, 4 corners)
        ((0, 0, 1), [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]),
        ((0, 0, -1), [(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz)]),
        ((1, 0, 0), [(hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz)]),
        ((-1, 0, 0), [(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)]),
        ((0, 1, 0), [(-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz)]),
        ((0, -1, 0), [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)]),
    ]
    verts, norms, idx = [], [], []
    for n, corners in faces:
        base = len(verts)
        for vx, vy, vz in corners:
            verts.append((cx + vx, cy + vy, cz + vz))
            norms.append(n)
        idx.extend([base, base + 1, base + 2, base, base + 2, base + 3])
    return verts, norms, idx


def _cone_mesh(cx: float, cy: float, cz: float, radius: float, height: float, segs: int = 16) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]], list[int]]:
    verts, norms, idx = [], [], []
    hy = height * 0.5
    apex = (cx, cy + hy, cz)
    bottom_center = (cx, cy - hy, cz)
    for i in range(segs):
        a0 = 2.0 * math.pi * i / segs
        a1 = 2.0 * math.pi * (i + 1) / segs
        p0 = (cx + radius * math.cos(a0), cy - hy, cz + radius * math.sin(a0))
        p1 = (cx + radius * math.cos(a1), cy - hy, cz + radius * math.sin(a1))
        # Side normal approximation
        am = 0.5 * (a0 + a1)
        nx, nz = math.cos(am), math.sin(am)
        ln = math.hypot(nx, 0.5, nz) or 1.0
        sn = (nx / ln, 0.5 / ln, nz / ln)
        b = len(verts)
        verts.extend([apex, p1, p0])
        norms.extend([sn, sn, sn])
        idx.extend([b, b + 1, b + 2])
        bb = len(verts)
        verts.extend([bottom_center, p0, p1])
        norms.extend([(0, -1, 0)] * 3)
        idx.extend([bb, bb + 1, bb + 2])
    return verts, norms, idx


def _parts_for_prompt(prompt: str) -> list[tuple[str, tuple[float, ...], list[float]]]:
    p = prompt.lower()
    accent = _color_from_prompt(p, [0.22, 0.65, 0.96, 1.0])

    if any(w in p for w in ("car", "truck", "vehicle")):
        body = _color_from_prompt(p, [0.88, 0.22, 0.22, 1.0])
        dark = [0.15, 0.18, 0.22, 1.0]
        glass = [0.65, 0.85, 0.98, 1.0]
        return [
            ("box", (0, 0.38, 0, 1.35, 0.38, 2.4), body),
            ("box", (0, 0.72, -0.1, 1.12, 0.34, 1.25), body),
            ("box", (0, 0.72, 0.54, 1.02, 0.26, 0.08), glass),
            ("box", (-0.68, 0.2, 0.72, 0.16, 0.4, 0.4), dark),
            ("box", (0.68, 0.2, 0.72, 0.16, 0.4, 0.4), dark),
            ("box", (-0.68, 0.2, -0.72, 0.16, 0.4, 0.4), dark),
            ("box", (0.68, 0.2, -0.72, 0.16, 0.4, 0.4), dark),
        ]
    if any(w in p for w in ("tree", "pine", "oak", "plant")):
        leaves = _color_from_prompt(p, [0.14, 0.56, 0.26, 1.0])
        return [
            ("box", (0, 0.45, 0, 0.24, 0.9, 0.24), [0.46, 0.28, 0.14, 1.0]),
            ("cone", (0, 1.25, 0, 0.68, 1.0), leaves),
            ("cone", (0, 1.80, 0, 0.50, 0.85), leaves),
            ("cone", (0, 2.25, 0, 0.32, 0.65), leaves),
        ]
    if any(w in p for w in ("sofa", "couch")):
        c = _color_from_prompt(p, [0.30, 0.40, 0.55, 1.0])
        return [
            ("box", (0, 0.22, 0, 1.8, 0.28, 0.82), c),
            ("box", (0, 0.60, -0.32, 1.8, 0.52, 0.18), c),
            ("box", (-0.81, 0.42, 0, 0.18, 0.42, 0.82), c),
            ("box", (0.81, 0.42, 0, 0.18, 0.42, 0.82), c),
        ]
    if any(w in p for w in ("rocket", "spaceship")):
        return [
            ("box", (0, 0.95, 0, 0.5, 1.4, 0.5), accent),
            ("cone", (0, 1.95, 0, 0.34, 0.68), [0.90, 0.24, 0.24, 1.0]),
            ("box", (-0.36, 0.35, 0, 0.24, 0.45, 0.08), [0.90, 0.24, 0.24, 1.0]),
            ("box", (0.36, 0.35, 0, 0.24, 0.45, 0.08), [0.90, 0.24, 0.24, 1.0]),
        ]
    if any(w in p for w in ("house", "cabin", "building")):
        return [
            ("box", (0, 0.65, 0, 1.7, 1.3, 1.5), accent),
            ("cone", (0, 1.72, 0, 1.25, 0.85), [0.72, 0.18, 0.18, 1.0]),
            ("box", (0, 0.42, 0.76, 0.4, 0.84, 0.06), [0.46, 0.28, 0.14, 1.0]),
        ]
    if any(w in p for w in ("bookshelf", "shelf")):
        wood = _color_from_prompt(p, [0.52, 0.32, 0.16, 1.0])
        return [
            ("box", (-0.52, 0.85, 0, 0.06, 1.7, 0.38), wood),
            ("box", (0.52, 0.85, 0, 0.06, 1.7, 0.38), wood),
            ("box", (0, 0.85, -0.17, 1.1, 1.7, 0.04), wood),
            ("box", (0, 0.05, 0, 1.06, 0.05, 0.36), wood),
            ("box", (0, 0.58, 0, 1.06, 0.05, 0.36), wood),
            ("box", (0, 1.12, 0, 1.06, 0.05, 0.36), wood),
            ("box", (0, 1.67, 0, 1.1, 0.06, 0.38), wood),
        ]

    # Stylized multi-part sculpture fallback for any arbitrary prompt
    return [
        ("box", (0, 0.06, 0, 0.78, 0.12, 0.78), [0.24, 0.28, 0.36, 1.0]),
        ("box", (0, 0.52, 0, 0.56, 0.80, 0.56), accent),
        ("cone", (0, 1.18, 0, 0.36, 0.52), [0.92, 0.95, 0.98, 1.0]),
    ]


def write_mock_glb(prompt: str, output_path: str) -> str:
    """Build and write a valid binary glTF 2.0 (.glb) file for the given prompt."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    parts = _parts_for_prompt(prompt)

    bin_buf = bytearray()
    buffer_views = []
    accessors = []
    materials = []
    primitives = []

    for mat_idx, (shape, geom, rgba) in enumerate(parts):
        if shape == "cone":
            verts, norms, indices = _cone_mesh(*geom)
        else:
            verts, norms, indices = _box_mesh(*geom)

        pos_bytes = b"".join(struct.pack("<fff", *v) for v in verts)
        norm_bytes = b"".join(struct.pack("<fff", *n) for n in norms)
        idx_bytes = b"".join(struct.pack("<H", i) for i in indices)
        while len(idx_bytes) % 4 != 0:
            idx_bytes += b"\x00"

        xs = [v[0] for v in verts]
        ys = [v[1] for v in verts]
        zs = [v[2] for v in verts]

        pos_offset = len(bin_buf)
        bin_buf.extend(pos_bytes)
        norm_offset = len(bin_buf)
        bin_buf.extend(norm_bytes)
        idx_offset = len(bin_buf)
        bin_buf.extend(idx_bytes)

        pos_bv = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": pos_offset, "byteLength": len(pos_bytes), "target": 34962})
        norm_bv = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": norm_offset, "byteLength": len(norm_bytes), "target": 34962})
        idx_bv = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": idx_offset, "byteLength": len(indices) * 2, "target": 34963})

        pos_acc = len(accessors)
        accessors.append({
            "bufferView": pos_bv,
            "componentType": 5126,
            "count": len(verts),
            "type": "VEC3",
            "min": [min(xs), min(ys), min(zs)],
            "max": [max(xs), max(ys), max(zs)],
        })
        norm_acc = len(accessors)
        accessors.append({"bufferView": norm_bv, "componentType": 5126, "count": len(norms), "type": "VEC3"})
        idx_acc = len(accessors)
        accessors.append({"bufferView": idx_bv, "componentType": 5123, "count": len(indices), "type": "SCALAR"})

        materials.append({
            "pbrMetallicRoughness": {
                "baseColorFactor": rgba,
                "metallicFactor": 0.15,
                "roughnessFactor": 0.55,
            }
        })
        primitives.append({
            "attributes": {"POSITION": pos_acc, "NORMAL": norm_acc},
            "indices": idx_acc,
            "material": mat_idx,
        })

    while len(bin_buf) % 4 != 0:
        bin_buf.extend(b"\x00")

    gltf = {
        "asset": {"version": "2.0", "generator": "SpeechTo3D-XR-MockGLB"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": prompt[:40]}],
        "meshes": [{"primitives": primitives}],
        "materials": materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_buf)}],
    }

    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_length = 12 + 8 + len(json_bytes) + 8 + len(bin_buf)
    header = struct.pack("<III", 0x46546C67, 2, total_length)
    json_chunk = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes
    bin_chunk = struct.pack("<II", len(bin_buf), 0x004E4942) + bytes(bin_buf)

    with open(output_path, "wb") as f:
        f.write(header + json_chunk + bin_chunk)

    return output_path
