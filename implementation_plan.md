# Implementation Plan — Voice-Controlled 3D Scene / Prototype Builder (Meta Quest 3)

## 1. Environment & Project Inspection (Unity CLI)

Inspected on `2026-12-17` via Unity CLI `1.3.0`:

| Check | Current State | Action Needed |
|---|---|---|
| **Unity CLI** | `1.3.0` (`C:\Users\Rohith Tej\AppData\Local\Unity\bin\unity.exe`) | Ready |
| **Account & License** | Signed in (`tonystark7799lucky@gmail.com`), **Unity Personal** active | Ready |
| **Cloud Organization** | `tonystark7799lucky` (`2d8ad1de-fd6f-4b41-0000-0c403b9835c9`) | Pass via `--cloud-org` |
| **Installed Unity Editors** | **None (`0`)** | Install `6000.7.1f1` (LTS) with `android` module (includes Android SDK/NDK/JDK) |
| **Registered / Existing Unity Projects** | **None (`0`)** | Create `unity-project` inside workspace using `--template 3d` (URP) |
| **Running Editors** | **None (`0`)** | Launch via `unity open` after creation |
| **Build Target** | N/A (no project yet) | Switch to **Android** (ARM64, IL2CPP) for Meta Quest 3 |
| **Installed Packages** | N/A (no project yet) | Install `com.unity.pipeline`, OpenXR (`com.unity.xr.openxr`, `com.unity.xr.management`), Meta XR SDK (`com.meta.xr.sdk.core`, `com.meta.xr.sdk.voice` / All-in-One), and XR Interaction Toolkit / Input System as needed |
| **Active Scene Hierarchy** | N/A (no project yet) | Create/configure `Assets/Scenes/MainScene.unity` |
| **Python / ADB** | `Python 3.14.6` installed; `adb` not yet on `PATH` | Use Python venv for `backend/`; `adb` becomes available with Unity's Android SDK module |

---

## 2. Workspace Layout

Root directory (recommended to set as active workspace):
`C:\Users\Rohith Tej\.gemini\antigravity\scratch\voice-3d-quest3\`

```text
voice-3d-quest3/
├── implementation_plan.md
├── backend/
│   ├── requirements.txt
│   ├── .env.example
│   ├── schemas.py
│   └── main.py
└── unity-project/
    ├── Assets/
    │   ├── Prefabs/                 # Collider-equipped primitives (chair, table, lamp, etc.)
    │   ├── Scenes/
    │   │   └── MainScene.unity      # OVRCameraRig + Passthrough + SpatialPointer + WristStatusHUD
    │   └── Scripts/
    │       ├── Core/
    │       │   ├── PrefabRegistry.cs
    │       │   ├── CommandHistory.cs
    │       │   ├── SceneCommandExecutor.cs
    │       │   └── CommandDispatcher.cs
    │       ├── XR/
    │       │   ├── SpatialPointer.cs
    │       │   ├── VoiceTrigger.cs
    │       │   └── WristStatusHUD.cs
    │       └── Network/
    │           └── BackendClient.cs
    ├── Packages/
    └── ProjectSettings/
```

---

## 3. Missing Packages & Required Quest 3 Settings

Once `unity-project` is created with the Unity 6 URP 3D template (`com.unity.template.urp-blank`), the following packages and settings are missing by default and must be configured:

### Packages to Install (via `unity-package-management` / Pipeline, never hand-editing `manifest.json`)
1. **`com.unity.pipeline`** — added automatically by `unity projects create` for CLI Editor control (`unity command`, `script eval`, `console status`).
2. **`com.unity.xr.management`** & **`com.unity.xr.openxr`** — XR Plug-in Management and OpenXR loader (with Meta Quest feature group enabled for Android).
3. **Meta XR SDK (`com.meta.xr.sdk.core` & `com.meta.xr.sdk.voice`)** — provides `OVRCameraRig`, `OVRManager`, `OVRPassthroughLayer`, and Voice SDK (`AppVoiceExperience` / Dictation) for Quest 3. *(Note: during Phase 1 we will verify the exact UPM/scoped-registry resolution for Meta XR packages on Unity 6000.7.1f1.)*
4. **Cinemachine / Unity Services / Telemetry** — added per `new-unity-project` defaults if cloud-linked (or omitted if you prefer minimal packages).

### Critical Quest 3 / Passthrough / URP Settings
- **Build Target:** Android (`ARM64`, `IL2CPP`, Minimum API Level 29/32+).
- **URP Renderer & Quality (Quest Graphics):**
  - **HDR: Off** (required so alpha channel isn't overwritten/corrupted and to meet Quest 3 mobile GPU budget).
  - **Single-Pass Instanced** stereo rendering & **Foveated Rendering** enabled.
  - **Post-Processing:** Keep lightweight or off on transparent passthrough camera so alpha `0` background passes through cleanly.
- **Passthrough Camera Setup (`MainScene.unity`):**
  - Remove default `Main Camera` (or replace with `OVRCameraRig`).
  - `CenterEyeAnchor` Camera: Background Type = **Solid Color**, Color = `(0, 0, 0, 0)` (zero alpha).
  - `OVRManager`: `isInsightPassthroughEnabled = true`.
  - `OVRPassthroughLayer`: Overlay/Underlay (`Underlay`) so virtual 3D objects render in front of the real-world Quest 3 passthrough feed.
- **Permissions:** Android Microphone (`android.permission.RECORD_AUDIO`) for push-to-talk voice capture.

*(Note from `create-xr`: Unity's `create-xr` skill automates base OpenXR, Android build profile, and Quest URP graphics, but does not configure Mixed Reality / Passthrough—so Passthrough and `OVRCameraRig` will be set up directly in Phase 1.)*

---

## 4. Execution Phases & Checkpoints

### Phase 0 — Bootstrap Unity 6 + `unity-project` (Prerequisite)
- Run `unity projects create "unity-project" --output-dir "C:\Users\Rohith Tej\.gemini\antigravity\scratch\voice-3d-quest3" --template 3d --install-editor --module android --accept-eula --cloud-org 2d8ad1de-fd6f-4b41-0000-0c403b9835c9 --format json` (installs Unity `6000.7.1f1` + Android Build Support + SDK/NDK/JDK).
- Initialize local Git repo with Unity `.gitignore` (`unity projects link vcs` / `git init` without committing `Library/`, `Temp/`, `obj/`, `Build/`).
- Accept Editor Software Terms (`unity terms accept`) and verify `unity open` + `unity status --until-ready`.
- Commit clean initial template restore point (Step 8 restore point).

### Phase 1 — XR Scene & Passthrough Scaffolding
- Configure Android build profile, OpenXR (Meta Quest), Quest URP settings (**HDR Off**, single-pass instanced, foveated rendering), and install Meta XR Core + Voice SDK.
- Set up `Assets/Scenes/MainScene.unity` with:
  - `OVRCameraRig` + `OVRManager` (Passthrough enabled) + `OVRPassthroughLayer` (Underlay) + alpha-0 `CenterEyeAnchor`.
  - Ground plane / invisible floor collider fallback (`y = 0`) for Editor testing + real-world raycast ground-snap support.
  - `SpatialPointer` attached to `RightHandAnchor` / `RightControllerAnchor`.
  - Left-wrist `WristStatusHUD` World Space `Canvas` attached to `LeftHandAnchor` (`Listening...` / `Thinking...` / `Done` + last transcript).
- **Checkpoint:** Verify via `unity command console status` that `MainScene.unity` loads with `0` console errors.

### Phase 2 — Core C# Layer (Test Without AI First)
- Write low-boilerplate scripts in `unity-project/Assets/Scripts/Core/`:
  - `PrefabRegistry.cs`: `ScriptableObject` mapping `asset_id` strings to `GameObject` prefabs + helper lookup.
  - `CommandHistory.cs`: Simple undo stack storing spawn/transform/color/delete inverse records.
  - `SceneCommandExecutor.cs`: Clean methods `SpawnObject`, `MoveObject`, `RotateObject`, `ScaleObject`, `SetMaterialColor`, `DeleteObject`, `UndoLastAction`, plus downward raycast ground-snap on spawn and clean material-slot recoloring (`Renderer.material` / `MaterialPropertyBlock` or instanced material).
  - `CommandDispatcher.cs`: Deserializes JSON array of tool calls (`[{ "tool": "...", "args": { ... } }]`) and executes in order.
- Create simple collider-equipped placeholder prefabs in `Assets/Prefabs/` (`chair`, `table`, `lamp`, plus any basic shapes) so every spawned object is raycast-targetable (`Collider`) and recolorable.
- **Checkpoint:** Verify in Play Mode via `unity command script eval` by passing a hardcoded JSON array of `spawn_object`, `scale_object`, and `set_material_color` commands and reading back scene object state + `0` console errors.

### Phase 3 — Python FastAPI Backend
- Create `backend/`:
  - `requirements.txt`: `fastapi`, `uvicorn`, `python-dotenv`, `google-genai`.
  - `.env.example`: `GEMINI_API_KEY=your_key_here`.
  - `schemas.py`: Request/response Pydantic models and Gemini function-calling tool declarations matching `SceneCommandExecutor` (`spawn_object`, `move_object`, `rotate_object`, `scale_object`, `set_material_color`, `delete_object`, `undo_last_action`).
  - `main.py`: `POST /parse-command` endpoint using `google-genai` tool calling; strict system prompt forbidding raw coordinate invention and instructing the model to use the supplied `hit_point`, `selected_object_id`, and `available_assets`.
- **Checkpoint:** Run `uvicorn main:app --host 0.0.0.0 --port 8000` in a local venv and verify with a `curl` test returning valid JSON tool calls.

### Phase 4 — End-to-End Wiring
- Write `unity-project/Assets/Scripts/Network/BackendClient.cs` (`UnityWebRequest` POST to `http://localhost:8000/parse-command` sending `{ transcript, hit_point, selected_object_id, available_assets }`).
- Complete `SpatialPointer.cs` (controller raycast + visual line/reticle exposing `CurrentHitPoint` and `SelectedObjectId`) and `VoiceTrigger.cs` (Quest 3 push-to-talk controller button + Voice SDK dictation + Editor keyboard shortcut fallback & sample/mock transcript trigger for instant desktop testing).
- Wire `VoiceTrigger` → `WristStatusHUD` (`Listening...` → `Thinking...` → `Done`) → `BackendClient` → `CommandDispatcher`.
- **Checkpoint:** Test full Editor loop with keyboard shortcut fallback (`MainScene.unity` in Play Mode hitting local FastAPI backend) and confirm `0` console errors.

### Phase 5 — Quest 3 Build Checklist
- Provide exact Unity Build Profiles settings (Android, Quest 3 device target, IL2CPP ARM64, OpenXR, Microphone permission), `adb reverse tcp:8000 tcp:8000` command for USB-tethered Quest 3 testing against the local FastAPI backend, and `.apk` build & deploy instructions.
