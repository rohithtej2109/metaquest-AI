"""Gemini AI 3D Spatial Architect: decomposes any text prompt into structured multi-part .glb geometry."""

import json
import os
import re
from typing import Any, Optional

from google import genai

ARCHITECT_PROMPT = """You are a 3D Technical Artist assembling realistic low-poly 3D game props in glTF coordinates (+Y up, +Z forward, +X right, meters scale).
Given a user prompt for ANY 3D object, output ONLY valid JSON with this exact schema:
{
  "parts": [
    {
      "shape": "box | cylinder | wheel | sphere | cone | capsule | wedge",
      "pos": [x, y, z],
      "rot": [rx, ry, rz],
      "size": [sx, sy, sz],
      "color": "#RRGGBB",
      "metallic": 0.0,
      "roughness": 0.5,
      "alpha": 1.0,
      "emissive": [0.0, 0.0, 0.0]
    }
  ]
}
Rules:
1. Build 10 to 32 connected parts so the silhouette is unmistakably recognizable from every angle.
2. Rest the bottommost parts squarely at y = 0 (center y = size.y / 2). No floating disconnected parts.
3. For wheeled vehicles (lorry, truck, car, bus, bike), put "wheel" parts along left/right edges at y = diameter/2 and add chassis, cab/body, glass windshield ("alpha": 0.55), and headlights ("emissive": [1, 0.9, 0.5]).
4. "wedge" slopes high at -Z down to low at +Z; rotate via "rot" [rx, ry, rz] degrees as needed.
5. Keep all dimensions positive (0.04 to 8.0) and omit explanations or markdown."""

_VALID_SHAPES = {"box", "cylinder", "wheel", "sphere", "cone", "capsule", "wedge"}


def _extract_json_payload(raw_text: str) -> Optional[dict[str, Any]]:
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, flags=re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(cleaned[start : end + 1])
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _sanitize_parts(raw_parts: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_parts, list):
        return []

    clean: list[dict[str, Any]] = []
    min_bottom = float("inf")

    for raw in raw_parts[:36]:
        if not isinstance(raw, dict):
            continue
        shape = str(raw.get("shape", "box")).strip().lower()
        if shape not in _VALID_SHAPES:
            shape = "box"

        raw_pos = raw.get("pos") or [0.0, 0.5, 0.0]
        raw_rot = raw.get("rot") or [0.0, 0.0, 0.0]
        raw_size = raw.get("size") or [0.5, 0.5, 0.5]
        if len(raw_pos) < 3 or len(raw_size) < 3:
            continue

        pos = [max(-8.0, min(8.0, float(raw_pos[i]))) for i in range(3)]
        rot = [float(raw_rot[i]) if len(raw_rot) > i else 0.0 for i in range(3)]
        size = [max(0.03, min(10.0, abs(float(raw_size[i])))) for i in range(3)]

        bottom = pos[1] - size[1] * 0.5
        if bottom < min_bottom:
            min_bottom = bottom

        part: dict[str, Any] = {
            "shape": shape,
            "pos": pos,
            "rot": rot,
            "size": size,
            "color": raw.get("color", "#94A3B8"),
            "metallic": max(0.0, min(1.0, float(raw.get("metallic", 0.2)))),
            "roughness": max(0.05, min(1.0, float(raw.get("roughness", 0.55)))),
        }
        if raw.get("alpha") is not None:
            part["alpha"] = max(0.1, min(1.0, float(raw["alpha"])))
        if raw.get("emissive"):
            part["emissive"] = raw["emissive"]
        clean.append(part)

    # Shift entire assembly so lowest point rests squarely on y = 0 floor
    if clean and min_bottom != float("inf") and abs(min_bottom) > 0.02:
        shift = -min_bottom
        for part in clean:
            part["pos"][1] += shift

    return clean


def compose_parts_with_gemini(prompt: str, client: Optional[genai.Client], model: str) -> Optional[list[dict[str, Any]]]:
    """Ask Gemini to architect a multi-part 3D blueprint for any arbitrary object."""
    if client is None:
        return None

    user_msg = f"Design a detailed multi-part 3D model for: '{prompt}'."
    raw_text = ""

    candidates = [model]
    if model != "gemini-2.5-flash":
        candidates.append("gemini-2.5-flash")

    for m_name in candidates:
        try:
            interaction = client.interactions.create(
                model=m_name,
                system_instruction=ARCHITECT_PROMPT,
                input=user_msg,
            )
            raw_text = (getattr(interaction, "output_text", None) or "").strip()
            if raw_text:
                break
        except Exception:
            try:
                resp = client.models.generate_content(
                    model=m_name,
                    contents=f"{ARCHITECT_PROMPT}\n\nRequest: {user_msg}",
                    config={"response_mime_type": "application/json"},
                )
                raw_text = (getattr(resp, "text", None) or "").strip()
                if raw_text:
                    break
            except Exception:
                continue

    payload = _extract_json_payload(raw_text)
    if not payload:
        return None

    parts = _sanitize_parts(payload.get("parts"))
    return parts if len(parts) >= 3 else None
