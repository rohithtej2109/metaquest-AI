"""Cloud & AI 3D generation job orchestration (Meshy, Tripo3D, Gemini 3D Architect, Smart Procedural 3D)."""

import hashlib
import json
import os
import re
import time
import uuid
from typing import Any, Optional

import requests
from google import genai

from ai_3d_composer import compose_parts_with_gemini
from glb_builder import compile_parts_to_glb
from procedural_3d import synthesize_procedural_parts

CACHE_VERSION = 5
CACHE_DIR = os.path.join(os.path.dirname(__file__), "cache")
MODELS_DIR = os.path.join(CACHE_DIR, "models")
CACHE_INDEX_PATH = os.path.join(CACHE_DIR, "model_cache.json")


def normalize_prompt(prompt: str) -> str:
    return re.sub(r"\s+", " ", prompt.strip().lower())


def hash_prompt(prompt: str) -> str:
    return hashlib.sha256(normalize_prompt(prompt).encode("utf-8")).hexdigest()[:16]


def load_cache_index() -> dict[str, dict[str, Any]]:
    if not os.path.exists(CACHE_INDEX_PATH):
        return {}
    try:
        with open(CACHE_INDEX_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cache_entry(prompt_hash: str, prompt: str, filename: str, provider: str) -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)
    index = load_cache_index()
    index[prompt_hash] = {
        "prompt": prompt,
        "normalized": normalize_prompt(prompt),
        "filename": filename,
        "provider": provider,
        "cache_version": CACHE_VERSION,
        "updated_at": time.time(),
    }
    with open(CACHE_INDEX_PATH, "w", encoding="utf-8") as f:
        json.dump(index, f, indent=2)


def _valid_env_key(name: str) -> str:
    val = os.getenv(name, "").strip()
    if not val or val.startswith("your_") or val == "changeme":
        return ""
    return val


def resolve_active_provider() -> str:
    """Resolve the active 3D generation backend without returning stale dummy mocks."""
    explicit = os.getenv("TEXT_TO_3D_PROVIDER", "auto").strip().lower()
    mock_flag = os.getenv("MOCK_3D_MODE", "true").strip().lower() in ("1", "true", "yes")

    has_meshy = bool(_valid_env_key("MESHY_API_KEY"))
    has_tripo = bool(_valid_env_key("TRIPO_API_KEY"))
    has_gemini = bool(_valid_env_key("GEMINI_API_KEY") or _valid_env_key("GOOGLE_API_KEY"))

    if explicit in ("meshy", "tripo") and not mock_flag:
        return explicit
    if explicit == "gemini" and has_gemini:
        return "gemini_3d"
    if explicit == "procedural":
        return "procedural_3d"

    if explicit == "auto":
        if not mock_flag:
            if has_meshy:
                return "meshy"
            if has_tripo:
                return "tripo"
        if has_gemini:
            return "gemini_3d"
        return "procedural_3d"

    # Legacy MOCK_3D_MODE=true fallback
    return "gemini_3d" if has_gemini else "procedural_3d"


def get_cached_filename(prompt: str, active_provider: str) -> Optional[str]:
    p_hash = hash_prompt(prompt)
    index = load_cache_index()
    entry = index.get(p_hash)
    if not entry:
        return None
    if int(entry.get("cache_version", 1)) < CACHE_VERSION:
        return None
    # If user upgraded to a higher-tier provider (e.g. added Gemini/Meshy/Tripo key), don't pin old procedural cache
    cached_prov = entry.get("provider", "")
    if cached_prov == "procedural_3d" and active_provider in ("gemini_3d", "meshy", "tripo"):
        return None
    full_path = os.path.join(MODELS_DIR, entry["filename"])
    return entry["filename"] if os.path.exists(full_path) else None


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, dict[str, Any]] = {}

    def start_job(
        self,
        prompt: str,
        base_url: str,
        estimated_size_meters: float = 1.0,
        gemini_client: Optional[genai.Client] = None,
        gemini_model: str = "gemini-4-hydrogen",
    ) -> dict[str, Any]:
        provider = resolve_active_provider()
        p_hash = hash_prompt(prompt)

        cached_file = get_cached_filename(prompt, provider)
        if cached_file:
            job_id = f"cache_{p_hash}"
            job = {
                "job_id": job_id,
                "prompt": prompt,
                "prompt_hash": p_hash,
                "status": "completed",
                "progress": 100,
                "glb_url": f"{base_url}/models/{cached_file}",
                "cache_hit": True,
                "provider": "cache",
                "estimated_size_meters": estimated_size_meters,
            }
            self._jobs[job_id] = job
            return job

        job_id = uuid.uuid4().hex[:12]

        if provider in ("gemini_3d", "procedural_3d"):
            filename = f"v{CACHE_VERSION}_{p_hash}.glb"
            output_path = os.path.join(MODELS_DIR, filename)

            used_provider = "procedural_3d"
            parts = None
            if provider == "gemini_3d" and gemini_client is not None:
                parts = compose_parts_with_gemini(prompt, gemini_client, gemini_model)
                if parts:
                    used_provider = "gemini_3d"

            if not parts:
                parts = synthesize_procedural_parts(prompt)

            compile_parts_to_glb(prompt, parts, output_path, generator_name=f"SpeechTo3D-XR-{used_provider}")
            save_cache_entry(p_hash, prompt, filename, used_provider)

            job = {
                "job_id": job_id,
                "prompt": prompt,
                "prompt_hash": p_hash,
                "status": "processing",
                "progress": 25,
                "glb_url": None,
                "final_glb_url": f"{base_url}/models/{filename}",
                "cache_hit": False,
                "provider": used_provider,
                "created_at": time.monotonic(),
                "estimated_size_meters": estimated_size_meters,
            }
            self._jobs[job_id] = job
            return self._public_view(job)

        if provider == "meshy":
            return self._start_meshy_job(job_id, prompt, p_hash, base_url, estimated_size_meters)

        if provider == "tripo":
            return self._start_tripo_job(job_id, prompt, p_hash, base_url, estimated_size_meters)

        raise RuntimeError(f"Unsupported TEXT_TO_3D_PROVIDER '{provider}'.")

    def get_job(self, job_id: str) -> Optional[dict[str, Any]]:
        job = self._jobs.get(job_id)
        if not job:
            return None

        if job["status"] in ("completed", "failed"):
            return self._public_view(job)

        provider = job.get("provider")
        if provider in ("gemini_3d", "procedural_3d", "mock"):
            elapsed = time.monotonic() - job["created_at"]
            if elapsed < 0.45:
                job["progress"] = 55
            else:
                job["status"] = "completed"
                job["progress"] = 100
                job["glb_url"] = job["final_glb_url"]
            return self._public_view(job)

        if provider == "meshy":
            return self._poll_meshy_job(job)

        if provider == "tripo":
            return self._poll_tripo_job(job)

        return self._public_view(job)

    def _start_meshy_job(self, job_id: str, prompt: str, p_hash: str, base_url: str, size: float) -> dict[str, Any]:
        api_key = _valid_env_key("MESHY_API_KEY")
        if not api_key:
            raise RuntimeError("MESHY_API_KEY is missing in backend/.env.")

        resp = requests.post(
            "https://api.meshy.ai/openapi/v2/text-to-3d",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"mode": "preview", "prompt": prompt, "art_style": "realistic", "should_remesh": True},
            timeout=20,
        )
        resp.raise_for_status()
        remote_id = resp.json()["result"]

        job = {
            "job_id": job_id,
            "remote_id": remote_id,
            "prompt": prompt,
            "prompt_hash": p_hash,
            "base_url": base_url,
            "status": "processing",
            "progress": 5,
            "glb_url": None,
            "cache_hit": False,
            "provider": "meshy",
            "estimated_size_meters": size,
        }
        self._jobs[job_id] = job
        return self._public_view(job)

    def _poll_meshy_job(self, job: dict[str, Any]) -> dict[str, Any]:
        api_key = _valid_env_key("MESHY_API_KEY")
        resp = requests.get(
            f"https://api.meshy.ai/openapi/v2/text-to-3d/{job['remote_id']}",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
        status = (data.get("status") or "").upper()
        job["progress"] = int(data.get("progress") or job["progress"])

        if status == "SUCCEEDED":
            remote_glb = (data.get("model_urls") or {}).get("glb")
            if not remote_glb:
                job["status"] = "failed"
                job["error"] = "Meshy succeeded without GLB URL."
            else:
                local_file = self._download_and_cache(remote_glb, job["prompt"], job["prompt_hash"], "meshy")
                job["status"] = "completed"
                job["progress"] = 100
                job["glb_url"] = f"{job['base_url']}/models/{local_file}"
        elif status in ("FAILED", "EXPIRED"):
            job["status"] = "failed"
            job["error"] = data.get("task_error", {}).get("message", "Meshy generation failed.")

        return self._public_view(job)

    def _start_tripo_job(self, job_id: str, prompt: str, p_hash: str, base_url: str, size: float) -> dict[str, Any]:
        api_key = _valid_env_key("TRIPO_API_KEY")
        if not api_key:
            raise RuntimeError("TRIPO_API_KEY is missing in backend/.env.")

        resp = requests.post(
            "https://api.tripo3d.ai/v2/openapi/task",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"type": "text_to_model", "prompt": prompt},
            timeout=20,
        )
        resp.raise_for_status()
        remote_id = resp.json()["data"]["task_id"]

        job = {
            "job_id": job_id,
            "remote_id": remote_id,
            "prompt": prompt,
            "prompt_hash": p_hash,
            "base_url": base_url,
            "status": "processing",
            "progress": 5,
            "glb_url": None,
            "cache_hit": False,
            "provider": "tripo",
            "estimated_size_meters": size,
        }
        self._jobs[job_id] = job
        return self._public_view(job)

    def _poll_tripo_job(self, job: dict[str, Any]) -> dict[str, Any]:
        api_key = _valid_env_key("TRIPO_API_KEY")
        resp = requests.get(
            f"https://api.tripo3d.ai/v2/openapi/task/{job['remote_id']}",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json().get("data", {})
        status = (data.get("status") or "").lower()
        job["progress"] = int(data.get("progress") or job["progress"])

        if status == "success":
            output = data.get("output") or {}
            remote_glb = output.get("pbr_model") or output.get("model")
            if not remote_glb:
                job["status"] = "failed"
                job["error"] = "Tripo succeeded without GLB URL."
            else:
                local_file = self._download_and_cache(remote_glb, job["prompt"], job["prompt_hash"], "tripo")
                job["status"] = "completed"
                job["progress"] = 100
                job["glb_url"] = f"{job['base_url']}/models/{local_file}"
        elif status in ("failed", "cancelled", "unknown"):
            job["status"] = "failed"
            job["error"] = f"Tripo job {status}."

        return self._public_view(job)

    def _download_and_cache(self, url: str, prompt: str, p_hash: str, provider: str) -> str:
        os.makedirs(MODELS_DIR, exist_ok=True)
        filename = f"v{CACHE_VERSION}_{p_hash}.glb"
        target_path = os.path.join(MODELS_DIR, filename)
        with requests.get(url, stream=True, timeout=60) as r:
            r.raise_for_status()
            with open(target_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)
        save_cache_entry(p_hash, prompt, filename, provider)
        return filename

    @staticmethod
    def _public_view(job: dict[str, Any]) -> dict[str, Any]:
        return {
            "job_id": job["job_id"],
            "prompt": job["prompt"],
            "status": job["status"],
            "progress": job["progress"],
            "glb_url": job.get("glb_url"),
            "cache_hit": job.get("cache_hit", False),
            "provider": job.get("provider"),
            "estimated_size_meters": job.get("estimated_size_meters", 1.0),
            "error": job.get("error"),
        }
