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


SCENE_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "spawn_procedural_object",
        "description": (
            "Synthesize and spawn ANY spontaneous 3D object or structure at hit_point by composing "
            "3D primitive parts (cube, sphere, cylinder, capsule, cone) with realistic local positions, "
            "rotations, scales, and colors. Prefer this whenever the user asks for an object not in "
            "available_assets or describes a custom/spontaneous 3D model or scenario."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "object_name": {
                    "type": "string",
                    "description": "Short snake_case label for the created object (e.g., sports_car, pine_tree, red_sofa, robot).",
                },
                "position": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 3,
                    "maxItems": 3,
                    "description": "World position [x, y, z]. Must match the provided hit_point (or offset slightly for multi-object scenarios).",
                },
                "parts": {
                    "type": "array",
                    "minItems": 1,
                    "description": "Composite 3D parts positioned relative to object base (y >= 0).",
                    "items": {
                        "type": "object",
                        "properties": {
                            "shape": {
                                "type": "string",
                                "enum": ["cube", "sphere", "cylinder", "capsule", "cone"],
                            },
                            "local_pos": {
                                "type": "array",
                                "items": {"type": "number"},
                                "minItems": 3,
                                "maxItems": 3,
                            },
                            "local_rot": {
                                "type": "array",
                                "items": {"type": "number"},
                                "minItems": 3,
                                "maxItems": 3,
                            },
                            "local_scale": {
                                "type": "array",
                                "items": {"type": "number"},
                                "minItems": 3,
                                "maxItems": 3,
                            },
                            "color": {
                                "type": "string",
                                "description": "Hex color like '#E74C3C' or color name.",
                            },
                        },
                        "required": ["shape", "local_pos", "local_scale", "color"],
                    },
                },
            },
            "required": ["object_name", "position", "parts"],
        },
    },
    {
        "type": "function",
        "name": "spawn_object",
        "description": "Spawn a prebuilt prefab from available_assets at the pointer hit_point.",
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
