"""Rich multi-part procedural 3D archetype composer for zero-key and offline synthesis."""

import hashlib
import re
from typing import Any

from glb_builder import COLOR_MAP


def _extract_prompt_color(prompt: str, default: str = "#38BDF8") -> str:
    lower = f" {prompt.lower()} "
    for name in COLOR_MAP:
        if f" {name} " in lower and name not in ("dark", "glass", "rubber", "chrome", "silver"):
            return name
    hex_m = re.search(r"#[0-9a-fA-F]{6}\b", prompt)
    if hex_m:
        return hex_m.group(0)
    return default


def _wheel_pair(y: float, z: float, half_track: float, width: float, diameter: float) -> list[dict[str, Any]]:
    """Build left + right rubber tires + metallic rims lying along X."""
    parts = []
    for side in (-1.0, 1.0):
        x = side * half_track
        parts.append({
            "shape": "wheel",
            "pos": [x, y, z],
            "size": [diameter, width, diameter],
            "color": "rubber",
            "metallic": 0.05,
            "roughness": 0.85,
        })
        parts.append({
            "shape": "wheel",
            "pos": [x + side * (width * 0.14), y, z],
            "size": [diameter * 0.56, width * 0.82, diameter * 0.56],
            "color": "chrome",
            "metallic": 0.85,
            "roughness": 0.25,
        })
    return parts


def _build_lorry(prompt: str) -> list[dict[str, Any]]:
    p = prompt.lower()
    cab_color = _extract_prompt_color(prompt, "#2563EB")
    trailer_color = "#E2E8F0" if cab_color != "#E2E8F0" else "#CBD5E1"
    is_tanker = any(w in p for w in ("tanker", "fuel", "milk", "oil"))
    is_dump = any(w in p for w in ("dump", "tipper"))
    is_fire = any(w in p for w in ("fire", "firetruck", "fire truck"))
    if is_fire:
        cab_color = "#DC2626"
        trailer_color = "#B91C1C"

    parts: list[dict[str, Any]] = [
        # Heavy steel chassis rails + front/rear bumpers
        {"shape": "box", "pos": [0, 0.52, 0.0], "size": [1.55, 0.24, 5.2], "color": "#1E293B", "metallic": 0.65, "roughness": 0.45},
        {"shape": "box", "pos": [0, 0.50, 2.66], "size": [1.85, 0.24, 0.22], "color": "chrome", "metallic": 0.88, "roughness": 0.22},
        # Raised cab body + nose
        {"shape": "box", "pos": [0, 1.38, 1.85], "size": [1.82, 1.48, 1.45], "color": cab_color, "metallic": 0.35, "roughness": 0.38},
        {"shape": "wedge", "pos": [0, 1.05, 2.62], "size": [1.72, 0.68, 0.42], "rot": [0, 0, 0], "color": cab_color, "metallic": 0.35, "roughness": 0.38},
        # Translucent cab windshield + side windows
        {"shape": "box", "pos": [0, 1.66, 2.59], "size": [1.60, 0.56, 0.06], "color": "glass", "metallic": 0.1, "roughness": 0.1, "alpha": 0.55},
        {"shape": "box", "pos": [0, 1.66, 1.92], "size": [1.86, 0.48, 0.72], "color": "glass", "metallic": 0.1, "roughness": 0.1, "alpha": 0.55},
        # Chrome radiator grille + glowing amber headlights + roof visor
        {"shape": "box", "pos": [0, 0.92, 2.62], "size": [1.05, 0.44, 0.08], "color": "chrome", "metallic": 0.9, "roughness": 0.2},
        {"shape": "box", "pos": [-0.66, 0.78, 2.66], "size": [0.24, 0.16, 0.06], "color": "#FEF08A", "emissive": [1.0, 0.9, 0.5]},
        {"shape": "box", "pos": [0.66, 0.78, 2.66], "size": [0.24, 0.16, 0.06], "color": "#FEF08A", "emissive": [1.0, 0.9, 0.5]},
        # Side mirrors & dual chrome exhaust stacks
        {"shape": "box", "pos": [-1.02, 1.60, 2.25], "size": [0.12, 0.36, 0.16], "color": "#0F172A"},
        {"shape": "box", "pos": [1.02, 1.60, 2.25], "size": [0.12, 0.36, 0.16], "color": "#0F172A"},
        {"shape": "cylinder", "pos": [-0.88, 1.75, 1.05], "size": [0.12, 1.55, 0.12], "color": "chrome", "metallic": 0.9, "roughness": 0.2},
        {"shape": "cylinder", "pos": [0.88, 1.75, 1.05], "size": [0.12, 1.55, 0.12], "color": "chrome", "metallic": 0.9, "roughness": 0.2},
        # Rear red taillights
        {"shape": "box", "pos": [-0.68, 0.62, -2.62], "size": [0.28, 0.14, 0.06], "color": "#EF4444", "emissive": [1.0, 0.15, 0.15]},
        {"shape": "box", "pos": [0.68, 0.62, -2.62], "size": [0.28, 0.14, 0.06], "color": "#EF4444", "emissive": [1.0, 0.15, 0.15]},
    ]

    if is_tanker:
        parts.append({"shape": "cylinder", "pos": [0, 1.50, -0.82], "rot": [90, 0, 0], "size": [1.78, 3.65, 1.65], "color": "silver", "metallic": 0.78, "roughness": 0.25})
    elif is_dump:
        parts.append({"shape": "box", "pos": [0, 1.32, -0.78], "rot": [-8, 0, 0], "size": [1.88, 1.15, 3.45], "color": "#F59E0B", "metallic": 0.45, "roughness": 0.45})
    else:
        # Full enclosed cargo box + side stripes
        parts.append({"shape": "box", "pos": [0, 1.65, -0.82], "size": [1.94, 1.98, 3.72], "color": trailer_color, "metallic": 0.22, "roughness": 0.48})
        parts.append({"shape": "box", "pos": [0, 1.62, -0.82], "size": [1.98, 0.24, 3.50], "color": cab_color, "metallic": 0.3, "roughness": 0.4})

    if is_fire:
        parts.append({"shape": "box", "pos": [0, 2.22, 1.95], "size": [0.95, 0.14, 0.28], "color": "#EF4444", "emissive": [1.0, 0.2, 0.2]})
        parts.append({"shape": "box", "pos": [0, 2.75, -0.75], "size": [0.58, 0.20, 3.20], "color": "silver", "metallic": 0.85})

    # 6 heavy-duty lorry wheels resting cleanly on y = 0
    parts.extend(_wheel_pair(0.42, 1.95, 0.90, 0.28, 0.84))
    parts.extend(_wheel_pair(0.42, -0.85, 0.90, 0.32, 0.84))
    parts.extend(_wheel_pair(0.42, -1.95, 0.90, 0.32, 0.84))
    return parts


def _build_car(prompt: str) -> list[dict[str, Any]]:
    p = prompt.lower()
    body = _extract_prompt_color(prompt, "#EF4444")
    is_taxi = "taxi" in p or "cab" in p
    if is_taxi and body == "#EF4444":
        body = "#FACC15"
    parts = [
        {"shape": "box", "pos": [0, 0.46, 0], "size": [1.62, 0.44, 3.35], "color": body, "metallic": 0.45, "roughness": 0.32},
        {"shape": "box", "pos": [0, 0.86, -0.15], "size": [1.38, 0.46, 1.55], "color": body, "metallic": 0.45, "roughness": 0.32},
        {"shape": "wedge", "pos": [0, 0.86, 0.82], "rot": [0, 0, 0], "size": [1.34, 0.42, 0.45], "color": "glass", "alpha": 0.55},
        {"shape": "wedge", "pos": [0, 0.86, -1.10], "size": [1.34, 0.42, 0.42], "color": "glass", "alpha": 0.55},
        {"shape": "box", "pos": [-0.56, 0.48, 1.69], "size": [0.28, 0.14, 0.05], "color": "#FEF9C3", "emissive": [1.0, 0.95, 0.65]},
        {"shape": "box", "pos": [0.56, 0.48, 1.69], "size": [0.28, 0.14, 0.05], "color": "#FEF9C3", "emissive": [1.0, 0.95, 0.65]},
        {"shape": "box", "pos": [-0.56, 0.48, -1.69], "size": [0.28, 0.14, 0.05], "color": "#EF4444", "emissive": [1.0, 0.15, 0.15]},
        {"shape": "box", "pos": [0.56, 0.48, -1.69], "size": [0.28, 0.14, 0.05], "color": "#EF4444", "emissive": [1.0, 0.15, 0.15]},
    ]
    if "police" in p:
        parts.append({"shape": "box", "pos": [-0.25, 1.15, -0.1], "size": [0.42, 0.12, 0.22], "color": "#3B82F6", "emissive": [0.2, 0.5, 1.0]})
        parts.append({"shape": "box", "pos": [0.25, 1.15, -0.1], "size": [0.42, 0.12, 0.22], "color": "#EF4444", "emissive": [1.0, 0.2, 0.2]})
    if any(w in p for w in ("sport", "race", "lamborghini", "ferrari", "porsche", "bugatti", "supercar")):
        parts.append({"shape": "wedge", "pos": [0, 0.50, 1.38], "rot": [0, 0, 0], "size": [1.62, 0.28, 0.65], "color": body, "metallic": 0.55})
        parts.append({"shape": "box", "pos": [0, 0.90, -1.55], "size": [1.64, 0.07, 0.28], "color": "#0F172A"})
        parts.append({"shape": "box", "pos": [-0.52, 0.78, -1.55], "size": [0.06, 0.22, 0.16], "color": "#0F172A"})
        parts.append({"shape": "box", "pos": [0.52, 0.78, -1.55], "size": [0.06, 0.22, 0.16], "color": "#0F172A"})
    parts.extend(_wheel_pair(0.32, 1.02, 0.82, 0.24, 0.64))
    parts.extend(_wheel_pair(0.32, -1.02, 0.82, 0.24, 0.64))
    return parts


def _build_bus(prompt: str) -> list[dict[str, Any]]:
    body = _extract_prompt_color(prompt, "#FACC15")
    parts = [
        {"shape": "box", "pos": [0, 1.25, 0], "size": [2.05, 1.75, 5.8], "color": body, "metallic": 0.25, "roughness": 0.4},
        {"shape": "box", "pos": [0, 1.56, 0.18], "size": [2.09, 0.56, 5.1], "color": "glass", "alpha": 0.55},
        {"shape": "box", "pos": [0, 1.56, 2.91], "size": [1.85, 0.72, 0.06], "color": "glass", "alpha": 0.55},
        {"shape": "box", "pos": [0, 2.18, -0.5], "size": [1.2, 0.16, 1.4], "color": "#E2E8F0"},
        {"shape": "box", "pos": [-0.72, 0.66, 2.92], "size": [0.26, 0.16, 0.06], "color": "#FEF9C3", "emissive": [1, 0.9, 0.6]},
        {"shape": "box", "pos": [0.72, 0.66, 2.92], "size": [0.26, 0.16, 0.06], "color": "#FEF9C3", "emissive": [1, 0.9, 0.6]},
    ]
    parts.extend(_wheel_pair(0.42, 1.95, 0.96, 0.28, 0.84))
    parts.extend(_wheel_pair(0.42, -1.75, 0.96, 0.28, 0.84))
    return parts


def _build_helicopter(prompt: str) -> list[dict[str, Any]]:
    body = _extract_prompt_color(prompt, "#0EA5E9")
    return [
        # Landing skids on y = 0
        {"shape": "cylinder", "pos": [-0.62, 0.07, 0], "rot": [90, 0, 0], "size": [0.10, 2.5, 0.10], "color": "chrome", "metallic": 0.85},
        {"shape": "cylinder", "pos": [0.62, 0.07, 0], "rot": [90, 0, 0], "size": [0.10, 2.5, 0.10], "color": "chrome", "metallic": 0.85},
        {"shape": "cylinder", "pos": [-0.52, 0.34, 0.45], "rot": [0, 0, -25], "size": [0.08, 0.56, 0.08], "color": "chrome"},
        {"shape": "cylinder", "pos": [0.52, 0.34, 0.45], "rot": [0, 0, 25], "size": [0.08, 0.56, 0.08], "color": "chrome"},
        {"shape": "cylinder", "pos": [-0.52, 0.34, -0.45], "rot": [0, 0, -25], "size": [0.08, 0.56, 0.08], "color": "chrome"},
        {"shape": "cylinder", "pos": [0.52, 0.34, -0.45], "rot": [0, 0, 25], "size": [0.08, 0.56, 0.08], "color": "chrome"},
        # Fuselage + cockpit dome
        {"shape": "capsule", "pos": [0, 0.96, 0.15], "size": [1.35, 1.05, 2.45], "color": body, "metallic": 0.4, "roughness": 0.35},
        {"shape": "sphere", "pos": [0, 1.02, 0.98], "size": [1.14, 0.82, 1.10], "color": "glass", "alpha": 0.58},
        # Tail boom & vertical stabilizer
        {"shape": "cylinder", "pos": [0, 1.05, -1.95], "rot": [90, 0, 0], "size": [0.24, 2.25, 0.24], "color": body},
        {"shape": "box", "pos": [0, 1.32, -2.95], "rot": [-15, 0, 0], "size": [0.10, 0.68, 0.44], "color": body},
        {"shape": "box", "pos": [0.12, 1.48, -3.02], "rot": [25, 0, 0], "size": [0.05, 0.72, 0.09], "color": "#0F172A"},
        # Main rotor mast + crossed rotor blades
        {"shape": "cylinder", "pos": [0, 1.62, 0.05], "size": [0.18, 0.36, 0.18], "color": "dark", "metallic": 0.8},
        {"shape": "box", "pos": [0, 1.78, 0.05], "size": [4.2, 0.04, 0.22], "color": "#0F172A"},
        {"shape": "box", "pos": [0, 1.78, 0.05], "size": [0.22, 0.04, 4.2], "color": "#0F172A"},
    ]


def _build_airplane(prompt: str) -> list[dict[str, Any]]:
    body = _extract_prompt_color(prompt, "#F1F5F9")
    accent = "#2563EB" if body == "#F1F5F9" else "#E2E8F0"
    parts = [
        {"shape": "cylinder", "pos": [0, 0.92, 0], "rot": [90, 0, 0], "size": [0.78, 3.8, 0.78], "color": body, "metallic": 0.35},
        {"shape": "cone", "pos": [0, 0.92, 2.35], "rot": [90, 0, 0], "size": [0.78, 0.95, 0.78], "color": accent},
        {"shape": "sphere", "pos": [0, 1.15, 1.55], "size": [0.54, 0.42, 0.88], "color": "glass", "alpha": 0.58},
        # Main swept wings
        {"shape": "box", "pos": [0, 0.84, 0.15], "rot": [0, 0, 0], "size": [4.4, 0.10, 1.05], "color": body},
        {"shape": "cylinder", "pos": [-1.05, 0.65, 0.28], "rot": [90, 0, 0], "size": [0.32, 0.85, 0.32], "color": "chrome", "metallic": 0.85},
        {"shape": "cylinder", "pos": [1.05, 0.65, 0.28], "rot": [90, 0, 0], "size": [0.32, 0.85, 0.32], "color": "chrome", "metallic": 0.85},
        # Tail fin + horizontal stabilizers
        {"shape": "wedge", "pos": [0, 1.48, -1.62], "rot": [0, 0, 0], "size": [0.10, 0.92, 0.85], "color": accent},
        {"shape": "box", "pos": [0, 0.96, -1.68], "size": [1.65, 0.08, 0.48], "color": body},
    ]
    parts.extend(_wheel_pair(0.18, 0.25, 0.55, 0.14, 0.36))
    parts.append({"shape": "wheel", "pos": [0, 0.18, 1.45], "size": [0.32, 0.12, 0.32], "color": "rubber"})
    return parts


def _build_train(prompt: str) -> list[dict[str, Any]]:
    body = _extract_prompt_color(prompt, "#1E293B")
    parts = [
        {"shape": "box", "pos": [0, 0.46, 0], "size": [1.55, 0.28, 4.4], "color": "#0F172A", "metallic": 0.7},
        {"shape": "cylinder", "pos": [0, 1.15, 0.45], "rot": [90, 0, 0], "size": [1.18, 2.55, 1.18], "color": body, "metallic": 0.55},
        {"shape": "box", "pos": [0, 1.38, -1.35], "size": [1.48, 1.55, 1.25], "color": "#B91C1C", "metallic": 0.35},
        {"shape": "cylinder", "pos": [0, 2.02, 1.28], "size": [0.32, 0.68, 0.32], "color": "#0F172A", "metallic": 0.7},
        {"shape": "wedge", "pos": [0, 0.48, 2.25], "rot": [0, 0, 0], "size": [1.48, 0.58, 0.55], "color": "#DC2626"},
        {"shape": "cylinder", "pos": [0, 1.25, 1.76], "rot": [90, 0, 0], "size": [0.32, 0.16, 0.32], "color": "#FEF08A", "emissive": [1, 0.9, 0.55]},
    ]
    for z in (1.3, 0.1, -1.2):
        parts.extend(_wheel_pair(0.32, z, 0.78, 0.18, 0.64))
    return parts


def _build_bike(prompt: str, is_moto: bool) -> list[dict[str, Any]]:
    body = _extract_prompt_color(prompt, "#DC2626" if is_moto else "#22C55E")
    thick = 0.22 if is_moto else 0.08
    return [
        {"shape": "wheel", "pos": [0, 0.38, 0.85], "size": [0.76, thick, 0.76], "color": "rubber"},
        {"shape": "wheel", "pos": [0, 0.38, -0.85], "size": [0.76, thick, 0.76], "color": "rubber"},
        {"shape": "box", "pos": [0, 0.68, 0.0], "rot": [10, 0, 0], "size": [0.34 if is_moto else 0.12, 0.36 if is_moto else 0.16, 1.25], "color": body, "metallic": 0.5},
        {"shape": "cylinder", "pos": [0, 0.82, 0.56], "rot": [-25, 0, 0], "size": [0.10, 0.92, 0.10], "color": "chrome", "metallic": 0.85},
        {"shape": "box", "pos": [0, 1.15, 0.38], "size": [0.78, 0.07, 0.08], "color": "#0F172A"},
        {"shape": "box", "pos": [0, 0.92, -0.35], "size": [0.28, 0.12, 0.45], "color": "#1E293B"},
        {"shape": "sphere", "pos": [0, 0.95, 0.68], "size": [0.22, 0.22, 0.22], "color": "#FEF08A", "emissive": [1, 0.92, 0.6]},
    ]


def _build_boat(prompt: str) -> list[dict[str, Any]]:
    p = prompt.lower()
    hull = _extract_prompt_color(prompt, "#F8FAFC")
    parts = [
        {"shape": "box", "pos": [0, 0.38, -0.25], "size": [1.75, 0.72, 3.2], "color": hull},
        {"shape": "wedge", "pos": [0, 0.42, 1.85], "rot": [180, 180, 0], "size": [1.75, 0.74, 1.25], "color": hull},
        {"shape": "box", "pos": [0, 0.98, -0.25], "size": [1.25, 0.62, 1.55], "color": "#E2E8F0"},
        {"shape": "box", "pos": [0, 1.05, 0.56], "size": [1.05, 0.34, 0.08], "color": "glass", "alpha": 0.55},
    ]
    if "sail" in p or "pirate" in p:
        parts.append({"shape": "cylinder", "pos": [0, 2.25, 0.15], "size": [0.12, 2.8, 0.12], "color": "wood"})
        parts.append({"shape": "wedge", "pos": [0, 2.35, 0.24], "rot": [0, 180, 0], "size": [0.06, 2.1, 1.35], "color": "#F8FAFC"})
    else:
        parts.append({"shape": "cylinder", "pos": [0, 1.56, -0.55], "size": [0.34, 0.68, 0.34], "color": "#DC2626"})
    return parts


def _build_robot(prompt: str) -> list[dict[str, Any]]:
    metal = _extract_prompt_color(prompt, "#64748B")
    return [
        # Legs + boots
        {"shape": "box", "pos": [-0.24, 0.08, 0.06], "size": [0.24, 0.16, 0.36], "color": "#0F172A"},
        {"shape": "box", "pos": [0.24, 0.08, 0.06], "size": [0.24, 0.16, 0.36], "color": "#0F172A"},
        {"shape": "cylinder", "pos": [-0.24, 0.48, 0], "size": [0.22, 0.72, 0.22], "color": metal, "metallic": 0.7},
        {"shape": "cylinder", "pos": [0.24, 0.48, 0], "size": [0.22, 0.72, 0.22], "color": metal, "metallic": 0.7},
        # Torso + glowing reactor core
        {"shape": "box", "pos": [0, 1.18, 0], "size": [0.76, 0.72, 0.44], "color": metal, "metallic": 0.65, "roughness": 0.32},
        {"shape": "cylinder", "pos": [0, 1.24, 0.23], "rot": [90, 0, 0], "size": [0.22, 0.06, 0.22], "color": "#38BDF8", "emissive": [0.2, 0.85, 1.0]},
        # Arms + shoulders
        {"shape": "sphere", "pos": [-0.52, 1.44, 0], "size": [0.24, 0.24, 0.24], "color": "#334155"},
        {"shape": "sphere", "pos": [0.52, 1.44, 0], "size": [0.24, 0.24, 0.24], "color": "#334155"},
        {"shape": "cylinder", "pos": [-0.56, 1.08, 0], "rot": [0, 0, 8], "size": [0.18, 0.68, 0.18], "color": metal, "metallic": 0.6},
        {"shape": "cylinder", "pos": [0.56, 1.08, 0], "rot": [0, 0, -8], "size": [0.18, 0.68, 0.18], "color": metal, "metallic": 0.6},
        # Head + glowing visor + antenna
        {"shape": "box", "pos": [0, 1.76, 0], "size": [0.44, 0.40, 0.42], "color": metal, "metallic": 0.7},
        {"shape": "box", "pos": [0, 1.78, 0.22], "size": [0.34, 0.12, 0.04], "color": "#38BDF8", "emissive": [0.2, 0.85, 1.0]},
        {"shape": "cylinder", "pos": [0.14, 2.08, 0], "size": [0.04, 0.26, 0.04], "color": "chrome"},
    ]


def _build_castle(prompt: str) -> list[dict[str, Any]]:
    stone = _extract_prompt_color(prompt, "#94A3B8")
    roof = "#DC2626" if stone != "#DC2626" else "#2563EB"
    parts = [
        {"shape": "box", "pos": [0, 0.85, 0], "size": [2.2, 1.7, 2.0], "color": stone, "roughness": 0.85},
        {"shape": "box", "pos": [0, 0.48, 1.02], "size": [0.64, 0.96, 0.10], "color": "wood"},
    ]
    for sx in (-1.1, 1.1):
        for sz in (-1.0, 1.0):
            parts.append({"shape": "cylinder", "pos": [sx, 1.25, sz], "size": [0.58, 2.5, 0.58], "color": stone, "roughness": 0.85})
            parts.append({"shape": "cone", "pos": [sx, 2.82, sz], "size": [0.76, 0.78, 0.76], "color": roof})
    parts.append({"shape": "cylinder", "pos": [0, 2.05, 0], "size": [0.8, 0.9, 0.8], "color": stone})
    parts.append({"shape": "cone", "pos": [0, 2.85, 0], "size": [1.0, 0.9, 1.0], "color": roof})
    return parts


def _build_house(prompt: str) -> list[dict[str, Any]]:
    wall = _extract_prompt_color(prompt, "#E2E8F0")
    return [
        {"shape": "box", "pos": [0, 0.75, 0], "size": [2.2, 1.5, 2.0], "color": wall},
        {"shape": "cone", "pos": [0, 1.98, 0], "rot": [0, 45, 0], "size": [3.2, 1.05, 3.0], "color": "#B91C1C"},
        {"shape": "box", "pos": [0, 0.52, 1.02], "size": [0.48, 1.04, 0.08], "color": "wood"},
        {"shape": "box", "pos": [-0.66, 0.88, 1.02], "size": [0.44, 0.44, 0.06], "color": "glass", "emissive": [0.95, 0.85, 0.45]},
        {"shape": "box", "pos": [0.66, 0.88, 1.02], "size": [0.44, 0.44, 0.06], "color": "glass", "emissive": [0.95, 0.85, 0.45]},
        {"shape": "box", "pos": [0.62, 2.18, -0.4], "size": [0.34, 0.75, 0.34], "color": "#7F1D1D"},
    ]


def _build_tower_or_bridge(prompt: str) -> list[dict[str, Any]]:
    p = prompt.lower()
    accent = _extract_prompt_color(prompt, "#94A3B8")
    if "bridge" in p:
        return [
            {"shape": "box", "pos": [0, 0.92, 0], "size": [1.8, 0.24, 5.2], "color": "#64748B"},
            {"shape": "box", "pos": [-0.85, 1.18, 0], "size": [0.08, 0.32, 5.2], "color": accent},
            {"shape": "box", "pos": [0.85, 1.18, 0], "size": [0.08, 0.32, 5.2], "color": accent},
            {"shape": "box", "pos": [0, 0.45, -1.6], "size": [1.5, 0.9, 0.45], "color": "#475569"},
            {"shape": "box", "pos": [0, 0.45, 1.6], "size": [1.5, 0.9, 0.45], "color": "#475569"},
            {"shape": "box", "pos": [-0.82, 1.85, 1.35], "size": [0.22, 1.9, 0.22], "color": "#DC2626"},
            {"shape": "box", "pos": [0.82, 1.85, 1.35], "size": [0.22, 1.9, 0.22], "color": "#DC2626"},
            {"shape": "box", "pos": [-0.82, 1.85, -1.35], "size": [0.22, 1.9, 0.22], "color": "#DC2626"},
            {"shape": "box", "pos": [0.82, 1.85, -1.35], "size": [0.22, 1.9, 0.22], "color": "#DC2626"},
        ]
    if "lighthouse" in p:
        return [
            {"shape": "cylinder", "pos": [0, 0.8, 0], "size": [0.95, 1.6, 0.95], "color": "#F8FAFC"},
            {"shape": "cylinder", "pos": [0, 2.0, 0], "size": [0.78, 0.8, 0.78], "color": "#DC2626"},
            {"shape": "cylinder", "pos": [0, 2.7, 0], "size": [0.64, 0.6, 0.64], "color": "#FEF08A", "emissive": [1, 0.92, 0.5]},
            {"shape": "cone", "pos": [0, 3.25, 0], "size": [0.82, 0.55, 0.82], "color": "#0F172A"},
        ]
    if "windmill" in p:
        return [
            {"shape": "cylinder", "pos": [0, 1.4, 0], "size": [1.0, 2.8, 1.0], "color": "#E2E8F0"},
            {"shape": "cone", "pos": [0, 3.05, 0], "size": [1.15, 0.65, 1.15], "color": "#9A3412"},
            {"shape": "box", "pos": [0, 2.25, 0.65], "rot": [0, 0, 20], "size": [2.6, 0.22, 0.08], "color": "wood"},
            {"shape": "box", "pos": [0, 2.25, 0.65], "rot": [0, 0, 110], "size": [2.6, 0.22, 0.08], "color": "wood"},
        ]
    # Iconic tapered lattice/eiffel tower
    return [
        {"shape": "box", "pos": [-0.55, 0.85, -0.55], "rot": [-15, 0, -15], "size": [0.22, 1.8, 0.22], "color": accent, "metallic": 0.75},
        {"shape": "box", "pos": [0.55, 0.85, -0.55], "rot": [-15, 0, 15], "size": [0.22, 1.8, 0.22], "color": accent, "metallic": 0.75},
        {"shape": "box", "pos": [-0.55, 0.85, 0.55], "rot": [15, 0, -15], "size": [0.22, 1.8, 0.22], "color": accent, "metallic": 0.75},
        {"shape": "box", "pos": [0.55, 0.85, 0.55], "rot": [15, 0, 15], "size": [0.22, 1.8, 0.22], "color": accent, "metallic": 0.75},
        {"shape": "box", "pos": [0, 1.55, 0], "size": [0.95, 0.18, 0.95], "color": accent, "metallic": 0.75},
        {"shape": "cone", "pos": [0, 2.55, 0], "size": [0.55, 1.9, 0.55], "color": accent, "metallic": 0.75},
    ]


def _build_animal(prompt: str) -> list[dict[str, Any]]:
    p = prompt.lower()
    col = _extract_prompt_color(prompt, "#92400E")
    if "elephant" in p:
        col = _extract_prompt_color(prompt, "#64748B")
    elif "dino" in p or "trex" in p:
        col = _extract_prompt_color(prompt, "#15803D")

    if "dino" in p or "trex" in p:
        return [
            {"shape": "box", "pos": [-0.24, 0.45, 0], "size": [0.28, 0.9, 0.34], "color": col},
            {"shape": "box", "pos": [0.24, 0.45, 0], "size": [0.28, 0.9, 0.34], "color": col},
            {"shape": "capsule", "pos": [0, 1.08, 0.05], "rot": [-20, 0, 0], "size": [0.75, 0.72, 1.25], "color": col},
            {"shape": "wedge", "pos": [0, 0.98, -0.88], "rot": [15, 180, 0], "size": [0.34, 0.38, 1.05], "color": col},
            {"shape": "box", "pos": [0, 1.56, 0.65], "size": [0.48, 0.44, 0.68], "color": col},
        ]

    parts = [
        {"shape": "capsule", "pos": [0, 0.72, 0], "size": [0.64, 0.58, 1.25], "color": col},
        {"shape": "cylinder", "pos": [-0.22, 0.32, 0.42], "size": [0.16, 0.64, 0.16], "color": col},
        {"shape": "cylinder", "pos": [0.22, 0.32, 0.42], "size": [0.16, 0.64, 0.16], "color": col},
        {"shape": "cylinder", "pos": [-0.22, 0.32, -0.42], "size": [0.16, 0.64, 0.16], "color": col},
        {"shape": "cylinder", "pos": [0.22, 0.32, -0.42], "size": [0.16, 0.64, 0.16], "color": col},
        {"shape": "sphere", "pos": [0, 1.04, 0.68], "size": [0.48, 0.44, 0.50], "color": col},
    ]
    if "elephant" in p:
        parts.append({"shape": "cylinder", "pos": [0, 0.80, 1.04], "rot": [22, 0, 0], "size": [0.14, 0.66, 0.14], "color": col})
        parts.append({"shape": "box", "pos": [-0.36, 1.05, 0.62], "size": [0.10, 0.44, 0.34], "color": col})
        parts.append({"shape": "box", "pos": [0.36, 1.05, 0.62], "size": [0.10, 0.44, 0.34], "color": col})
    else:
        parts.append({"shape": "cylinder", "pos": [0, 0.78, -0.76], "rot": [-35, 0, 0], "size": [0.09, 0.46, 0.09], "color": col})
    return parts


def _build_furniture_or_prop(prompt: str) -> list[dict[str, Any]] | None:
    p = prompt.lower()
    col = _extract_prompt_color(prompt, "#8B5A2B")

    if any(w in p for w in ("sofa", "couch")):
        c = _extract_prompt_color(prompt, "#334155")
        return [
            {"shape": "box", "pos": [0, 0.24, 0], "size": [1.95, 0.36, 0.86], "color": c},
            {"shape": "box", "pos": [0, 0.64, -0.34], "size": [1.95, 0.56, 0.20], "color": c},
            {"shape": "box", "pos": [-0.88, 0.46, 0], "size": [0.20, 0.46, 0.86], "color": c},
            {"shape": "box", "pos": [0.88, 0.46, 0], "size": [0.20, 0.46, 0.86], "color": c},
        ]
    if any(w in p for w in ("bed", "mattress")):
        blanket = _extract_prompt_color(prompt, "#2563EB")
        return [
            {"shape": "box", "pos": [0, 0.22, 0], "size": [1.65, 0.28, 2.15], "color": "wood"},
            {"shape": "box", "pos": [0, 0.58, -1.02], "size": [1.65, 0.92, 0.12], "color": "wood"},
            {"shape": "box", "pos": [0, 0.42, 0.02], "size": [1.54, 0.24, 1.98], "color": "#F8FAFC"},
            {"shape": "box", "pos": [0, 0.46, 0.28], "size": [1.58, 0.20, 1.38], "color": blanket},
            {"shape": "box", "pos": [-0.38, 0.60, -0.68], "size": [0.56, 0.14, 0.36], "color": "#FFFFFF"},
            {"shape": "box", "pos": [0.38, 0.60, -0.68], "size": [0.56, 0.14, 0.36], "color": "#FFFFFF"},
        ]
    if any(w in p for w in ("desk", "table")):
        return [
            {"shape": "box", "pos": [0, 0.74, 0], "size": [1.65, 0.08, 0.95], "color": col},
            {"shape": "cylinder", "pos": [-0.72, 0.36, -0.38], "size": [0.08, 0.72, 0.08], "color": "#1E293B"},
            {"shape": "cylinder", "pos": [0.72, 0.36, -0.38], "size": [0.08, 0.72, 0.08], "color": "#1E293B"},
            {"shape": "cylinder", "pos": [-0.72, 0.36, 0.38], "size": [0.08, 0.72, 0.08], "color": "#1E293B"},
            {"shape": "cylinder", "pos": [0.72, 0.36, 0.38], "size": [0.08, 0.72, 0.08], "color": "#1E293B"},
        ]
    if any(w in p for w in ("bookshelf", "shelf", "cabinet")):
        return [
            {"shape": "box", "pos": [-0.54, 0.88, 0], "size": [0.06, 1.76, 0.40], "color": col},
            {"shape": "box", "pos": [0.54, 0.88, 0], "size": [0.06, 1.76, 0.40], "color": col},
            {"shape": "box", "pos": [0, 0.88, -0.18], "size": [1.14, 1.76, 0.04], "color": col},
            {"shape": "box", "pos": [0, 0.06, 0], "size": [1.08, 0.05, 0.38], "color": col},
            {"shape": "box", "pos": [0, 0.62, 0], "size": [1.08, 0.05, 0.38], "color": col},
            {"shape": "box", "pos": [0, 1.18, 0], "size": [1.08, 0.05, 0.38], "color": col},
            {"shape": "box", "pos": [0, 1.74, 0], "size": [1.14, 0.06, 0.40], "color": col},
            {"shape": "box", "pos": [-0.26, 0.80, 0.02], "size": [0.08, 0.28, 0.22], "color": "#DC2626"},
            {"shape": "box", "pos": [-0.15, 0.80, 0.02], "size": [0.08, 0.28, 0.22], "color": "#2563EB"},
            {"shape": "box", "pos": [0.18, 1.35, 0.02], "size": [0.08, 0.28, 0.22], "color": "#16A34A"},
        ]
    if any(w in p for w in ("chest", "treasure")):
        return [
            {"shape": "box", "pos": [0, 0.28, 0], "size": [1.05, 0.56, 0.66], "color": "wood"},
            {"shape": "cylinder", "pos": [0, 0.56, 0], "rot": [0, 0, 90], "size": [0.64, 1.05, 0.64], "color": "wood"},
            {"shape": "box", "pos": [0, 0.52, 0.34], "size": [0.18, 0.16, 0.06], "color": "gold", "metallic": 0.9, "roughness": 0.2},
            {"shape": "box", "pos": [-0.36, 0.42, 0], "size": [0.08, 0.52, 0.70], "color": "gold", "metallic": 0.9},
            {"shape": "box", "pos": [0.36, 0.42, 0], "size": [0.08, 0.52, 0.70], "color": "gold", "metallic": 0.9},
        ]
    if any(w in p for w in ("guitar", "violin")):
        c = _extract_prompt_color(prompt, "#B45309")
        return [
            {"shape": "cylinder", "pos": [0, 0.32, 0], "rot": [90, 0, 0], "size": [0.56, 0.16, 0.56], "color": c},
            {"shape": "cylinder", "pos": [0, 0.68, 0], "rot": [90, 0, 0], "size": [0.42, 0.16, 0.42], "color": c},
            {"shape": "cylinder", "pos": [0, 0.58, 0.085], "rot": [90, 0, 0], "size": [0.16, 0.02, 0.16], "color": "#0F172A"},
            {"shape": "box", "pos": [0, 1.24, 0.02], "size": [0.10, 0.85, 0.05], "color": "wood"},
            {"shape": "box", "pos": [0, 1.72, 0.02], "size": [0.16, 0.22, 0.06], "color": "#1E293B"},
        ]
    if any(w in p for w in ("piano", "keyboard")):
        return [
            {"shape": "box", "pos": [0, 0.74, 0], "size": [1.55, 0.22, 1.35], "color": "#0F172A", "metallic": 0.2, "roughness": 0.2},
            {"shape": "box", "pos": [0, 0.76, 0.72], "size": [1.45, 0.06, 0.28], "color": "#FFFFFF"},
            {"shape": "cylinder", "pos": [-0.66, 0.34, 0.56], "size": [0.09, 0.68, 0.09], "color": "#0F172A"},
            {"shape": "cylinder", "pos": [0.66, 0.34, 0.56], "size": [0.09, 0.68, 0.09], "color": "#0F172A"},
            {"shape": "cylinder", "pos": [0, 0.34, -0.56], "size": [0.09, 0.68, 0.09], "color": "#0F172A"},
            {"shape": "box", "pos": [0, 1.06, -0.18], "rot": [-25, 0, 0], "size": [1.50, 0.05, 1.15], "color": "#0F172A"},
        ]
    if any(w in p for w in ("tree", "pine", "oak", "palm", "plant")):
        leaves = _extract_prompt_color(prompt, "#16A34A")
        if "palm" in p:
            return [
                {"shape": "cylinder", "pos": [0, 0.9, 0], "rot": [0, 0, 6], "size": [0.22, 1.8, 0.22], "color": "wood"},
                {"shape": "box", "pos": [0, 1.85, 0.45], "rot": [25, 0, 0], "size": [0.35, 0.06, 1.1], "color": leaves},
                {"shape": "box", "pos": [0, 1.85, -0.45], "rot": [-25, 0, 0], "size": [0.35, 0.06, 1.1], "color": leaves},
                {"shape": "box", "pos": [0.45, 1.85, 0], "rot": [0, 0, -25], "size": [1.1, 0.06, 0.35], "color": leaves},
                {"shape": "box", "pos": [-0.45, 1.85, 0], "rot": [0, 0, 25], "size": [1.1, 0.06, 0.35], "color": leaves},
            ]
        return [
            {"shape": "cylinder", "pos": [0, 0.55, 0], "size": [0.28, 1.1, 0.28], "color": "wood"},
            {"shape": "cone", "pos": [0, 1.45, 0], "size": [1.45, 1.1, 1.45], "color": leaves},
            {"shape": "cone", "pos": [0, 2.05, 0], "size": [1.05, 0.9, 1.05], "color": leaves},
            {"shape": "cone", "pos": [0, 2.55, 0], "size": [0.68, 0.72, 0.68], "color": leaves},
        ]
    if any(w in p for w in ("snowman",)):
        return [
            {"shape": "sphere", "pos": [0, 0.42, 0], "size": [0.88, 0.84, 0.88], "color": "#FFFFFF"},
            {"shape": "sphere", "pos": [0, 1.05, 0], "size": [0.64, 0.62, 0.64], "color": "#FFFFFF"},
            {"shape": "sphere", "pos": [0, 1.54, 0], "size": [0.44, 0.42, 0.44], "color": "#FFFFFF"},
            {"shape": "cone", "pos": [0, 1.54, 0.28], "rot": [90, 0, 0], "size": [0.10, 0.28, 0.10], "color": "#F97316"},
            {"shape": "cylinder", "pos": [0, 1.86, 0], "size": [0.40, 0.32, 0.40], "color": "#0F172A"},
        ]
    if any(w in p for w in ("sword", "blade")):
        return [
            {"shape": "box", "pos": [0, 0.92, 0], "size": [0.14, 1.35, 0.04], "color": "chrome", "metallic": 0.92, "roughness": 0.15},
            {"shape": "box", "pos": [0, 0.26, 0], "size": [0.46, 0.07, 0.09], "color": "gold", "metallic": 0.88},
            {"shape": "cylinder", "pos": [0, 0.11, 0], "size": [0.06, 0.22, 0.06], "color": "wood"},
        ]
    if any(w in p for w in ("laptop", "notebook")):
        c = _extract_prompt_color(prompt, "#94A3B8")
        return [
            {"shape": "box", "pos": [0, 0.025, 0], "size": [0.46, 0.04, 0.34], "color": c, "metallic": 0.78},
            {"shape": "box", "pos": [0, 0.048, -0.04], "size": [0.38, 0.01, 0.16], "color": "#0F172A"},
            {"shape": "box", "pos": [0, 0.048, 0.10], "size": [0.14, 0.008, 0.09], "color": "#334155"},
            {"shape": "box", "pos": [0, 0.21, -0.16], "rot": [-15, 0, 0], "size": [0.46, 0.34, 0.028], "color": c, "metallic": 0.78},
            {"shape": "box", "pos": [0, 0.21, -0.144], "rot": [-15, 0, 0], "size": [0.41, 0.28, 0.01], "color": "#38BDF8", "emissive": [0.22, 0.78, 1.0]},
        ]
    if any(w in p for w in ("tv", "television", "monitor", "screen", "computer")):
        return [
            {"shape": "box", "pos": [0, 0.03, 0], "size": [0.68, 0.05, 0.32], "color": "#1E293B", "metallic": 0.7},
            {"shape": "cylinder", "pos": [0, 0.20, -0.06], "size": [0.12, 0.32, 0.10], "color": "#334155", "metallic": 0.75},
            {"shape": "box", "pos": [0, 0.68, -0.02], "size": [1.55, 0.90, 0.07], "color": "#0F172A", "metallic": 0.4},
            {"shape": "box", "pos": [0, 0.68, 0.02], "size": [1.44, 0.80, 0.02], "color": "#38BDF8", "emissive": [0.22, 0.75, 0.98]},
            {"shape": "box", "pos": [0, 0.26, 0.02], "size": [0.95, 0.07, 0.06], "color": "#1E293B"},
        ]
    if any(w in p for w in ("comb", "hairbrush", "brush")):
        c = _extract_prompt_color(prompt, "#0F172A")
        parts = [{"shape": "box", "pos": [0, 0.26, 0], "size": [1.10, 0.10, 0.08], "color": c, "metallic": 0.2}]
        for i in range(11):
            x = -0.46 + i * 0.092
            parts.append({"shape": "box", "pos": [x, 0.12, 0], "size": [0.032, 0.24, 0.04], "color": c})
        return parts
    if any(w in p for w in ("camera",)):
        return [
            {"shape": "box", "pos": [0, 0.24, 0], "size": [0.58, 0.36, 0.24], "color": "#1E293B", "metallic": 0.55},
            {"shape": "box", "pos": [-0.14, 0.45, 0], "size": [0.18, 0.08, 0.14], "color": "chrome", "metallic": 0.88},
            {"shape": "cylinder", "pos": [0.04, 0.24, 0.20], "rot": [90, 0, 0], "size": [0.24, 0.22, 0.24], "color": "#0F172A", "metallic": 0.8},
            {"shape": "cylinder", "pos": [0.04, 0.24, 0.32], "rot": [90, 0, 0], "size": [0.18, 0.04, 0.18], "color": "#38BDF8", "emissive": [0.1, 0.45, 0.8], "alpha": 0.75},
        ]
    if any(w in p for w in ("headphone", "headset", "earphone")):
        c = _extract_prompt_color(prompt, "#2563EB")
        return [
            {"shape": "cylinder", "pos": [-0.26, 0.24, 0], "rot": [0, 0, 90], "size": [0.26, 0.12, 0.26], "color": c},
            {"shape": "cylinder", "pos": [0.26, 0.24, 0], "rot": [0, 0, 90], "size": [0.26, 0.12, 0.26], "color": c},
            {"shape": "box", "pos": [-0.28, 0.48, 0], "rot": [0, 0, -14], "size": [0.06, 0.38, 0.10], "color": "chrome", "metallic": 0.85},
            {"shape": "box", "pos": [0.28, 0.48, 0], "rot": [0, 0, 14], "size": [0.06, 0.38, 0.10], "color": "chrome", "metallic": 0.85},
            {"shape": "box", "pos": [0, 0.66, 0], "size": [0.48, 0.08, 0.12], "color": "#1E293B"},
        ]
    if any(w in p for w in ("umbrella", "parasol")):
        c = _extract_prompt_color(prompt, "#EF4444")
        return [
            {"shape": "cylinder", "pos": [0, 0.62, 0], "size": [0.05, 1.24, 0.05], "color": "chrome", "metallic": 0.85},
            {"shape": "cone", "pos": [0, 1.20, 0], "size": [1.35, 0.38, 1.35], "color": c},
            {"shape": "box", "pos": [0.08, 0.05, 0], "size": [0.18, 0.08, 0.06], "color": "wood"},
        ]
    if any(w in p for w in ("clock", "watch")):
        return [
            {"shape": "cylinder", "pos": [0, 0.42, 0], "rot": [90, 0, 0], "size": [0.78, 0.12, 0.78], "color": "gold", "metallic": 0.85},
            {"shape": "cylinder", "pos": [0, 0.42, 0.05], "rot": [90, 0, 0], "size": [0.66, 0.04, 0.66], "color": "#FFFFFF"},
            {"shape": "box", "pos": [0, 0.50, 0.08], "size": [0.04, 0.22, 0.02], "color": "#0F172A"},
            {"shape": "box", "pos": [0.09, 0.42, 0.08], "size": [0.18, 0.035, 0.02], "color": "#DC2626"},
        ]
    if any(w in p for w in ("pizza",)):
        return [
            {"shape": "cylinder", "pos": [0, 0.04, 0], "size": [0.95, 0.08, 0.95], "color": "#D97706"},
            {"shape": "cylinder", "pos": [0, 0.085, 0], "size": [0.84, 0.02, 0.84], "color": "#FACC15"},
            {"shape": "cylinder", "pos": [-0.18, 0.10, 0.14], "size": [0.14, 0.02, 0.14], "color": "#DC2626"},
            {"shape": "cylinder", "pos": [0.20, 0.10, -0.10], "size": [0.14, 0.02, 0.14], "color": "#DC2626"},
            {"shape": "cylinder", "pos": [-0.04, 0.10, -0.22], "size": [0.14, 0.02, 0.14], "color": "#DC2626"},
        ]
    if any(w in p for w in ("bench",)):
        c = _extract_prompt_color(prompt, "wood")
        return [
            {"shape": "box", "pos": [0, 0.45, 0], "size": [1.8, 0.08, 0.55], "color": c},
            {"shape": "box", "pos": [0, 0.78, -0.24], "rot": [-10, 0, 0], "size": [1.8, 0.48, 0.07], "color": c},
            {"shape": "box", "pos": [-0.78, 0.22, 0], "size": [0.10, 0.44, 0.52], "color": "#1E293B", "metallic": 0.7},
            {"shape": "box", "pos": [0.78, 0.22, 0], "size": [0.10, 0.44, 0.52], "color": "#1E293B", "metallic": 0.7},
        ]
    if any(w in p for w in ("crown",)):
        return [
            {"shape": "cylinder", "pos": [0, 0.14, 0], "size": [0.64, 0.22, 0.64], "color": "gold", "metallic": 0.9, "roughness": 0.2},
            {"shape": "cone", "pos": [0, 0.36, 0.28], "size": [0.14, 0.24, 0.14], "color": "gold", "metallic": 0.9},
            {"shape": "cone", "pos": [0, 0.36, -0.28], "size": [0.14, 0.24, 0.14], "color": "gold", "metallic": 0.9},
            {"shape": "cone", "pos": [0.28, 0.36, 0], "size": [0.14, 0.24, 0.14], "color": "gold", "metallic": 0.9},
            {"shape": "cone", "pos": [-0.28, 0.36, 0], "size": [0.14, 0.24, 0.14], "color": "gold", "metallic": 0.9},
            {"shape": "sphere", "pos": [0, 0.16, 0.33], "size": [0.10, 0.10, 0.06], "color": "#DC2626", "emissive": [0.8, 0.1, 0.1]},
        ]
    if any(w in p for w in ("phone", "mobile", "smartphone", "iphone", "tablet", "ipad")):
        is_tablet = "tablet" in p or "ipad" in p
        w = 0.52 if is_tablet else 0.34
        h = 0.72 if is_tablet else 0.66
        c = _extract_prompt_color(prompt, "#1E293B")
        return [
            {"shape": "box", "pos": [0, h * 0.5 + 0.05, 0], "rot": [-18, 0, 0], "size": [w, h, 0.045], "color": c, "metallic": 0.85, "roughness": 0.25},
            {"shape": "box", "pos": [0, h * 0.5 + 0.05, 0.024], "rot": [-18, 0, 0], "size": [w * 0.88, h * 0.86, 0.008], "color": "#38BDF8", "emissive": [0.22, 0.75, 1.0]},
            {"shape": "box", "pos": [0, h * 0.82, -0.025], "rot": [-18, 0, 0], "size": [0.10, 0.12, 0.015], "color": "#0F172A", "metallic": 0.9},
        ]
    if any(w in p for w in ("bag", "backpack", "suitcase", "luggage", "handbag", "purse", "satchel")):
        c = _extract_prompt_color(prompt, "#1D4ED8")
        return [
            {"shape": "box", "pos": [0, 0.38, 0], "size": [0.56, 0.66, 0.28], "color": c, "roughness": 0.7},
            {"shape": "box", "pos": [0, 0.26, 0.16], "size": [0.42, 0.34, 0.10], "color": c, "roughness": 0.7},
            {"shape": "box", "pos": [0, 0.42, 0.215], "size": [0.34, 0.03, 0.02], "color": "chrome", "metallic": 0.85},
            {"shape": "box", "pos": [0, 0.75, 0], "size": [0.20, 0.08, 0.05], "color": "#0F172A"},
            {"shape": "box", "pos": [-0.16, 0.38, -0.17], "size": [0.08, 0.52, 0.05], "color": "#0F172A"},
            {"shape": "box", "pos": [0.16, 0.38, -0.17], "size": [0.08, 0.52, 0.05], "color": "#0F172A"},
        ]
    if any(w in p for w in ("hammer", "axe")):
        return [
            {"shape": "cylinder", "pos": [0, 0.45, 0], "size": [0.08, 0.90, 0.08], "color": "wood"},
            {"shape": "box", "pos": [0, 0.88, 0], "size": [0.54, 0.22, 0.22], "color": "chrome", "metallic": 0.88},
        ]
    if any(w in p for w in ("mug", "cup", "bottle", "trophy")):
        c = _extract_prompt_color(prompt, "#F59E0B" if "trophy" in p else "#38BDF8")
        return [
            {"shape": "cylinder", "pos": [0, 0.22, 0], "size": [0.28, 0.44, 0.28], "color": c, "metallic": 0.8 if "trophy" in p else 0.1},
            {"shape": "box", "pos": [0.18, 0.22, 0], "size": [0.10, 0.22, 0.06], "color": c},
        ]
    return None


def synthesize_procedural_parts(prompt: str) -> list[dict[str, Any]]:
    """Map any prompt to rich multi-part 3D geometry (never returning a bare pedestal lamp)."""
    p = prompt.lower()

    if any(w in p for w in ("lorry", "semi", "truck", "tanker", "dump", "ambulance", "van", "pickup", "tractor")):
        return _build_lorry(prompt)
    if any(w in p for w in ("bus", "coach")):
        return _build_bus(prompt)
    if any(w in p for w in ("car", "sedan", "suv", "jeep", "taxi", "cab", "police", "vehicle", "sports", "lamborghini", "ferrari", "porsche", "bugatti", "tesla", "bmw", "audi", "mercedes", "mustang", "supercar", "race")):
        return _build_car(prompt)
    if any(w in p for w in ("helicopter", "chopper")):
        return _build_helicopter(prompt)
    if any(w in p for w in ("airplane", "plane", "jet", "aircraft", "drone", "quadcopter")):
        return _build_airplane(prompt)
    if any(w in p for w in ("train", "locomotive", "subway", "tram")):
        return _build_train(prompt)
    if any(w in p for w in ("motorcycle", "motorbike")):
        return _build_bike(prompt, is_moto=True)
    if any(w in p for w in ("bicycle", "bike", "cycle")):
        return _build_bike(prompt, is_moto=False)
    if any(w in p for w in ("boat", "ship", "yacht", "sailboat", "submarine", "pirate")):
        return _build_boat(prompt)
    if any(w in p for w in ("rocket", "spaceship", "shuttle")):
        col = _extract_prompt_color(prompt, "#F8FAFC")
        return [
            {"shape": "cylinder", "pos": [0, 1.0, 0], "size": [0.65, 1.65, 0.65], "color": col, "metallic": 0.4},
            {"shape": "cone", "pos": [0, 2.15, 0], "size": [0.65, 0.72, 0.65], "color": "#DC2626"},
            {"shape": "wedge", "pos": [-0.45, 0.35, 0], "rot": [0, 90, 0], "size": [0.12, 0.62, 0.45], "color": "#DC2626"},
            {"shape": "wedge", "pos": [0.45, 0.35, 0], "rot": [0, -90, 0], "size": [0.12, 0.62, 0.45], "color": "#DC2626"},
        ]
    if any(w in p for w in ("ufo", "saucer")):
        return [
            {"shape": "cylinder", "pos": [0, 0.52, 0], "size": [2.2, 0.24, 2.2], "color": "silver", "metallic": 0.88},
            {"shape": "sphere", "pos": [0, 0.72, 0], "size": [1.05, 0.62, 1.05], "color": "#38BDF8", "emissive": [0.2, 0.8, 1.0], "alpha": 0.65},
            {"shape": "cylinder", "pos": [0, 0.22, 0], "size": [0.75, 0.44, 0.75], "color": "#22D3EE", "emissive": [0.1, 0.8, 0.9], "alpha": 0.35},
        ]
    if any(w in p for w in ("castle", "fort", "palace")):
        return _build_castle(prompt)
    if any(w in p for w in ("house", "cabin", "cottage", "hut", "building")):
        return _build_house(prompt)
    if any(w in p for w in ("bridge", "tower", "eiffel", "lighthouse", "windmill")):
        return _build_tower_or_bridge(prompt)
    if any(w in p for w in ("robot", "mech", "android", "astronaut", "character", "person", "knight")):
        return _build_robot(prompt)
    if any(w in p for w in ("dog", "cat", "horse", "elephant", "dino", "trex", "dragon", "animal", "lion")):
        return _build_animal(prompt)

    furniture = _build_furniture_or_prop(prompt)
    if furniture is not None:
        return furniture

    # Deterministic modular artifact for truly unknown prompts (multi-ring geometric sculpture, NOT a pedestal lamp)
    digest = hashlib.sha256(p.encode("utf-8")).digest()
    col = _extract_prompt_color(prompt, "#38BDF8")
    sec = f"#{digest[0]:02x}{digest[1]:02x}{digest[2]:02x}"
    return [
        {"shape": "cylinder", "pos": [0, 0.14, 0], "size": [1.1, 0.28, 1.1], "color": "#1E293B", "metallic": 0.6},
        {"shape": "box", "pos": [0, 0.62, 0], "rot": [0, float(digest[3] % 45), 0], "size": [0.85, 0.68, 0.85], "color": col, "metallic": 0.35},
        {"shape": "sphere", "pos": [0, 1.24, 0], "size": [0.56, 0.56, 0.56], "color": sec, "metallic": 0.55},
        {"shape": "box", "pos": [-0.52, 0.72, 0], "size": [0.18, 0.52, 0.32], "color": "#94A3B8", "metallic": 0.75},
        {"shape": "box", "pos": [0.52, 0.72, 0], "size": [0.18, 0.52, 0.32], "color": "#94A3B8", "metallic": 0.75},
    ]
