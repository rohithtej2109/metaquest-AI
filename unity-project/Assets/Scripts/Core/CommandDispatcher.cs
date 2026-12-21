using System;
using System.Collections.Generic;
using Newtonsoft.Json.Linq;
using UnityEngine;
using VoiceSceneBuilder.Network;

namespace VoiceSceneBuilder.Core
{
    public class CommandDispatcher : MonoBehaviour
    {
        [SerializeField] private SceneCommandExecutor executor;
        [SerializeField] private RuntimeModelLoader modelLoader;

        private void Awake()
        {
            if (executor == null) executor = GetComponent<SceneCommandExecutor>();
            if (modelLoader == null) modelLoader = GetComponent<RuntimeModelLoader>();
        }

        public void Configure(SceneCommandExecutor commandExecutor, RuntimeModelLoader loader = null)
        {
            executor = commandExecutor;
            if (loader != null) modelLoader = loader;
        }

        public List<string> DispatchJson(
            string json,
            Vector3 fallbackHitPoint,
            string fallbackSelectedId = null,
            Action<string, int> onGenerationProgress = null,
            Action<string> onGenerationDone = null,
            Action<string> onGenerationError = null)
        {
            var results = new List<string>();
            if (executor == null)
            {
                Debug.LogError("[CommandDispatcher] SceneCommandExecutor is not assigned.");
                return results;
            }

            if (string.IsNullOrWhiteSpace(json)) return results;

            JToken root = JToken.Parse(json);
            JArray calls = root as JArray ?? root["commands"] as JArray ?? root["tool_calls"] as JArray;
            if (calls == null)
            {
                Debug.LogWarning("[CommandDispatcher] Expected JSON array of tool calls.");
                return results;
            }

            string lastSpawnedId = null;

            foreach (JToken item in calls)
            {
                if (item is not JObject call) continue;

                string toolName = (call["tool"] ?? call["name"] ?? call["method"])?.ToString()?.Trim();
                JObject args = call["args"] as JObject ?? call["arguments"] as JObject ?? call;
                if (string.IsNullOrEmpty(toolName)) continue;

                string outcome = ExecuteSingle(
                    toolName,
                    args,
                    fallbackHitPoint,
                    fallbackSelectedId,
                    ref lastSpawnedId,
                    onGenerationProgress,
                    onGenerationDone,
                    onGenerationError);
                results.Add(outcome);
            }

            return results;
        }

        private string ExecuteSingle(
            string toolName,
            JObject args,
            Vector3 fallbackHitPoint,
            string fallbackSelectedId,
            ref string lastSpawnedId,
            Action<string, int> onGenerationProgress,
            Action<string> onGenerationDone,
            Action<string> onGenerationError)
        {
            switch (toolName.ToLowerInvariant())
            {
                case "generate_and_spawn_object":
                case "generateandspawnobject":
                {
                    if (modelLoader == null) modelLoader = GetComponent<RuntimeModelLoader>();
                    if (modelLoader == null)
                    {
                        onGenerationError?.Invoke("RuntimeModelLoader is missing on SceneManager.");
                        return "generate_and_spawn_object:failed(no_loader)";
                    }

                    string prompt = ReadString(args, "prompt", "object_name", "name");
                    Vector3 pos = ReadVector3(args["hit_point"] ?? args["position"] ?? args["point"], fallbackHitPoint);
                    float estSize = ReadFloat(args, "estimated_size_meters", "size", "scale", 1.1f);
                    modelLoader.GenerateAndSpawn(prompt, pos, estSize, onGenerationProgress, onGenerationDone, onGenerationError);
                    return $"generate_and_spawn_object:started({prompt})";
                }

                case "spawn_procedural_object":
                case "spawnproceduralobject":
                {
                    string objName = ReadString(args, "object_name", "objectName", "name");
                    Vector3 pos = ReadVector3(args["position"] ?? args["hit_point"] ?? args["point"], fallbackHitPoint);
                    var parts = new List<CommandHistory.ProceduralPartData>();
                    if (args["parts"] is JArray partArr)
                    {
                        foreach (JToken pt in partArr)
                        {
                            if (pt is not JObject po) continue;
                            parts.Add(new CommandHistory.ProceduralPartData
                            {
                                shape = ReadString(po, "shape"),
                                localPosition = ReadVector3(po["local_pos"] ?? po["localPos"] ?? po["position"], Vector3.zero),
                                localRotation = ReadVector3(po["local_rot"] ?? po["localRot"] ?? po["rotation"], Vector3.zero),
                                localScale = ReadScale(po["local_scale"] ?? po["localScale"] ?? po["scale"], Vector3.one),
                                color = ReadString(po, "color", "hex_color")
                            });
                        }
                    }

                    string spawnedId = executor.SpawnProceduralObject(objName, parts, pos);
                    if (!string.IsNullOrEmpty(spawnedId)) lastSpawnedId = spawnedId;
                    return spawnedId != null ? $"spawn_procedural_object:{spawnedId}" : $"spawn_procedural_object:failed({objName})";
                }

                case "spawn_object":
                case "spawnobject":
                {
                    string assetId = ReadString(args, "asset_id", "assetId");
                    Vector3 pos = ReadVector3(args["position"] ?? args["hit_point"] ?? args["point"], fallbackHitPoint);
                    string spawnedId = executor.SpawnObject(assetId, pos);
                    if (!string.IsNullOrEmpty(spawnedId)) lastSpawnedId = spawnedId;
                    return spawnedId != null ? $"spawn_object:{spawnedId}" : $"spawn_object:failed({assetId})";
                }

                case "move_object":
                case "moveobject":
                {
                    string id = ResolveTargetId(args, fallbackSelectedId, lastSpawnedId);
                    Vector3 pos = ReadVector3(args["position"] ?? args["target_point"] ?? args["hit_point"], fallbackHitPoint);
                    return executor.MoveObject(id, pos) ? $"move_object:{id}" : $"move_object:failed({id})";
                }

                case "rotate_object":
                case "rotateobject":
                {
                    string id = ResolveTargetId(args, fallbackSelectedId, lastSpawnedId);
                    Vector3 euler = args["euler"] != null || args["rotation"] != null
                        ? ReadVector3(args["euler"] ?? args["rotation"], Vector3.zero)
                        : new Vector3(0f, ReadFloat(args, "yaw_degrees", "yaw", "angle", 0f), 0f);
                    bool relative = args["relative"]?.Value<bool>() ?? true;
                    return executor.RotateObject(id, euler, relative) ? $"rotate_object:{id}" : $"rotate_object:failed({id})";
                }

                case "scale_object":
                case "scaleobject":
                {
                    string id = ResolveTargetId(args, fallbackSelectedId, lastSpawnedId);
                    Vector3 scale = ReadScale(args["scale"] ?? args["factor"], Vector3.one);
                    return executor.ScaleObject(id, scale) ? $"scale_object:{id}" : $"scale_object:failed({id})";
                }

                case "set_material_color":
                case "setmaterialcolor":
                {
                    string id = ResolveTargetId(args, fallbackSelectedId, lastSpawnedId);
                    string color = ReadString(args, "color", "hex_color", "color_hex");
                    return executor.SetMaterialColor(id, color) ? $"set_material_color:{id}" : $"set_material_color:failed({id})";
                }

                case "delete_object":
                case "deleteobject":
                {
                    string id = ResolveTargetId(args, fallbackSelectedId, lastSpawnedId);
                    return executor.DeleteObject(id) ? $"delete_object:{id}" : $"delete_object:failed({id})";
                }

                case "undo_last_action":
                case "undolastaction":
                case "undo":
                {
                    return executor.UndoLastAction() ? "undo_last_action:ok" : "undo_last_action:empty";
                }

                default:
                    Debug.LogWarning($"[CommandDispatcher] Unknown tool '{toolName}'.");
                    return $"unknown:{toolName}";
            }
        }

        private static string ResolveTargetId(JObject args, string fallbackSelectedId, string lastSpawnedId)
        {
            string id = ReadString(args, "object_id", "objectId", "target_id", "id");
            if (string.IsNullOrEmpty(id) ||
                string.Equals(id, "last_spawned", StringComparison.OrdinalIgnoreCase) ||
                string.Equals(id, "last", StringComparison.OrdinalIgnoreCase))
            {
                return !string.IsNullOrEmpty(lastSpawnedId) ? lastSpawnedId : fallbackSelectedId;
            }
            if (string.Equals(id, "selected", StringComparison.OrdinalIgnoreCase))
            {
                return !string.IsNullOrEmpty(fallbackSelectedId) ? fallbackSelectedId : lastSpawnedId;
            }
            return id;
        }

        private static string ReadString(JObject obj, params string[] keys)
        {
            for (int i = 0; i < keys.Length; i++)
            {
                if (obj.TryGetValue(keys[i], StringComparison.OrdinalIgnoreCase, out JToken token) && token.Type != JTokenType.Null)
                {
                    return token.ToString().Trim();
                }
            }
            return string.Empty;
        }

        private static float ReadFloat(JObject obj, string k1, string k2, string k3, float fallback)
        {
            JToken token = obj[k1] ?? obj[k2] ?? obj[k3];
            return token != null && float.TryParse(token.ToString(), out float val) ? val : fallback;
        }

        private static Vector3 ReadVector3(JToken token, Vector3 fallback)
        {
            if (token == null || token.Type == JTokenType.Null) return fallback;

            if (token is JArray arr && arr.Count >= 3)
            {
                return new Vector3(arr[0].Value<float>(), arr[1].Value<float>(), arr[2].Value<float>());
            }

            if (token is JObject obj)
            {
                float x = obj["x"]?.Value<float>() ?? fallback.x;
                float y = obj["y"]?.Value<float>() ?? fallback.y;
                float z = obj["z"]?.Value<float>() ?? fallback.z;
                return new Vector3(x, y, z);
            }

            return fallback;
        }

        private static Vector3 ReadScale(JToken token, Vector3 fallback)
        {
            if (token == null || token.Type == JTokenType.Null) return fallback;

            if (token.Type == JTokenType.Float || token.Type == JTokenType.Integer)
            {
                float s = token.Value<float>();
                return new Vector3(s, s, s);
            }

            return ReadVector3(token, fallback);
        }
    }
}
