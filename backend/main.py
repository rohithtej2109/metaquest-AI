import base64
import json
import os
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from google import genai

from local_fallback import parse_command_local, transcribe_audio_fallback
from providers_3d import CACHE_VERSION, JobManager, MODELS_DIR, load_cache_index, resolve_active_provider
from schemas import (
    Generate3DRequest,
    Generate3DStatus,
    ParseAudioRequest,
    ParseAudioResponse,
    ParseCommandRequest,
    SCENE_TOOLS,
    ToolCall,
)

load_dotenv(override=True)

SYSTEM_INSTRUCTION = """You translate spoken XR 3D scene-building commands into Unity scene tool calls.
Rules:
1. NEVER invent raw 3D coordinates. Always use the supplied `hit_point` [x, y, z] (offset slightly only when spawning multiple items in one scenario).
2. If the requested object matches an entry in `available_assets`, emit `spawn_object` (instant local prefab path).
3. If the requested object is a NEW or ARBITRARY 3D object not in `available_assets`, emit `generate_and_spawn_object` with a clean `prompt`, the supplied `hit_point`, `selected_object_id`, and `estimated_size_meters`.
4. For edits (`move_object`, `rotate_object`, `scale_object`, `set_material_color`, `delete_object`), use the exact supplied `selected_object_id` or `"last_spawned"`.
5. Emit one or more tool calls in execution order. Do not reply with plain text."""

app = FastAPI(title="SpeechTo3D-XR Cloud Backend")
job_manager = JobManager()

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
    load_dotenv(override=True)
    api_key = _resolve_api_key()
    provider = resolve_active_provider()
    mock_mode = provider == "procedural_3d"
    return {
        "status": "ok",
        "gemini_configured": bool(api_key),
        "mode": "gemini" if api_key else "local_fallback",
        "model": os.getenv("GEMINI_MODEL", "gemini-4-hydrogen"),
        "mock_3d_mode": mock_mode,
        "provider_3d": provider,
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
        tool_calls: list[ToolCall] = []
        for step in getattr(interaction, "steps", []) or []:
            if getattr(step, "type", None) == "function_call":
                args = getattr(step, "arguments", None) or {}
                if isinstance(args, str):
                    args = json.loads(args)
                tool_calls.append(ToolCall(tool=step.name, args=dict(args)))
        return tool_calls
    except Exception:
        # Graceful fallback if API key hits quota or transient error
        return parse_command_local(
            req.transcript,
            req.hit_point,
            req.selected_object_id or "",
            req.available_assets,
        )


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
        transcript = (getattr(transcribe_interaction, "output_text", None) or "").strip()
    except Exception:
        wav_bytes = base64.b64decode(req.audio_base64)
        transcript = transcribe_audio_fallback(wav_bytes)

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


@app.post("/generate-3d", response_model=Generate3DStatus)
def generate_3d(req: Generate3DRequest, request: Request) -> Generate3DStatus:
    load_dotenv(override=True)
    base_url = str(request.base_url).rstrip("/")
    model = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen")
    try:
        result = job_manager.start_job(
            req.prompt,
            base_url,
            req.estimated_size_meters,
            gemini_client=get_client(),
            gemini_model=model,
        )
        return Generate3DStatus(**result)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/generate-3d/{job_id}", response_model=Generate3DStatus)
def get_generate_3d_status(job_id: str) -> Generate3DStatus:
    load_dotenv(override=True)
    try:
        result = job_manager.get_job(job_id)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return Generate3DStatus(**result)


@app.get("/models/{filename}")
def serve_cached_model(filename: str) -> FileResponse:
    safe_name = os.path.basename(filename)
    full_path = os.path.join(MODELS_DIR, safe_name)
    if not os.path.exists(full_path):
        raise HTTPException(status_code=404, detail=f"Model '{safe_name}' not found.")
    return FileResponse(full_path, media_type="model/gltf-binary", filename=safe_name)


@app.get("/library")
def list_library(request: Request) -> dict[str, object]:
    base_url = str(request.base_url).rstrip("/")
    index = load_cache_index()
    generated = [
        {
            "hash": p_hash,
            "prompt": entry.get("prompt", p_hash),
            "provider": entry.get("provider", "unknown"),
            "glb_url": f"{base_url}/models/{entry['filename']}",
        }
        for p_hash, entry in sorted(index.items(), key=lambda kv: kv[1].get("updated_at", 0), reverse=True)
        if int(entry.get("cache_version", 1)) >= CACHE_VERSION
        and os.path.exists(os.path.join(MODELS_DIR, entry.get("filename", "")))
    ]
    return {"generated": generated}
