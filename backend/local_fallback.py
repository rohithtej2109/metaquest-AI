import os
import re
import subprocess
import tempfile
from typing import Optional

from schemas import ToolCall

COLOR_WORDS = {
    "red", "green", "blue", "yellow", "white", "black", "gray", "grey",
    "cyan", "magenta", "orange", "purple", "pink", "brown", "wood", "gold",
}

ASSET_SYNONYMS = {
    "chair": "chair_modern",
    "seat": "chair_modern",
    "stool": "chair_modern",
    "table": "table_wood",
    "desk": "table_wood",
    "lamp": "lamp_floor",
    "light": "lamp_floor",
}

NUMBER_WORDS = {
    "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5,
}


def transcribe_wav_windows(wav_bytes: bytes) -> str:
    """Transcribe 16-bit PCM WAV bytes using Windows built-in System.Speech."""
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp.write(wav_bytes)
        wav_path = tmp.name

    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine; "
        "$rec.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar)); "
        f"$rec.SetInputToWaveFile('{wav_path}'); "
        "$res = $rec.Recognize(); "
        "$rec.Dispose(); "
        "if ($res) { Write-Output $res.Text }"
    )

    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        return (completed.stdout or "").strip()
    finally:
        if os.path.exists(wav_path):
            os.remove(wav_path)


def _match_asset(segment: str, available_assets: list[str]) -> Optional[str]:
    for asset_id in available_assets:
        if asset_id.lower() in segment:
            return asset_id
    for keyword, default_id in ASSET_SYNONYMS.items():
        if re.search(rf"\b{keyword}s?\b", segment):
            if not available_assets or default_id in available_assets:
                return default_id
            for asset_id in available_assets:
                if keyword in asset_id.lower():
                    return asset_id
    return None


def _extract_color(text: str) -> Optional[str]:
    hex_match = re.search(r"#[0-9a-fA-F]{6}\b", text)
    if hex_match:
        return hex_match.group(0)
    for color in COLOR_WORDS:
        if re.search(rf"\b{color}\b", text):
            return color
    return None


def parse_command_local(
    transcript: str,
    hit_point: list[float],
    selected_object_id: str,
    available_assets: list[str],
) -> list[ToolCall]:
    """Deterministic fallback parser when GEMINI_API_KEY is not configured."""
    lower = transcript.lower().strip()
    calls: list[ToolCall] = []

    if re.search(r"\bundo\b", lower):
        return [ToolCall(tool="undo_last_action", args={})]

    target_id = selected_object_id or "last_spawned"

    if re.search(r"\b(delete|remove)\b", lower) and selected_object_id:
        return [ToolCall(tool="delete_object", args={"object_id": selected_object_id})]

    # Check for spawn clauses split by 'and' / ','
    is_spawn = bool(re.search(r"\b(spawn|create|add|place|put|make|build)\b", lower))
    matched_any_asset = _match_asset(lower, available_assets) is not None

    if is_spawn and matched_any_asset:
        clauses = re.split(r"\band\b|,", lower)
        spawn_index = 0
        for clause in clauses:
            asset_id = _match_asset(clause, available_assets)
            if not asset_id:
                continue

            count = 1
            for word, num in NUMBER_WORDS.items():
                if re.search(rf"\b{word}\s+(?:\w+\s+)?{asset_id.split('_')[0]}", clause) or re.search(rf"\b{word}\b", clause):
                    count = num
                    break
            digit_match = re.search(r"\b([1-5])\b", clause)
            if digit_match:
                count = int(digit_match.group(1))

            color = _extract_color(clause) if len(clauses) > 1 else _extract_color(lower)
            for _ in range(count):
                pos = list(hit_point)
                if spawn_index > 0:
                    pos[0] = round(pos[0] + 0.9 * spawn_index, 3)
                calls.append(ToolCall(tool="spawn_object", args={"asset_id": asset_id, "position": pos}))
                if color:
                    calls.append(ToolCall(tool="set_material_color", args={"object_id": "last_spawned", "color": color}))
                spawn_index += 1

    elif re.search(r"\bmove\b", lower) and selected_object_id:
        calls.append(ToolCall(tool="move_object", args={"object_id": selected_object_id, "position": list(hit_point)}))

    # Color modification on existing/spawned object
    if not is_spawn or not matched_any_asset:
        color = _extract_color(lower)
        if color:
            calls.append(ToolCall(tool="set_material_color", args={"object_id": target_id, "color": color}))

    # Scale modification
    scale_match = re.search(r"\bscale\b[^0-9]*([0-9]+(?:\.[0-9]+)?)", lower)
    if scale_match:
        s = float(scale_match.group(1))
        calls.append(ToolCall(tool="scale_object", args={"object_id": target_id, "scale": [s, s, s]}))
    elif re.search(r"\b(bigger|larger|increase)\b", lower):
        calls.append(ToolCall(tool="scale_object", args={"object_id": target_id, "scale": [1.5, 1.5, 1.5]}))
    elif re.search(r"\b(smaller|shrink|tiny)\b", lower):
        calls.append(ToolCall(tool="scale_object", args={"object_id": target_id, "scale": [0.7, 0.7, 0.7]}))

    # Rotation modification
    rot_match = re.search(r"\b(?:rotate|turn)\b[^0-9\-]*(-?[0-9]+(?:\.[0-9]+)?)", lower)
    if rot_match:
        yaw = float(rot_match.group(1))
        calls.append(ToolCall(tool="rotate_object", args={"object_id": target_id, "yaw_degrees": yaw, "relative": True}))
    elif re.search(r"\bturn\s+left\b", lower):
        calls.append(ToolCall(tool="rotate_object", args={"object_id": target_id, "yaw_degrees": -90.0, "relative": True}))
    elif re.search(r"\bturn\s+right\b", lower):
        calls.append(ToolCall(tool="rotate_object", args={"object_id": target_id, "yaw_degrees": 90.0, "relative": True}))

    return calls
