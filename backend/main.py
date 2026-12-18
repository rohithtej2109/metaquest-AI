import base64
import json
import os
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from google import genai

from local_fallback import parse_command_local, transcribe_audio_fallback
from schemas import (
    ParseAudioRequest,
    ParseAudioResponse,
    ParseCommandRequest,
    SCENE_TOOLS,
    ToolCall,
)

load_dotenv(override=True)

SYSTEM_INSTRUCTION = """You translate spoken 3D scene-building commands into Unity scene tool calls.
Rules:
1. NEVER invent raw 3D coordinates. Use the supplied `hit_point` [x, y, z] for spawning/moving (offset neighboring items only when spawning multiple objects in one scenario).
2. For ANY object not explicitly in `available_assets`, ALWAYS use `spawn_procedural_object` and synthesize a clean, recognizable multi-part 3D model (4-14 parts using cube, sphere, cylinder, capsule, cone) with realistic proportions, local_pos (relative to base y=0), local_rot, local_scale, and colors.
3. For edits (`move_object`, `rotate_object`, `scale_object`, `set_material_color`, `delete_object`), use the exact supplied `selected_object_id` or `"last_spawned"`.
4. Emit one or more tool calls in execution order. Do not reply with plain text."""

app = FastAPI(title="Voice 3D Scene Builder Backend")

_client: Optional[genai.Client] = None
_cached_key: Optional[str] = None


def _resolve_api_key() -> str:
    load_dotenv(override=True)
    for var_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = os.getenv(var_name, "").strip()
        if val and val != "your_key_here":
            return val
    return ""


def get_client() -> Optional[genai.Client]:
    global _client, _cached_key
    api_key = _resolve_api_key()
    if not api_key:
        return None
    if _client is None or _cached_key != api_key:
        _client = genai.Client(api_key=api_key)
        _cached_key = api_key
    return _client


@app.get("/health")
def health() -> dict[str, object]:
    api_key = _resolve_api_key()
    return {
        "status": "ok",
        "gemini_configured": bool(api_key),
        "mode": "gemini" if api_key else "local_fallback",
        "model": os.getenv("GEMINI_MODEL", "gemini-4-hydrogen"),
    }


@app.post("/parse-command", response_model=list[ToolCall])
def parse_command(req: ParseCommandRequest) -> list[ToolCall]:
    client = get_client()
    if client is None:
        return parse_command_local(
            req.transcript,
            req.hit_point,
            req.selected_object_id or "",
            req.available_assets,
        )

    model = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen")
    user_context = {
        "transcript": req.transcript,
        "hit_point": req.hit_point,
        "selected_object_id": req.selected_object_id or "",
        "available_assets": req.available_assets,
    }

    try:
        interaction = client.interactions.create(
            model=model,
            system_instruction=SYSTEM_INSTRUCTION,
            input=json.dumps(user_context),
            tools=SCENE_TOOLS,
            generation_config={"tool_choice": "any"},
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Gemini API error: {exc}") from exc

    tool_calls: list[ToolCall] = []
    for step in getattr(interaction, "steps", []) or []:
        if getattr(step, "type", None) == "function_call":
            args = getattr(step, "arguments", None) or {}
            if isinstance(args, str):
                args = json.loads(args)
            tool_calls.append(ToolCall(tool=step.name, args=dict(args)))

    return tool_calls


@app.post("/parse-audio", response_model=ParseAudioResponse)
def parse_audio(req: ParseAudioRequest) -> ParseAudioResponse:
    client = get_client()
    if client is None:
        wav_bytes = base64.b64decode(req.audio_base64)
        transcript = transcribe_audio_fallback(wav_bytes)
        if not transcript:
            return ParseAudioResponse(transcript="", commands=[])
        commands = parse_command_local(
            transcript,
            req.hit_point,
            req.selected_object_id or "",
            req.available_assets,
        )
        return ParseAudioResponse(transcript=transcript, commands=commands)

    model = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen")
    try:
        transcribe_interaction = client.interactions.create(
            model=model,
            input=[
                {
                    "type": "text",
                    "text": "Transcribe the spoken user command verbatim as plain text. Return only the transcript.",
                },
                {
                    "type": "audio",
                    "data": req.audio_base64,
                    "mime_type": req.mime_type,
                },
            ],
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Gemini transcription error: {exc}") from exc

    transcript = (getattr(transcribe_interaction, "output_text", None) or "").strip()
    if not transcript:
        return ParseAudioResponse(transcript="", commands=[])

    commands = parse_command(
        ParseCommandRequest(
            transcript=transcript,
            hit_point=req.hit_point,
            selected_object_id=req.selected_object_id,
            available_assets=req.available_assets,
        )
    )
    return ParseAudioResponse(transcript=transcript, commands=commands)
