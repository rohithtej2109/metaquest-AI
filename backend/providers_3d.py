"""Cloud Text-to-3D provider adapters (Meshy, Tripo3D, and free Mock mode) with cache-first hashing."""

import hashlib
import json
import os
import re
import time
import uuid
from typing import Any, Optional

import requests

from glb_mock import write_mock_glb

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
        "updated_at": time.time(),
    }
    with open(CACHE_INDEX_PATH, "w", encoding="utf-8") as f:
        json.dump(index, f, indent=2)


def get_cached_filename(prompt: str) -> Optional[str]:
    p_hash = hash_prompt(prompt)
    index = load_cache_index()
    entry = index.get(p_hash)
    if not entry:
        return None
    full_path = os.path.join(MODELS_DIR, entry["filename"])
    return entry["filename"] if os.path.exists(full_path) else None


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, dict[str, Any]] = {}

    def start_job(self, prompt: str, base_url: str, estimated_size_meters: float = 1.0) -> dict[str, Any]:
        p_hash = hash_prompt(prompt)
        cached_file = get_cached_filename(prompt)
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

        mock_mode = os.getenv("MOCK_3D_MODE", "true").strip().lower() in ("1", "true", "yes")
        provider = "mock" if mock_mode else os.getenv("TEXT_TO_3D_PROVIDER", "meshy").strip().lower()
        job_id = uuid.uuid4().hex[:12]

        if provider == "mock":
            filename = f"{p_hash}.glb"
            write_mock_glb(prompt, os.path.join(MODELS_DIR, filename))
            save_cache_entry(p_hash, prompt, filename, "mock")
            job = {
                "job_id": job_id,
                "prompt": prompt,
                "prompt_hash": p_hash,
                "status": "processing",
                "progress": 15,
                "glb_url": None,
                "final_glb_url": f"{base_url}/models/{filename}",
                "cache_hit": False,
                "provider": "mock",
                "created_at": time.monotonic(),
                "estimated_size_meters": estimated_size_meters,
            }
            self._jobs[job_id] = job
            return self._public_view(job)

        if provider == "meshy":
            return self._start_meshy_job(job_id, prompt, p_hash, base_url, estimated_size_meters)

        if provider == "tripo":
            return self._start_tripo_job(job_id, prompt, p_hash, base_url, estimated_size_meters)

        raise RuntimeError(f"Unsupported TEXT_TO_3D_PROVIDER '{provider}'. Use 'meshy', 'tripo', or set MOCK_3D_MODE=true.")

    def get_job(self, job_id: str) -> Optional[dict[str, Any]]:
        job = self._jobs.get(job_id)
        if not job:
            return None

        if job["status"] in ("completed", "failed"):
            return self._public_view(job)

        provider = job.get("provider")
        if provider == "mock":
            elapsed = time.monotonic() - job["created_at"]
            if elapsed < 0.7:
                job["progress"] = 35
            elif elapsed < 1.4:
                job["progress"] = 75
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
        api_key = os.getenv("MESHY_API_KEY", "").strip()
        if not api_key or api_key == "your_meshy_key_here":
            raise RuntimeError("MESHY_API_KEY is missing in backend/.env (or set MOCK_3D_MODE=true).")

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
        api_key = os.getenv("MESHY_API_KEY", "").strip()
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
        api_key = os.getenv("TRIPO_API_KEY", "").strip()
        if not api_key or api_key == "your_tripo_key_here":
            raise RuntimeError("TRIPO_API_KEY is missing in backend/.env (or set MOCK_3D_MODE=true).")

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
        api_key = os.getenv("TRIPO_API_KEY", "").strip()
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
        filename = f"{p_hash}.glb"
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
