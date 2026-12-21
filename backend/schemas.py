from typing import Any, Optional
from pydantic import BaseModel, Field


class ParseCommandRequest(BaseModel):
    transcript: str = Field(..., min_length=1, description="Spoken user command transcript")
    hit_point: list[float] = Field(
        default_factory=lambda: [0.0, 0.0, 1.5],
        min_length=3,
        max_length=3,
        description="3D world hit point [x, y, z] from SpatialPointer",
    )
    selected_object_id: Optional[str] = Field(
        default="",
        description="Currently targeted object ID from SpatialPointer",
    )
    available_assets: list[str] = Field(
        default_factory=list,
        description="Valid asset_id keys from Unity PrefabRegistry",
    )


class ToolCall(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)


class ParseAudioRequest(BaseModel):
    audio_base64: str = Field(..., min_length=1, description="Base64-encoded WAV audio clip")
    mime_type: str = Field(default="audio/wav", description="Audio MIME type")
    hit_point: list[float] = Field(
        default_factory=lambda: [0.0, 0.0, 1.5],
        min_length=3,
        max_length=3,
        description="3D world hit point [x, y, z] from SpatialPointer",
    )
    selected_object_id: Optional[str] = Field(
        default="",
        description="Currently targeted object ID from SpatialPointer",
    )
    available_assets: list[str] = Field(
        default_factory=list,
        description="Valid asset_id keys from Unity PrefabRegistry",
    )


class ParseAudioResponse(BaseModel):
    transcript: str
    commands: list[ToolCall] = Field(default_factory=list)


class Generate3DRequest(BaseModel):
    prompt: str = Field(..., min_length=1, description="3D model text prompt")
    estimated_size_meters: float = Field(default=1.0, gt=0.05, le=20.0)


class Generate3DStatus(BaseModel):
    job_id: str
    prompt: str
    status: str
    progress: int = 0
    glb_url: Optional[str] = None
    cache_hit: bool = False
    provider: Optional[str] = None
    estimated_size_meters: float = 1.0
    error: Optional[str] = None


SCENE_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "spawn_object",
        "description": (
            "Instant local prefab spawn. Use ONLY when the requested object matches an item in available_assets."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "asset_id": {
                    "type": "string",
                    "description": "Exact asset_id from available_assets.",
                },
                "position": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 3,
                    "maxItems": 3,
                    "description": "World position [x, y, z]. Must match the provided hit_point.",
                },
            },
            "required": ["asset_id", "position"],
        },
    },
    {
        "type": "function",
        "name": "generate_and_spawn_object",
        "description": (
            "Cloud Text-to-3D generation. Use whenever the user asks for ANY new or arbitrary 3D object "
            "not present in available_assets."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "Descriptive prompt for the 3D asset (e.g., 'red sports car', 'pine tree', 'medieval treasure chest').",
                },
                "hit_point": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 3,
                    "maxItems": 3,
                    "description": "World spawn point [x, y, z]. Must match the provided hit_point (or offset slightly for multi-object scenarios).",
                },
                "selected_object_id": {
                    "type": "string",
                    "description": "Supplied selected_object_id context if applicable, else empty string.",
                },
                "estimated_size_meters": {
                    "type": "number",
                    "description": "Target real-world height/longest dimension in meters (e.g., 0.3 for mug, 1.2 for sofa/chair, 2.5 for tree/car).",
                },
            },
            "required": ["prompt", "hit_point", "selected_object_id", "estimated_size_meters"],
        },
    },
    {
        "type": "function",
        "name": "move_object",
        "description": "Move an existing object to the current pointer hit_point.",
        "parameters": {
            "type": "object",
            "properties": {
                "object_id": {
                    "type": "string",
                    "description": "Target object ID (use selected_object_id or 'last_spawned').",
                },
                "position": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 3,
                    "maxItems": 3,
                    "description": "Destination [x, y, z]. Must match the provided hit_point.",
                },
            },
            "required": ["object_id", "position"],
        },
    },
    {
        "type": "function",
        "name": "rotate_object",
        "description": "Rotate an existing object around the vertical Y axis.",
        "parameters": {
            "type": "object",
            "properties": {
                "object_id": {
                    "type": "string",
                    "description": "Target object ID (use selected_object_id or 'last_spawned').",
                },
                "yaw_degrees": {
                    "type": "number",
                    "description": "Rotation angle in degrees around Y axis.",
                },
                "relative": {
                    "type": "boolean",
                    "description": "True for relative rotation, false for absolute.",
                },
            },
            "required": ["object_id", "yaw_degrees"],
        },
    },
    {
        "type": "function",
        "name": "scale_object",
        "description": "Scale an existing object.",
        "parameters": {
            "type": "object",
            "properties": {
                "object_id": {
                    "type": "string",
                    "description": "Target object ID (use selected_object_id or 'last_spawned').",
                },
                "scale": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 3,
                    "maxItems": 3,
                    "description": "Scale vector [x, y, z].",
                },
            },
            "required": ["object_id", "scale"],
        },
    },
    {
        "type": "function",
        "name": "set_material_color",
        "description": "Change the color of an existing object's material.",
        "parameters": {
            "type": "object",
            "properties": {
                "object_id": {
                    "type": "string",
                    "description": "Target object ID (use selected_object_id or 'last_spawned').",
                },
                "color": {
                    "type": "string",
                    "description": "Hex color like '#2E86DE' or simple color name.",
                },
            },
            "required": ["object_id", "color"],
        },
    },
    {
        "type": "function",
        "name": "delete_object",
        "description": "Delete an existing object from the scene.",
        "parameters": {
            "type": "object",
            "properties": {
                "object_id": {
                    "type": "string",
                    "description": "Target object ID (use selected_object_id or 'last_spawned').",
                },
            },
            "required": ["object_id"],
        },
    },
    {
        "type": "function",
        "name": "undo_last_action",
        "description": "Undo the most recent scene edit.",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
]
