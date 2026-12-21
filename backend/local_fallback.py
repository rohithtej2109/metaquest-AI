import io
import os
import re
import subprocess
import tempfile
import wave
from typing import Optional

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


def _estimate_size_meters(prompt: str) -> float:
    p = prompt.lower()
    if any(w in p for w in ("mug", "cup", "bottle", "phone", "mobile", "smartphone", "tablet", "apple", "book", "laptop", "sword", "trophy", "comb", "bag", "backpack")):
        return 0.65
    if any(w in p for w in ("lorry", "semi", "bus", "train", "castle", "bridge", "airplane", "plane", "helicopter", "ship", "tower", "lighthouse", "windmill")):
        return 2.6
    if any(w in p for w in ("tree", "pine", "oak", "palm", "car", "lamborghini", "ferrari", "porsche", "supercar", "truck", "van", "rocket", "house", "cabin", "building", "elephant", "dino")):
        return 2.2
    if any(w in p for w in ("sofa", "couch", "bed", "bookshelf", "desk", "robot", "piano")):
        return 1.6
    return 1.25


def _clean_prompt_phrase(clause: str) -> str:
    cleaned = re.sub(
        r"^\s*(?:please\s+)?(?:spawn|spwan|spwn|create|cretae|add|place|put|make|mak|build|bulid|generate|genrate|generat|visualize|show)\s+(?:me\s+)?(?:a|an|the)?\s*",
        "",
        clause.strip(),
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\b(?:here|there|right here|in front of me|please)\b", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.")
    return cleaned


def parse_command_local(
    transcript: str,
    hit_point: list[float],
    selected_object_id: str,
    available_assets: list[str],
) -> list[ToolCall]:
    """Local intent parser routing prebuilt prefabs to spawn_object and arbitrary objects to generate_and_spawn_object."""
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
        clauses = re.split(r"\band\b|,", lower)
        spawn_index = 0
        for raw_clause in clauses:
            clause = raw_clause.strip()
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
            if prebuilt_id:
                for _ in range(count):
                    pos = list(hit_point)
                    if spawn_index > 0:
                        pos[0] = round(pos[0] + 1.1 * spawn_index, 3)
                    calls.append(ToolCall(tool="spawn_object", args={"asset_id": prebuilt_id, "position": pos}))
                    if color:
                        calls.append(ToolCall(tool="set_material_color", args={"object_id": "last_spawned", "color": color}))
                    spawn_index += 1
            else:
                gen_prompt = _clean_prompt_phrase(clause)
                if not gen_prompt:
                    continue
                est_size = _estimate_size_meters(gen_prompt)
                for _ in range(count):
                    pos = list(hit_point)
                    if spawn_index > 0:
                        pos[0] = round(pos[0] + max(1.2, est_size * 0.8) * spawn_index, 3)
                    calls.append(
                        ToolCall(
                            tool="generate_and_spawn_object",
                            args={
                                "prompt": gen_prompt,
                                "hit_point": pos,
                                "selected_object_id": selected_object_id or "",
                                "estimated_size_meters": est_size,
                            },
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
