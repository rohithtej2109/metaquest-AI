"""Compatibility wrapper writing rich multi-part .glb geometry via glb_builder + procedural_3d."""

from glb_builder import compile_parts_to_glb
from procedural_3d import synthesize_procedural_parts


def write_mock_glb(prompt: str, output_path: str) -> str:
    parts = synthesize_procedural_parts(prompt)
    return compile_parts_to_glb(prompt, parts, output_path, generator_name="SpeechTo3D-XR-Procedural3D")
