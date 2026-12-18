import io
import os
import re
import subprocess
import tempfile
import wave
from typing import Any, Optional

import audioop
import speech_recognition as sr

from schemas import ToolCall

COLOR_WORDS = {
    "red", "green", "blue", "yellow", "white", "black", "gray", "grey",
    "cyan", "magenta", "orange", "purple", "pink", "brown", "wood", "gold",
    "silver", "teal", "lime", "navy",
}

PREBUILT_SYNONYMS = {
    "chair": "chair_modern",
    "seat": "chair_modern",
    "stool": "chair_modern",
    "table": "table_wood",
    "lamp": "lamp_floor",
}

NUMBER_WORDS = {
    "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5,
}


def normalize_wav_bytes(wav_bytes: bytes) -> bytes:
    """Normalize quiet 16-bit PCM WAV audio so speech recognizers hear low-gain mics clearly."""
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            params = wf.getparams()
            frames = wf.readframes(wf.getnframes())

        if params.sampwidth != 2 or not frames:
            return wav_bytes

        peak = audioop.max(frames, 2)
        if 0 < peak < 24000:
            factor = min(12.0, 24000.0 / peak)
            frames = audioop.mul(frames, 2, factor)

        out = io.BytesIO()
        with wave.open(out, "wb") as wf_out:
            wf_out.setparams(params)
            wf_out.writeframes(frames)
        return out.getvalue()
    except Exception:
        return wav_bytes


def transcribe_wav_windows(wav_bytes: bytes) -> str:
    """Fallback local transcription using Windows System.Speech."""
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


def transcribe_audio_fallback(wav_bytes: bytes) -> str:
    """Transcribe normalized WAV audio using Google SpeechRecognition, falling back to Windows Speech."""
    normalized = normalize_wav_bytes(wav_bytes)
    recognizer = sr.Recognizer()
    try:
        with sr.AudioFile(io.BytesIO(normalized)) as source:
            audio = recognizer.record(source)
        text = recognizer.recognize_google(audio)
        if text and text.strip():
            return text.strip()
    except Exception:
        pass

    return transcribe_wav_windows(normalized)


def _part(shape: str, pos: list[float], scale: list[float], color: str, rot: Optional[list[float]] = None) -> dict[str, Any]:
    return {
        "shape": shape,
        "local_pos": pos,
        "local_rot": rot or [0.0, 0.0, 0.0],
        "local_scale": scale,
        "color": color,
    }


def _build_procedural_parts(kind: str, accent_color: Optional[str]) -> tuple[str, list[dict[str, Any]]]:
    c = accent_color or "#3B82F6"
    k = kind.lower()

    if any(w in k for w in ("sofa", "couch")):
        c = accent_color or "#475569"
        return "sofa", [
            _part("cube", [0, 0.22, 0], [1.9, 0.28, 0.85], c),
            _part("cube", [0, 0.62, -0.34], [1.9, 0.56, 0.18], c),
            _part("cube", [-0.86, 0.44, 0], [0.18, 0.42, 0.85], c),
            _part("cube", [0.86, 0.44, 0], [0.18, 0.42, 0.85], c),
            _part("cube", [-0.82, 0.05, 0.34], [0.08, 0.1, 0.08], "#78350F"),
            _part("cube", [0.82, 0.05, 0.34], [0.08, 0.1, 0.08], "#78350F"),
            _part("cube", [-0.82, 0.05, -0.34], [0.08, 0.1, 0.08], "#78350F"),
            _part("cube", [0.82, 0.05, -0.34], [0.08, 0.1, 0.08], "#78350F"),
        ]

    if "bed" in k:
        blanket = accent_color or "#2563EB"
        return "bed", [
            _part("cube", [0, 0.2, 0], [1.5, 0.22, 2.1], "#78350F"),
            _part("cube", [0, 0.38, 0.05], [1.4, 0.2, 1.95], "#F8FAFC"),
            _part("cube", [0, 0.4, 0.35], [1.42, 0.21, 1.3], blanket),
            _part("cube", [0, 0.65, -1.0], [1.5, 0.9, 0.12], "#78350F"),
            _part("cube", [-0.36, 0.54, -0.75], [0.5, 0.12, 0.32], "#E2E8F0"),
            _part("cube", [0.36, 0.54, -0.75], [0.5, 0.12, 0.32], "#E2E8F0"),
        ]

    if any(w in k for w in ("tree", "pine", "oak", "forest")):
        leaves = accent_color or "#15803D"
        return "tree", [
            _part("cylinder", [0, 0.6, 0], [0.24, 0.6, 0.24], "#78350F"),
            _part("cone", [0, 1.45, 0], [1.3, 1.1, 1.3], leaves),
            _part("cone", [0, 2.05, 0], [0.98, 0.95, 0.98], leaves),
            _part("cone", [0, 2.55, 0], [0.66, 0.75, 0.66], leaves),
        ]

    if any(w in k for w in ("car", "truck", "vehicle")):
        body = accent_color or "#DC2626"
        return "car", [
            _part("cube", [0, 0.42, 0], [1.45, 0.42, 2.7], body),
            _part("cube", [0, 0.82, -0.15], [1.22, 0.38, 1.4], body),
            _part("cube", [0, 0.82, 0.52], [1.14, 0.3, 0.12], "#BAE6FD"),
            _part("cylinder", [-0.74, 0.24, 0.8], [0.46, 0.14, 0.46], "#1E293B", [0, 0, 90]),
            _part("cylinder", [0.74, 0.24, 0.8], [0.46, 0.14, 0.46], "#1E293B", [0, 0, 90]),
            _part("cylinder", [-0.74, 0.24, -0.8], [0.46, 0.14, 0.46], "#1E293B", [0, 0, 90]),
            _part("cylinder", [0.74, 0.24, -0.8], [0.46, 0.14, 0.46], "#1E293B", [0, 0, 90]),
            _part("sphere", [-0.48, 0.44, 1.34], [0.18, 0.14, 0.08], "#FEF08A"),
            _part("sphere", [0.48, 0.44, 1.34], [0.18, 0.14, 0.08], "#FEF08A"),
        ]

    if any(w in k for w in ("rocket", "spaceship")):
        hull = accent_color or "#E2E8F0"
        return "rocket", [
            _part("cylinder", [0, 1.15, 0], [0.55, 0.9, 0.55], hull),
            _part("cone", [0, 2.35, 0], [0.58, 0.75, 0.58], "#EF4444"),
            _part("sphere", [0, 1.35, 0.24], [0.24, 0.24, 0.16], "#38BDF8"),
            _part("cube", [-0.38, 0.4, 0], [0.28, 0.5, 0.08], "#EF4444", [0, 0, 20]),
            _part("cube", [0.38, 0.4, 0], [0.28, 0.5, 0.08], "#EF4444", [0, 0, -20]),
            _part("cone", [0, 0.15, 0], [0.38, 0.35, 0.38], "#F97316", [180, 0, 0]),
        ]

    if any(w in k for w in ("house", "cabin", "hut", "building")):
        wall = accent_color or "#E2E8F0"
        return "house", [
            _part("cube", [0, 0.7, 0], [2.0, 1.4, 1.8], wall),
            _part("cone", [0, 1.85, 0], [2.45, 0.95, 2.25], "#B91C1C", [0, 45, 0]),
            _part("cube", [0, 0.45, 0.91], [0.44, 0.9, 0.06], "#78350F"),
            _part("cube", [-0.55, 0.8, 0.91], [0.38, 0.36, 0.06], "#7DD3FC"),
            _part("cube", [0.55, 0.8, 0.91], [0.38, 0.36, 0.06], "#7DD3FC"),
        ]

    if "robot" in k:
        metal = accent_color or "#64748B"
        return "robot", [
            _part("cube", [-0.16, 0.35, 0], [0.16, 0.7, 0.18], metal),
            _part("cube", [0.16, 0.35, 0], [0.16, 0.7, 0.18], metal),
            _part("cube", [0, 1.05, 0], [0.62, 0.72, 0.38], metal),
            _part("cube", [-0.44, 1.05, 0], [0.16, 0.62, 0.16], "#94A3B8"),
            _part("cube", [0.44, 1.05, 0], [0.16, 0.62, 0.16], "#94A3B8"),
            _part("cube", [0, 1.62, 0], [0.42, 0.38, 0.38], "#CBD5E1"),
            _part("sphere", [-0.1, 1.64, 0.19], [0.09, 0.09, 0.06], "#38BDF8"),
            _part("sphere", [0.1, 1.64, 0.19], [0.09, 0.09, 0.06], "#38BDF8"),
            _part("cylinder", [0, 1.9, 0], [0.04, 0.12, 0.04], "#F59E0B"),
        ]

    if "snowman" in k:
        return "snowman", [
            _part("sphere", [0, 0.42, 0], [0.85, 0.85, 0.85], "#F8FAFC"),
            _part("sphere", [0, 1.05, 0], [0.6, 0.6, 0.6], "#F8FAFC"),
            _part("sphere", [0, 1.52, 0], [0.42, 0.42, 0.42], "#F8FAFC"),
            _part("cone", [0, 1.52, 0.28], [0.08, 0.24, 0.08], "#F97316", [90, 0, 0]),
            _part("cylinder", [0, 1.76, 0], [0.45, 0.03, 0.45], accent_color or "#1E293B"),
            _part("cylinder", [0, 1.9, 0], [0.28, 0.14, 0.28], accent_color or "#1E293B"),
        ]

    if any(w in k for w in ("bookshelf", "shelf", "cabinet", "wardrobe")):
        wood = accent_color or "#78350F"
        return "bookshelf", [
            _part("cube", [-0.55, 0.9, 0], [0.06, 1.8, 0.4], wood),
            _part("cube", [0.55, 0.9, 0], [0.06, 1.8, 0.4], wood),
            _part("cube", [0, 0.9, -0.18], [1.14, 1.8, 0.04], wood),
            _part("cube", [0, 0.06, 0], [1.1, 0.06, 0.38], wood),
            _part("cube", [0, 0.62, 0], [1.1, 0.05, 0.38], wood),
            _part("cube", [0, 1.18, 0], [1.1, 0.05, 0.38], wood),
            _part("cube", [0, 1.76, 0], [1.16, 0.06, 0.4], wood),
            _part("cube", [-0.28, 0.78, 0], [0.08, 0.26, 0.24], "#EF4444"),
            _part("cube", [-0.18, 0.79, 0], [0.08, 0.28, 0.24], "#3B82F6"),
            _part("cube", [0.18, 1.34, 0], [0.08, 0.26, 0.24], "#22C55E"),
        ]

    if any(w in k for w in ("campfire", "fire", "bonfire")):
        return "campfire", [
            _part("cylinder", [0, 0.08, 0], [0.12, 0.45, 0.12], "#78350F", [90, 25, 0]),
            _part("cylinder", [0, 0.08, 0], [0.12, 0.45, 0.12], "#78350F", [90, -40, 0]),
            _part("cone", [0, 0.38, 0], [0.42, 0.65, 0.42], "#F97316"),
            _part("cone", [0, 0.32, 0], [0.24, 0.45, 0.24], "#FACC15"),
        ]

    if any(w in k for w in ("tv", "monitor", "screen", "computer", "laptop")):
        return "monitor", [
            _part("cube", [0, 0.04, 0], [0.55, 0.05, 0.36], "#334155"),
            _part("cylinder", [0, 0.22, -0.04], [0.08, 0.18, 0.08], "#475569"),
            _part("cube", [0, 0.62, 0], [1.28, 0.74, 0.07], "#0F172A"),
            _part("cube", [0, 0.62, 0.036], [1.18, 0.64, 0.01], accent_color or "#38BDF8"),
        ]

    if any(w in k for w in ("plant", "flower", "pot")):
        return "potted_plant", [
            _part("cylinder", [0, 0.2, 0], [0.36, 0.2, 0.36], accent_color or "#B45309"),
            _part("sphere", [0, 0.56, 0], [0.42, 0.38, 0.42], "#16A34A"),
            _part("sphere", [-0.14, 0.66, 0.1], [0.24, 0.24, 0.24], "#22C55E"),
            _part("sphere", [0.14, 0.64, -0.08], [0.22, 0.22, 0.22], "#15803D"),
        ]

    if any(w in k for w in ("bench", "seat")):
        wood = accent_color or "#92400E"
        return "bench", [
            _part("cube", [0, 0.42, 0], [1.5, 0.08, 0.48], wood),
            _part("cube", [0, 0.75, -0.2], [1.5, 0.45, 0.07], wood),
            _part("cube", [-0.65, 0.2, 0], [0.08, 0.4, 0.44], "#334155"),
            _part("cube", [0.65, 0.2, 0], [0.08, 0.4, 0.44], "#334155"),
        ]

    if any(w in k for w in ("mug", "cup", "bottle")):
        return "mug", [
            _part("cylinder", [0, 0.18, 0], [0.22, 0.18, 0.22], accent_color or "#F8FAFC"),
            _part("cube", [0.14, 0.18, 0], [0.08, 0.16, 0.04], accent_color or "#F8FAFC"),
        ]

    if any(w in k for w in ("desk",)):
        wood = accent_color or "#92400E"
        return "desk", [
            _part("cube", [0, 0.74, 0], [1.5, 0.06, 0.75], wood),
            _part("cube", [-0.68, 0.36, 0], [0.06, 0.72, 0.7], "#1E293B"),
            _part("cube", [0.54, 0.36, 0], [0.34, 0.72, 0.7], wood),
        ]

    if any(w in k for w in ("arch", "gate")):
        stone = accent_color or "#94A3B8"
        return "arch", [
            _part("cube", [-0.65, 0.9, 0], [0.28, 1.8, 0.32], stone),
            _part("cube", [0.65, 0.9, 0], [0.28, 1.8, 0.32], stone),
            _part("cube", [0, 1.9, 0], [1.65, 0.28, 0.36], stone),
        ]

    if any(w in k for w in ("stairs", "staircase", "steps")):
        stone = accent_color or "#64748B"
        return "stairs", [
            _part("cube", [0, 0.12, -0.45], [1.0, 0.24, 0.3], stone),
            _part("cube", [0, 0.24, -0.15], [1.0, 0.48, 0.3], stone),
            _part("cube", [0, 0.36, 0.15], [1.0, 0.72, 0.3], stone),
            _part("cube", [0, 0.48, 0.45], [1.0, 0.96, 0.3], stone),
        ]

    if any(w in k for w in ("crate", "box", "chest")):
        return "crate", [
            _part("cube", [0, 0.35, 0], [0.7, 0.7, 0.7], accent_color or "#B45309"),
            _part("cube", [0, 0.71, 0], [0.74, 0.06, 0.74], "#78350F"),
        ]

    if any(w in k for w in ("pillar", "column", "tower")):
        return "pillar", [
            _part("cube", [0, 0.1, 0], [0.62, 0.2, 0.62], "#64748B"),
            _part("cylinder", [0, 1.05, 0], [0.42, 0.85, 0.42], accent_color or "#CBD5E1"),
            _part("cube", [0, 1.95, 0], [0.62, 0.16, 0.62], "#64748B"),
        ]

    # Generic spontaneous shape synthesizer for any unrecognized object name
    clean_name = re.sub(r"[^a-z0-9_]+", "_", k).strip("_") or "custom_object"
    shape = "cube"
    if any(w in k for w in ("ball", "orb", "planet", "sphere", "globe")):
        shape = "sphere"
    elif any(w in k for w in ("cone", "pyramid", "tent", "crystal")):
        shape = "cone"
    elif any(w in k for w in ("barrel", "drum", "pipe", "cylinder")):
        shape = "cylinder"

    return clean_name, [
        _part("cylinder", [0, 0.05, 0], [0.68, 0.05, 0.68], "#334155"),
        _part(shape, [0, 0.55, 0], [0.65, 0.85, 0.65], c),
        _part("sphere", [0, 1.12, 0], [0.24, 0.24, 0.24], "#F8FAFC"),
    ]


def _extract_color(text: str) -> Optional[str]:
    hex_match = re.search(r"#[0-9a-fA-F]{6}\b", text)
    if hex_match:
        return hex_match.group(0)
    for color in COLOR_WORDS:
        if re.search(rf"\b{color}\b", text):
            return color
    return None


def _match_prebuilt(clause: str, available_assets: list[str]) -> Optional[str]:
    for asset_id in available_assets:
        if asset_id.lower() in clause:
            return asset_id
    for keyword, default_id in PREBUILT_SYNONYMS.items():
        if re.search(rf"\b{keyword}s?\b", clause) and (not available_assets or default_id in available_assets):
            return default_id
    return None


def _extract_procedural_noun(clause: str) -> Optional[str]:
    known_keywords = (
        "sofa", "couch", "bed", "tree", "pine", "oak", "car", "truck", "vehicle",
        "rocket", "spaceship", "house", "cabin", "hut", "building", "robot",
        "snowman", "bookshelf", "shelf", "cabinet", "wardrobe", "campfire", "fire",
        "bonfire", "tv", "monitor", "screen", "computer", "laptop", "plant", "flower",
        "bench", "mug", "cup", "bottle", "desk", "arch", "gate", "stairs", "staircase",
        "crate", "box", "chest", "pillar", "column", "tower", "ball", "orb", "planet",
        "pyramid", "tent", "crystal", "barrel", "sculpture", "statue",
    )
    for kw in known_keywords:
        if re.search(rf"\b{kw}s?\b", clause):
            return kw

    # Otherwise extract trailing noun after spawn verb/article/color
    cleaned = re.sub(r"\b(spawn|create|add|place|put|make|build|visualize|generate|show|me|a|an|the|here|there|with|and)\b", " ", clause)
    for c in COLOR_WORDS:
        cleaned = re.sub(rf"\b{c}\b", " ", cleaned)
    tokens = [t for t in re.findall(r"[a-z]+", cleaned) if t not in NUMBER_WORDS]
    return tokens[-1] if tokens else None


def parse_command_local(
    transcript: str,
    hit_point: list[float],
    selected_object_id: str,
    available_assets: list[str],
) -> list[ToolCall]:
    """Deterministic fallback supporting prebuilt prefabs AND spontaneous procedural 3D objects."""
    lower = transcript.lower().strip()
    calls: list[ToolCall] = []

    if re.search(r"\bundo\b", lower):
        return [ToolCall(tool="undo_last_action", args={})]

    target_id = selected_object_id or "last_spawned"

    if re.search(r"\b(delete|remove)\b", lower) and selected_object_id:
        return [ToolCall(tool="delete_object", args={"object_id": selected_object_id})]

    is_modify_only = bool(re.search(r"\b(scale|rotate|turn|move|color|paint)\b", lower)) and not re.search(
        r"\b(spawn|create|add|place|put|build|visualize|generate|show)\b", lower
    )

    if not is_modify_only:
        clauses = re.split(r"\band\b|,|\bwith\b", lower)
        spawn_index = 0
        for clause in clauses:
            clause = clause.strip()
            if not clause:
                continue

            color = _extract_color(clause) if len(clauses) > 1 else _extract_color(lower)
            count = 1
            for word, num in NUMBER_WORDS.items():
                if re.search(rf"\b{word}\b", clause):
                    count = num
                    break
            digit_match = re.search(r"\b([1-5])\b", clause)
            if digit_match:
                count = int(digit_match.group(1))

            prebuilt_id = _match_prebuilt(clause, available_assets)
            proc_noun = _extract_procedural_noun(clause)

            if prebuilt_id:
                for _ in range(count):
                    pos = list(hit_point)
                    if spawn_index > 0:
                        pos[0] = round(pos[0] + 1.1 * spawn_index, 3)
                    calls.append(ToolCall(tool="spawn_object", args={"asset_id": prebuilt_id, "position": pos}))
                    if color:
                        calls.append(ToolCall(tool="set_material_color", args={"object_id": "last_spawned", "color": color}))
                    spawn_index += 1
            elif proc_noun:
                obj_name, parts = _build_procedural_parts(proc_noun, color)
                for _ in range(count):
                    pos = list(hit_point)
                    if spawn_index > 0:
                        pos[0] = round(pos[0] + 1.4 * spawn_index, 3)
                    calls.append(
                        ToolCall(
                            tool="spawn_procedural_object",
                            args={"object_name": obj_name, "position": pos, "parts": parts},
                        )
                    )
                    spawn_index += 1

    if calls:
        return calls

    if re.search(r"\bmove\b", lower) and selected_object_id:
        calls.append(ToolCall(tool="move_object", args={"object_id": selected_object_id, "position": list(hit_point)}))

    color = _extract_color(lower)
    if color:
        calls.append(ToolCall(tool="set_material_color", args={"object_id": target_id, "color": color}))

    scale_match = re.search(r"\bscale\b[^0-9]*([0-9]+(?:\.[0-9]+)?)", lower)
    if scale_match:
        s = float(scale_match.group(1))
        calls.append(ToolCall(tool="scale_object", args={"object_id": target_id, "scale": [s, s, s]}))
    elif re.search(r"\b(bigger|larger|increase)\b", lower):
        calls.append(ToolCall(tool="scale_object", args={"object_id": target_id, "scale": [1.5, 1.5, 1.5]}))
    elif re.search(r"\b(smaller|shrink|tiny)\b", lower):
        calls.append(ToolCall(tool="scale_object", args={"object_id": target_id, "scale": [0.7, 0.7, 0.7]}))

    rot_match = re.search(r"\b(?:rotate|turn)\b[^0-9\-]*(-?[0-9]+(?:\.[0-9]+)?)", lower)
    if rot_match:
        yaw = float(rot_match.group(1))
        calls.append(ToolCall(tool="rotate_object", args={"object_id": target_id, "yaw_degrees": yaw, "relative": True}))
    elif re.search(r"\bturn\s+left\b", lower):
        calls.append(ToolCall(tool="rotate_object", args={"object_id": target_id, "yaw_degrees": -90.0, "relative": True}))
    elif re.search(r"\bturn\s+right\b", lower):
        calls.append(ToolCall(tool="rotate_object", args={"object_id": target_id, "yaw_degrees": 90.0, "relative": True}))

    return calls
