# Voice-Controlled 3D Scene Builder — How It Works

This document explains the end-to-end working process of your **Voice-Controlled 3D Scene Builder** across Unity (`unity-project/`), the Python FastAPI backend (`backend/`), and the two AI/speech execution modes (**Local Mode** and **Gemini Mode**).

---

## 1. High-Level Architecture

```mermaid
flowchart LR
    U["User (Voice or Text + Mouse/XR Aim)"] --> SP["SpatialPointer.cs"]
    U --> VT["VoiceTrigger.cs"]
    SP -->|"CurrentHitPoint & SelectedObjectId"| VT
    VT -->|"HTTP POST /parse-audio or /parse-command"| BC["BackendClient.cs"]
    BC -->|"JSON over 127.0.0.1:8000"| API["FastAPI (backend/main.py)"]
    API -->|"GEMINI_API_KEY set"| GEM["Gemini (gemini-4-hydrogen)"]
    API -->|"No API key (Local Mode)"| LOC["Windows System.Speech + local_fallback.py"]
    GEM -->|"ToolCall JSON Array"| BC
    LOC -->|"ToolCall JSON Array"| BC
    BC --> CD["CommandDispatcher.cs"]
    CD --> SCE["SceneCommandExecutor.cs"]
    SCE --> PR["PrefabRegistry.cs"]
    SCE --> CH["CommandHistory.cs"]
    SCE -->|"Spawn / Move / Rotate / Scale / Color / Delete"| SCENE["MainScene.unity (3D Objects)"]
```

---

## 2. Step-by-Step Runtime Flow

```mermaid
sequenceDiagram
    participant User
    participant SpatialPointer
    participant VoiceTrigger
    participant BackendClient
    participant FastAPI
    participant CommandDispatcher
    participant SceneCommandExecutor

    User->>SpatialPointer: Aims mouse (Desktop) or Right Controller (XR)
    SpatialPointer-->>SpatialPointer: Raycasts every frame -> CurrentHitPoint, SelectedObjectId
    User->>VoiceTrigger: Holds Space / Speak button OR types text and clicks Run
    VoiceTrigger->>VoiceTrigger: Records 16 kHz WAV (Microphone) or reads input text
    VoiceTrigger->>BackendClient: Sends payload + hit_point + selected_object_id + available_assets
    BackendClient->>FastAPI: POST /parse-audio (WAV base64) or POST /parse-command (text)
    FastAPI-->>BackendClient: Returns JSON tool calls array
    BackendClient->>CommandDispatcher: DispatchJson(commandsJson, hitPoint, selectedId)
    CommandDispatcher->>SceneCommandExecutor: Executes each tool call sequentially
    SceneCommandExecutor-->>User: Spawns/edits 3D objects snapped to floor + pushes Undo record
```

### Step 1: Spatial Targeting (`SpatialPointer.cs`)
Every frame in `Update()`:
- **On Desktop (`!XRSettings.isDeviceActive`):** Casts a ray from `Camera.main` through your mouse cursor onto the scene and moves `PointerReticle` to the hit surface. Holding **Right-Click + `W`/`A`/`S`/`D`/`Q`/`E`** flies the camera around.
- **On XR Headset:** Casts a ray forward from `RightControllerAnchor` and draws the `LineRenderer` laser + reticle.
- **Outputs exposed to the rest of the app:**
  - `CurrentHitPoint` (`Vector3`): 3D world point where the ray hits the floor or an object (defaults to `2.5m` forward if nothing is hit).
  - `SelectedObjectId` (`string`): The name/ID of the spawned object currently under the pointer (or empty if aiming at `GroundPlane`).

### Step 2: Capture Input (`VoiceTrigger.cs`)
`VoiceTrigger` supports three ways to trigger commands:
1. **PC Microphone Push-to-Talk:** Holding `Space` (or holding the **Hold Space / Speak** UI button) calls `Microphone.Start(..., 16000 Hz)`. Releasing encodes the recorded audio to 16-bit PCM WAV bytes (`EncodeClipToWav`) and calls `SubmitAudio(...)`.
2. **Desktop Prompt Bar (`DesktopTestHUD`):** Typing any instruction in the `TMP_InputField` and pressing **Enter** or **Run** calls `SubmitTranscript(...)`.
3. **Quick Hotkeys / Buttons:** `1` (`table_wood`), `2` (`lamp_floor`), `3` (`chair_modern`), `4` (`UndoLast`), and `T` (`editorTestTranscript`) execute directly or via text submission.
4. **XR Headset (Future):** `PushToTalk` `InputAction` also binds `<XRController>{RightHand}/triggerPressed` and `primaryButton`, and exposes `onStartListening` / `onStopListening` `UnityEvent` hooks for Meta Voice SDK.

### Step 3: Network Request (`BackendClient.cs`)
- On Play Mode start (`Start()`), `VoiceTrigger.RefreshBackendStatus()` calls `BackendClient.CheckHealth()` (`GET http://127.0.0.1:8000/health`) and updates the top-left HUD dot:
  - **Green:** `Backend: Ready (gemini-4-hydrogen)` (Gemini key active)
  - **Blue:** `Backend: Ready (Local Mode — add GEMINI_API_KEY for AI)` (offline fallback active)
  - **Red:** `Backend: Offline (start uvicorn on :8000)`
- When a command is submitted, `BackendClient` serializes and POSTs:
  ```json
  {
    "transcript": "spawn a wooden table and two blue chairs",
    "hit_point": [0.5, 0.0, 1.5],
    "selected_object_id": "",
    "available_assets": ["chair_modern", "table_wood", "lamp_floor"]
  }
  ```
  (For voice clips, `/parse-audio` sends `audio_base64` and `mime_type: "audio/wav"` along with the same spatial fields.)

### Step 4: Intent & Tool-Call Generation (`backend/`)
`backend/main.py` reloads `backend/.env` on every request (`load_dotenv(override=True)`) and routes to one of two modes:

- **Gemini Mode (when `GEMINI_API_KEY` is set in `backend/.env`):**
  - Uses the `google-genai` SDK (`client.interactions.create`) with `gemini-4-hydrogen` and the 7 function schemas defined in `backend/schemas.py` (`SCENE_TOOLS`).
  - `SYSTEM_INSTRUCTION` forces the model to **never invent raw coordinates or object IDs**—it must use the supplied `hit_point`, `selected_object_id` (or `"last_spawned"`), and `available_assets`.
  - If `/parse-audio` is called, Gemini first transcribes the inline `audio/wav` clip and then generates the ordered tool calls.
- **Local Fallback Mode (when `GEMINI_API_KEY` is unset):**
  - Implemented in `backend/local_fallback.py`.
  - `/parse-audio` uses Windows built-in `System.Speech.Recognition` (`MS-1033-80-DESK`) to transcribe the WAV file locally.
  - `parse_command_local` parses common spawn, color, scale, rotate, move, delete, and undo phrases into the exact same `ToolCall` JSON array.

Both modes return an ordered JSON array such as:
```json
[
  { "tool": "spawn_object", "args": { "asset_id": "table_wood", "position": [0.5, 0.0, 1.5] } },
  { "tool": "spawn_object", "args": { "asset_id": "chair_modern", "position": [1.4, 0.0, 1.5] } },
  { "tool": "set_material_color", "args": { "object_id": "last_spawned", "color": "blue" } }
]
```

### Step 5: JSON Dispatch & 3D Scene Execution (`Assets/Scripts/Core/`)
1. **`CommandDispatcher.cs`:**
   - Parses the JSON array with `Newtonsoft.Json.Linq.JArray`.
   - Tracks `lastSpawnedId` across the batch so chained commands like `"last_spawned"` or `"selected"` resolve to the newly created object ID (e.g., `chair_modern_1`).
2. **`SceneCommandExecutor.cs`:**
   - **`SpawnObject`:** Looks up the prefab in `PrefabRegistry.cs` (`DefaultPrefabRegistry.asset`), assigns a unique ID (`chair_modern_1`), ensures a `Collider` exists, and performs a **downward raycast ground-snap** (`ComputeGroundSnappedPosition`) using the renderer's bottom bounds offset so objects rest flush on the floor without floating or sinking.
   - **`MoveObject` / `RotateObject` / `ScaleObject`:** Updates transforms (re-snapping to the floor after move/scale) and records previous transforms for undo.
   - **`SetMaterialColor`:** Parses hex (`#2E86DE`) or named colors (`red`, `blue`, `wood`, `gold`, etc.) and updates URP `_BaseColor` and `color` across all renderer material slots.
   - **`DeleteObject` / `UndoLastAction`:** Works with **`CommandHistory.cs`** (`Stack<UndoRecord>`) to reverse spawns, transforms, color changes, and deletions.

---

## 3. Supported Tools & Assets

| Tool Name | C# Method | Key Arguments |
|---|---|---|
| `spawn_object` | `SpawnObject` | `asset_id`, `position` |
| `move_object` | `MoveObject` | `object_id`, `position` |
| `rotate_object` | `RotateObject` | `object_id`, `yaw_degrees`, `relative` |
| `scale_object` | `ScaleObject` | `object_id`, `scale` |
| `set_material_color` | `SetMaterialColor` | `object_id`, `color` |
| `delete_object` | `DeleteObject` | `object_id` |
| `undo_last_action` | `UndoLastAction` | *(none)* |

**Registered Prefabs (`DefaultPrefabRegistry.asset`):**
- `chair_modern` → `Assets/Prefabs/chair_modern.prefab`
- `table_wood` → `Assets/Prefabs/table_wood.prefab`
- `lamp_floor` → `Assets/Prefabs/lamp_floor.prefab`

---

## 4. Key Files Reference

| Component | Path |
|---|---|
| Main Scene | `unity-project/Assets/Scenes/MainScene.unity` |
| Core Execution | `unity-project/Assets/Scripts/Core/` (`PrefabRegistry.cs`, `CommandHistory.cs`, `SceneCommandExecutor.cs`, `CommandDispatcher.cs`) |
| XR / Desktop Input & HUD | `unity-project/Assets/Scripts/XR/` (`SpatialPointer.cs`, `VoiceTrigger.cs`, `WristStatusHUD.cs`) |
| Networking | `unity-project/Assets/Scripts/Network/BackendClient.cs` |
| Python FastAPI Backend | `backend/` (`main.py`, `schemas.py`, `local_fallback.py`, `requirements.txt`) |
| Environment Config | `backend/.env.example`, `backend/.env` |
