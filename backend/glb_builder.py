"""Pure-Python multi-node PBR glTF 2.0 (.glb) compiler supporting rotated 3D primitives and materials."""

import json
import math
import os
import struct
from typing import Any


COLOR_MAP: dict[str, list[float]] = {
    "red": [0.88, 0.20, 0.20, 1.0],
    "crimson": [0.75, 0.10, 0.16, 1.0],
    "blue": [0.18, 0.48, 0.94, 1.0],
    "navy": [0.10, 0.18, 0.42, 1.0],
    "green": [0.16, 0.68, 0.30, 1.0],
    "olive": [0.34, 0.44, 0.20, 1.0],
    "yellow": [0.96, 0.78, 0.12, 1.0],
    "orange": [0.96, 0.46, 0.10, 1.0],
    "purple": [0.56, 0.22, 0.84, 1.0],
    "pink": [0.94, 0.42, 0.68, 1.0],
    "cyan": [0.14, 0.78, 0.94, 1.0],
    "teal": [0.08, 0.64, 0.60, 1.0],
    "white": [0.94, 0.96, 0.98, 1.0],
    "black": [0.12, 0.14, 0.17, 1.0],
    "rubber": [0.10, 0.11, 0.13, 1.0],
    "dark": [0.16, 0.19, 0.24, 1.0],
    "gray": [0.50, 0.55, 0.62, 1.0],
    "grey": [0.50, 0.55, 0.62, 1.0],
    "silver": [0.78, 0.82, 0.87, 1.0],
    "chrome": [0.86, 0.89, 0.94, 1.0],
    "brown": [0.46, 0.28, 0.14, 1.0],
    "wood": [0.58, 0.36, 0.18, 1.0],
    "tan": [0.76, 0.62, 0.42, 1.0],
    "gold": [0.96, 0.76, 0.16, 1.0],
    "glass": [0.55, 0.82, 0.96, 0.45],
}


def resolve_rgba(color: Any, default_rgba: list[float] | None = None, alpha_override: float | None = None) -> list[float]:
    rgba = list(default_rgba or [0.75, 0.78, 0.84, 1.0])
    if isinstance(color, (list, tuple)) and len(color) >= 3:
        rgba = [
            max(0.0, min(1.0, float(color[0]))),
            max(0.0, min(1.0, float(color[1]))),
            max(0.0, min(1.0, float(color[2]))),
            max(0.0, min(1.0, float(color[3]))) if len(color) >= 4 else 1.0,
        ]
    elif isinstance(color, str):
        c = color.strip().lower()
        if c.startswith("#") and len(c) in (7, 9):
            try:
                r = int(c[1:3], 16) / 255.0
                g = int(c[3:5], 16) / 255.0
                b = int(c[5:7], 16) / 255.0
                a = int(c[7:9], 16) / 255.0 if len(c) == 9 else 1.0
                rgba = [r, g, b, a]
            except ValueError:
                pass
        else:
            for k, val in COLOR_MAP.items():
                if k in c:
                    rgba = list(val)
                    break

    if alpha_override is not None:
        rgba[3] = max(0.05, min(1.0, float(alpha_override)))
    return rgba


def _euler_deg_to_quat(euler_deg: list[float] | tuple[float, float, float]) -> list[float]:
    """Convert XYZ Euler angles (degrees) into glTF XYZW quaternion."""
    rx = math.radians(float(euler_deg[0])) * 0.5
    ry = math.radians(float(euler_deg[1])) * 0.5
    rz = math.radians(float(euler_deg[2])) * 0.5

    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    qx = sx * cy * cz + cx * sy * sz
    qy = cx * sy * cz - sx * cy * sz
    qz = cx * cy * sz + sx * sy * cz
    qw = cx * cy * cz - sx * sy * sz
    return [round(qx, 6), round(qy, 6), round(qz, 6), round(qw, 6)]


def _box_mesh(sx: float, sy: float, sz: float) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]], list[int]]:
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    faces = [
        ((0.0, 0.0, 1.0), [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]),
        ((0.0, 0.0, -1.0), [(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz)]),
        ((1.0, 0.0, 0.0), [(hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz)]),
        ((-1.0, 0.0, 0.0), [(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)]),
        ((0.0, 1.0, 0.0), [(-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz)]),
        ((0.0, -1.0, 0.0), [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)]),
    ]
    verts, norms, idx = [], [], []
    for n, corners in faces:
        base = len(verts)
        for v in corners:
            verts.append(v)
            norms.append(n)
        idx.extend([base, base + 1, base + 2, base, base + 2, base + 3])
    return verts, norms, idx


def _cylinder_mesh(sx: float, sy: float, sz: float, segs: int = 20) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]], list[int]]:
    rx, hy, rz = sx * 0.5, sy * 0.5, sz * 0.5
    verts, norms, idx = [], [], []

    # Side wall
    for i in range(segs):
        a0 = 2.0 * math.pi * i / segs
        a1 = 2.0 * math.pi * (i + 1) / segs
        c0, s0 = math.cos(a0), math.sin(a0)
        c1, s1 = math.cos(a1), math.sin(a1)
        p0b, p1b = (rx * c0, -hy, rz * s0), (rx * c1, -hy, rz * s1)
        p0t, p1t = (rx * c0, hy, rz * s0), (rx * c1, hy, rz * s1)
        n0 = (c0, 0.0, s0)
        n1 = (c1, 0.0, s1)
        b = len(verts)
        # CCW viewed from outside (+radial)
        verts.extend([p0b, p0t, p1t, p1b])
        norms.extend([n0, n0, n1, n1])
        idx.extend([b, b + 1, b + 2, b, b + 2, b + 3])

    # Top and bottom caps
    top_center = (0.0, hy, 0.0)
    bot_center = (0.0, -hy, 0.0)
    for i in range(segs):
        a0 = 2.0 * math.pi * i / segs
        a1 = 2.0 * math.pi * (i + 1) / segs
        p0t = (rx * math.cos(a0), hy, rz * math.sin(a0))
        p1t = (rx * math.cos(a1), hy, rz * math.sin(a1))
        bt = len(verts)
        verts.extend([top_center, p1t, p0t])
        norms.extend([(0.0, 1.0, 0.0)] * 3)
        idx.extend([bt, bt + 1, bt + 2])

        p0b = (rx * math.cos(a0), -hy, rz * math.sin(a0))
        p1b = (rx * math.cos(a1), -hy, rz * math.sin(a1))
        bb = len(verts)
        verts.extend([bot_center, p0b, p1b])
        norms.extend([(0.0, -1.0, 0.0)] * 3)
        idx.extend([bb, bb + 1, bb + 2])

    return verts, norms, idx


def _cone_mesh(sx: float, sy: float, sz: float, segs: int = 20) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]], list[int]]:
    rx, hy, rz = sx * 0.5, sy * 0.5, sz * 0.5
    verts, norms, idx = [], [], []
    apex = (0.0, hy, 0.0)
    bot_center = (0.0, -hy, 0.0)
    for i in range(segs):
        a0 = 2.0 * math.pi * i / segs
        a1 = 2.0 * math.pi * (i + 1) / segs
        p0 = (rx * math.cos(a0), -hy, rz * math.sin(a0))
        p1 = (rx * math.cos(a1), -hy, rz * math.sin(a1))
        am = 0.5 * (a0 + a1)
        nx, nz = math.cos(am), math.sin(am)
        ln = math.hypot(nx, 0.5, nz) or 1.0
        sn = (nx / ln, 0.5 / ln, nz / ln)
        b = len(verts)
        verts.extend([apex, p1, p0])
        norms.extend([sn, sn, sn])
        idx.extend([b, b + 1, b + 2])

        bb = len(verts)
        verts.extend([bot_center, p0, p1])
        norms.extend([(0.0, -1.0, 0.0)] * 3)
        idx.extend([bb, bb + 1, bb + 2])
    return verts, norms, idx


def _sphere_mesh(sx: float, sy: float, sz: float, rings: int = 10, sectors: int = 16) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]], list[int]]:
    rx, ry, rz = sx * 0.5, sy * 0.5, sz * 0.5
    verts, norms, idx = [], [], []
    for r in range(rings + 1):
        v = r / rings
        phi = math.pi * (0.5 - v)
        cp, sp = math.cos(phi), math.sin(phi)
        for s in range(sectors + 1):
            u = s / sectors
            theta = 2.0 * math.pi * u
            ct, st = math.cos(theta), math.sin(theta)
            nx, ny, nz = cp * ct, sp, cp * st
            verts.append((rx * nx, ry * ny, rz * nz))
            ln = math.hypot(nx / max(rx, 1e-4), ny / max(ry, 1e-4), nz / max(rz, 1e-4)) or 1.0
            norms.append(((nx / max(rx, 1e-4)) / ln, (ny / max(ry, 1e-4)) / ln, (nz / max(rz, 1e-4)) / ln))

    stride = sectors + 1
    for r in range(rings):
        for s in range(sectors):
            a = r * stride + s
            b = a + 1
            c = a + stride
            d = c + 1
            idx.extend([a, b, c, b, d, c])
    return verts, norms, idx


def _capsule_mesh(sx: float, sy: float, sz: float) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]], list[int]]:
    return _sphere_mesh(sx, sy, sz, rings=10, sectors=16)


def _wedge_mesh(sx: float, sy: float, sz: float) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]], list[int]]:
    """Right triangular prism sloping from high at -Z back down to 0 at +Z front."""
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    # Slope normal (+Z, +Y)
    sln = math.hypot(sy, sz) or 1.0
    sn = (0.0, sz / sln, sy / sln)

    verts, norms, idx = [], [], []
    faces = [
        # Bottom (-Y)
        ((0.0, -1.0, 0.0), [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)]),
        # Back (-Z)
        ((0.0, 0.0, -1.0), [(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz)]),
        # Sloped front/top
        (sn, [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, -hz), (-hx, hy, -hz)]),
    ]
    for n, corners in faces:
        b = len(verts)
        for v in corners:
            verts.append(v)
            norms.append(n)
        idx.extend([b, b + 1, b + 2, b, b + 2, b + 3])

    # Left (-X) triangle & Right (+X) triangle
    bl = len(verts)
    verts.extend([(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, -hz)])
    norms.extend([(-1.0, 0.0, 0.0)] * 3)
    idx.extend([bl, bl + 1, bl + 2])

    br = len(verts)
    verts.extend([(hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz)])
    norms.extend([(1.0, 0.0, 0.0)] * 3)
    idx.extend([br, br + 1, br + 2])
    return verts, norms, idx


def _build_primitive_mesh(shape: str, size: list[float]) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]], list[int]]:
    sx = max(0.02, float(size[0]))
    sy = max(0.02, float(size[1]))
    sz = max(0.02, float(size[2]))
    kind = shape.strip().lower()
    if kind in ("cylinder", "wheel", "disc", "pipe", "tube"):
        return _cylinder_mesh(sx, sy, sz)
    if kind in ("cone", "pyramid"):
        return _cone_mesh(sx, sy, sz)
    if kind in ("sphere", "dome", "ball"):
        return _sphere_mesh(sx, sy, sz)
    if kind == "capsule":
        return _capsule_mesh(sx, sy, sz)
    if kind in ("wedge", "ramp", "slope"):
        return _wedge_mesh(sx, sy, sz)
    return _box_mesh(sx, sy, sz)


def compile_parts_to_glb(prompt: str, parts: list[dict[str, Any]], output_path: str, generator_name: str = "SpeechTo3D-XR-AI3D") -> str:
    """
    Compile structured 3D part list into a multi-node binary glTF 2.0 (.glb) file.
    Each part dict supports:
      shape: box|cylinder|wheel|sphere|cone|capsule|wedge
      pos: [x, y, z]
      rot: [rx, ry, rz] Euler degrees (optional)
      size: [sx, sy, sz]
      color: hex or named string or [r,g,b,a]
      metallic: float 0..1 (optional)
      roughness: float 0..1 (optional)
      emissive: [r, g, b] or float (optional)
      alpha: float 0..1 (optional)
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    if not parts:
        parts = [{"shape": "box", "pos": [0, 0.5, 0], "size": [1.0, 1.0, 1.0], "color": "#38BDF8"}]

    bin_buf = bytearray()
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    materials: list[dict[str, Any]] = []
    meshes: list[dict[str, Any]] = []
    child_nodes: list[dict[str, Any]] = []

    for part in parts:
        shape = str(part.get("shape", "box"))
        pos = [float(v) for v in (part.get("pos") or [0.0, 0.5, 0.0])[:3]]
        rot = [float(v) for v in (part.get("rot") or [0.0, 0.0, 0.0])[:3]]
        size = [float(v) for v in (part.get("size") or [1.0, 1.0, 1.0])[:3]]
        alpha_opt = part.get("alpha")
        rgba = resolve_rgba(part.get("color"), alpha_override=alpha_opt)

        # Wheel convenience: cylinders default upright along Y, rotate around Z=90 so axle lies along X!
        if shape.strip().lower() == "wheel" and rot == [0.0, 0.0, 0.0]:
            rot = [0.0, 0.0, 90.0]

        verts, norms, indices = _build_primitive_mesh(shape, size)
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

        metallic = float(part.get("metallic", 0.15))
        roughness = float(part.get("roughness", 0.55))
        mat_def: dict[str, Any] = {
            "pbrMetallicRoughness": {
                "baseColorFactor": [round(v, 4) for v in rgba],
                "metallicFactor": max(0.0, min(1.0, metallic)),
                "roughnessFactor": max(0.05, min(1.0, roughness)),
            }
        }
        if rgba[3] < 0.99:
            mat_def["alphaMode"] = "BLEND"

        emissive = part.get("emissive")
        if emissive:
            if isinstance(emissive, (int, float)):
                mat_def["emissiveFactor"] = [round(rgba[0] * emissive, 4), round(rgba[1] * emissive, 4), round(rgba[2] * emissive, 4)]
            elif isinstance(emissive, (list, tuple)) and len(emissive) >= 3:
                mat_def["emissiveFactor"] = [max(0.0, min(1.0, float(emissive[0]))), max(0.0, min(1.0, float(emissive[1]))), max(0.0, min(1.0, float(emissive[2])))]

        mat_idx = len(materials)
        materials.append(mat_def)

        mesh_idx = len(meshes)
        meshes.append({
            "primitives": [{
                "attributes": {"POSITION": pos_acc, "NORMAL": norm_acc},
                "indices": idx_acc,
                "material": mat_idx,
            }]
        })

        node_def: dict[str, Any] = {
            "mesh": mesh_idx,
            "translation": [round(pos[0], 4), round(pos[1], 4), round(pos[2], 4)],
        }
        if any(abs(a) > 0.01 for a in rot):
            node_def["rotation"] = _euler_deg_to_quat(rot)
        child_nodes.append(node_def)

    while len(bin_buf) % 4 != 0:
        bin_buf.extend(b"\x00")

    root_node = {
        "name": prompt[:40],
        "children": list(range(1, 1 + len(child_nodes))),
    }
    nodes = [root_node] + child_nodes

    gltf = {
        "asset": {"version": "2.0", "generator": generator_name},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": nodes,
        "meshes": meshes,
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
