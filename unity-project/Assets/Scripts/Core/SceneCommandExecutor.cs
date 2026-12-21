using System;
using System.Collections.Generic;
using UnityEngine;

namespace VoiceSceneBuilder.Core
{
    public class SceneCommandExecutor : MonoBehaviour
    {
        [SerializeField] private PrefabRegistry prefabRegistry;
        [SerializeField] private CommandHistory commandHistory;
        [SerializeField] private Transform spawnedObjectsParent;
        [SerializeField] private LayerMask groundSnapMask = ~0;
        [SerializeField] private float groundRaycastHeight = 5f;
        [SerializeField] private float groundRaycastDistance = 20f;

        private readonly Dictionary<string, GameObject> _objectsById = new Dictionary<string, GameObject>(StringComparer.OrdinalIgnoreCase);
        private readonly Dictionary<string, string> _assetIdsByObjectId = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        private readonly Dictionary<string, List<CommandHistory.ProceduralPartData>> _proceduralByObjectId =
            new Dictionary<string, List<CommandHistory.ProceduralPartData>>(StringComparer.OrdinalIgnoreCase);
        private readonly Dictionary<string, int> _spawnCounters = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);

        private static Mesh _cachedConeMesh;
        private static Shader _cachedUrpLit;

        private static readonly Dictionary<string, Color> NamedColors = new Dictionary<string, Color>(StringComparer.OrdinalIgnoreCase)
        {
            { "red", Color.red },
            { "green", new Color(0.13f, 0.72f, 0.31f, 1f) },
            { "blue", new Color(0.18f, 0.48f, 0.95f, 1f) },
            { "yellow", new Color(0.98f, 0.8f, 0.12f, 1f) },
            { "white", Color.white },
            { "black", new Color(0.1f, 0.1f, 0.12f, 1f) },
            { "gray", Color.gray },
            { "grey", Color.gray },
            { "silver", new Color(0.75f, 0.78f, 0.82f, 1f) },
            { "cyan", Color.cyan },
            { "teal", new Color(0.08f, 0.72f, 0.65f, 1f) },
            { "lime", new Color(0.52f, 0.85f, 0.18f, 1f) },
            { "navy", new Color(0.1f, 0.2f, 0.45f, 1f) },
            { "magenta", Color.magenta },
            { "orange", new Color(0.98f, 0.45f, 0.1f, 1f) },
            { "purple", new Color(0.55f, 0.2f, 0.85f, 1f) },
            { "pink", new Color(1f, 0.45f, 0.7f, 1f) },
            { "brown", new Color(0.45f, 0.28f, 0.14f, 1f) },
            { "wood", new Color(0.55f, 0.35f, 0.18f, 1f) },
            { "gold", new Color(1f, 0.84f, 0f, 1f) }
        };

        public PrefabRegistry Registry => prefabRegistry;

        private void Awake()
        {
            if (commandHistory == null)
            {
                commandHistory = GetComponent<CommandHistory>();
            }
            if (spawnedObjectsParent == null)
            {
                var container = GameObject.Find("SpawnedObjects");
                if (container != null) spawnedObjectsParent = container.transform;
            }
        }

        public void Configure(PrefabRegistry registry, CommandHistory history, Transform parent)
        {
            prefabRegistry = registry;
            commandHistory = history;
            spawnedObjectsParent = parent;
        }

        public string SpawnObject(string assetId, Vector3 hitPoint)
        {
            return SpawnInternal(assetId, hitPoint, null, recordHistory: true);
        }

        public string SpawnProceduralObject(string objectName, List<CommandHistory.ProceduralPartData> parts, Vector3 hitPoint)
        {
            return SpawnProceduralInternal(objectName, parts, hitPoint, null, recordHistory: true);
        }

        public string RegisterExternalObject(string preferredBaseName, GameObject instance, Vector3 hitPoint, bool recordHistory = true)
        {
            if (instance == null) return null;

            string safeBase = SanitizeObjectName(preferredBaseName);
            string objectId = NextObjectId(safeBase);
            instance.name = objectId;
            if (spawnedObjectsParent != null)
            {
                instance.transform.SetParent(spawnedObjectsParent, true);
            }

            Vector3 spawnSpot = ResolveFreeGroundSpot(hitPoint);
            EnsureCollider(instance);
            instance.transform.position = ComputeGroundSnappedPosition(instance, spawnSpot, ignoreSpawnedObjects: true);

            _objectsById[objectId] = instance;
            _assetIdsByObjectId[objectId] = safeBase;

            if (recordHistory && commandHistory != null)
            {
                commandHistory.Push(new CommandHistory.UndoRecord
                {
                    type = CommandHistory.ActionType.Spawn,
                    objectId = objectId,
                    assetId = safeBase
                });
            }

            return objectId;
        }

        public Vector3 SnapPointToGround(Vector3 point, float extraHeight = 0f)
        {
            Vector3 rayOrigin = new Vector3(point.x, point.y + groundRaycastHeight, point.z);
            if (Physics.Raycast(rayOrigin, Vector3.down, out RaycastHit hit, groundRaycastDistance, groundSnapMask, QueryTriggerInteraction.Ignore))
            {
                return new Vector3(point.x, hit.point.y + extraHeight, point.z);
            }
            return new Vector3(point.x, point.y + extraHeight, point.z);
        }

        public int ClearAllSpawned()
        {
            int count = 0;
            var toDestroy = new List<GameObject>(_objectsById.Values);
            for (int i = 0; i < toDestroy.Count; i++)
            {
                if (toDestroy[i] != null)
                {
                    Destroy(toDestroy[i]);
                    count++;
                }
            }

            if (spawnedObjectsParent != null)
            {
                for (int i = spawnedObjectsParent.childCount - 1; i >= 0; i--)
                {
                    Destroy(spawnedObjectsParent.GetChild(i).gameObject);
                }
            }

            _objectsById.Clear();
            _assetIdsByObjectId.Clear();
            _proceduralByObjectId.Clear();
            _spawnCounters.Clear();
            commandHistory?.Clear();
            return count;
        }

        private static string SanitizeObjectName(string raw)
        {
            if (string.IsNullOrWhiteSpace(raw)) return "generated_model";
            var sb = new System.Text.StringBuilder();
            string lower = raw.Trim().ToLowerInvariant();
            for (int i = 0; i < lower.Length && sb.Length < 28; i++)
            {
                char ch = lower[i];
                if (char.IsLetterOrDigit(ch)) sb.Append(ch);
                else if (ch == ' ' || ch == '_' || ch == '-') sb.Append('_');
            }
            string cleaned = sb.ToString().Trim('_');
            return string.IsNullOrEmpty(cleaned) ? "generated_model" : cleaned;
        }

        public bool MoveObject(string objectId, Vector3 targetPoint)
        {
            if (!TryGetObject(objectId, out GameObject go)) return false;

            RecordTransformHistory(objectId, go);
            go.transform.position = ComputeGroundSnappedPosition(go, targetPoint);
            return true;
        }

        public bool RotateObject(string objectId, Vector3 eulerDelta, bool relative = true)
        {
            if (!TryGetObject(objectId, out GameObject go)) return false;

            RecordTransformHistory(objectId, go);
            if (relative)
            {
                go.transform.Rotate(eulerDelta, Space.World);
            }
            else
            {
                go.transform.rotation = Quaternion.Euler(eulerDelta);
            }
            return true;
        }

        public bool ScaleObject(string objectId, Vector3 scale)
        {
            if (!TryGetObject(objectId, out GameObject go)) return false;

            RecordTransformHistory(objectId, go);
            Vector3 currentPos = go.transform.position;
            go.transform.localScale = new Vector3(
                Mathf.Max(0.05f, scale.x),
                Mathf.Max(0.05f, scale.y),
                Mathf.Max(0.05f, scale.z)
            );
            go.transform.position = ComputeGroundSnappedPosition(go, currentPos);
            return true;
        }

        public bool SetMaterialColor(string objectId, string colorValue)
        {
            if (!TryGetObject(objectId, out GameObject go)) return false;
            if (!TryParseColor(colorValue, out Color parsedColor))
            {
                Debug.LogWarning($"[SceneCommandExecutor] Invalid color '{colorValue}'.");
                return false;
            }

            Color[] previousColors = CaptureColors(go);
            ApplyColorToRenderers(go, parsedColor);

            if (commandHistory != null)
            {
                commandHistory.Push(new CommandHistory.UndoRecord
                {
                    type = CommandHistory.ActionType.Color,
                    objectId = objectId,
                    previousColors = previousColors
                });
            }
            return true;
        }

        public bool DeleteObject(string objectId)
        {
            if (!TryGetObject(objectId, out GameObject go)) return false;

            _assetIdsByObjectId.TryGetValue(objectId, out string assetId);
            _proceduralByObjectId.TryGetValue(objectId, out List<CommandHistory.ProceduralPartData> procParts);

            if (commandHistory != null)
            {
                commandHistory.Push(new CommandHistory.UndoRecord
                {
                    type = CommandHistory.ActionType.Delete,
                    objectId = objectId,
                    assetId = assetId,
                    proceduralParts = procParts,
                    position = go.transform.position,
                    rotation = go.transform.rotation,
                    scale = go.transform.localScale,
                    previousColors = CaptureColors(go)
                });
            }

            _objectsById.Remove(objectId);
            _assetIdsByObjectId.Remove(objectId);
            _proceduralByObjectId.Remove(objectId);
            Destroy(go);
            return true;
        }

        public bool UndoLastAction()
        {
            if (commandHistory == null || !commandHistory.TryPop(out CommandHistory.UndoRecord record))
            {
                return false;
            }

            switch (record.type)
            {
                case CommandHistory.ActionType.Spawn:
                    if (TryGetObject(record.objectId, out GameObject spawned))
                    {
                        _objectsById.Remove(record.objectId);
                        _assetIdsByObjectId.Remove(record.objectId);
                        _proceduralByObjectId.Remove(record.objectId);
                        Destroy(spawned);
                    }
                    return true;

                case CommandHistory.ActionType.Transform:
                    if (TryGetObject(record.objectId, out GameObject target))
                    {
                        target.transform.SetPositionAndRotation(record.position, record.rotation);
                        target.transform.localScale = record.scale;
                    }
                    return true;

                case CommandHistory.ActionType.Color:
                    if (TryGetObject(record.objectId, out GameObject colored))
                    {
                        RestoreColors(colored, record.previousColors);
                    }
                    return true;

                case CommandHistory.ActionType.Delete:
                    string restoredId = record.proceduralParts != null && record.proceduralParts.Count > 0
                        ? SpawnProceduralInternal(record.assetId, record.proceduralParts, record.position, record.objectId, recordHistory: false)
                        : SpawnInternal(record.assetId, record.position, record.objectId, recordHistory: false);

                    if (!string.IsNullOrEmpty(restoredId) && TryGetObject(restoredId, out GameObject restored))
                    {
                        restored.transform.SetPositionAndRotation(record.position, record.rotation);
                        restored.transform.localScale = record.scale;
                        RestoreColors(restored, record.previousColors);
                    }
                    return true;

                default:
                    return false;
            }
        }

        public bool TryGetObject(string objectId, out GameObject go)
        {
            if (string.IsNullOrWhiteSpace(objectId))
            {
                go = null;
                return false;
            }

            if (_objectsById.TryGetValue(objectId, out go) && go != null)
            {
                return true;
            }

            if (spawnedObjectsParent != null)
            {
                Transform child = spawnedObjectsParent.Find(objectId);
                if (child != null)
                {
                    go = child.gameObject;
                    _objectsById[objectId] = go;
                    return true;
                }
            }

            go = null;
            return false;
        }

        private string SpawnInternal(string assetId, Vector3 hitPoint, string explicitObjectId, bool recordHistory)
        {
            if (prefabRegistry == null || !prefabRegistry.TryGetPrefab(assetId, out GameObject prefab))
            {
                Debug.LogWarning($"[SceneCommandExecutor] Asset '{assetId}' not found in PrefabRegistry.");
                return null;
            }

            string objectId = string.IsNullOrWhiteSpace(explicitObjectId) ? NextObjectId(assetId) : explicitObjectId;
            GameObject instance = Instantiate(prefab, hitPoint, Quaternion.identity, spawnedObjectsParent);
            instance.name = objectId;

            Vector3 spawnSpot = ResolveFreeGroundSpot(hitPoint);
            EnsureCollider(instance);
            instance.transform.position = ComputeGroundSnappedPosition(instance, spawnSpot, ignoreSpawnedObjects: true);

            _objectsById[objectId] = instance;
            _assetIdsByObjectId[objectId] = assetId;

            if (recordHistory && commandHistory != null)
            {
                commandHistory.Push(new CommandHistory.UndoRecord
                {
                    type = CommandHistory.ActionType.Spawn,
                    objectId = objectId,
                    assetId = assetId
                });
            }

            return objectId;
        }

        private string SpawnProceduralInternal(
            string objectName,
            List<CommandHistory.ProceduralPartData> parts,
            Vector3 hitPoint,
            string explicitObjectId,
            bool recordHistory)
        {
            if (parts == null || parts.Count == 0) return null;

            string baseName = string.IsNullOrWhiteSpace(objectName) ? "custom_object" : objectName.Trim();
            string objectId = string.IsNullOrWhiteSpace(explicitObjectId) ? NextObjectId(baseName) : explicitObjectId;

            var root = new GameObject(objectId);
            if (spawnedObjectsParent != null) root.transform.SetParent(spawnedObjectsParent, false);
            root.transform.position = hitPoint;

            Shader urpLit = GetUrpLitShader();

            for (int i = 0; i < parts.Count; i++)
            {
                CommandHistory.ProceduralPartData p = parts[i];
                GameObject partGo = CreatePartPrimitive(p.shape);
                partGo.name = $"Part_{i}_{p.shape}";
                partGo.transform.SetParent(root.transform, false);
                partGo.transform.localPosition = p.localPosition;
                partGo.transform.localRotation = Quaternion.Euler(p.localRotation);
                partGo.transform.localScale = new Vector3(
                    Mathf.Max(0.01f, p.localScale.x),
                    Mathf.Max(0.01f, p.localScale.y),
                    Mathf.Max(0.01f, p.localScale.z)
                );

                Collider col = partGo.GetComponent<Collider>();
                if (col != null) Destroy(col);

                Renderer rend = partGo.GetComponent<Renderer>();
                if (rend != null && urpLit != null)
                {
                    var mat = new Material(urpLit);
                    Color c = TryParseColor(p.color, out Color parsed) ? parsed : new Color(0.6f, 0.7f, 0.85f, 1f);
                    if (mat.HasProperty("_BaseColor")) mat.SetColor("_BaseColor", c);
                    mat.color = c;
                    rend.material = mat;
                }
            }

            EnsureCollider(root);
            root.transform.position = ComputeGroundSnappedPosition(root, hitPoint);

            _objectsById[objectId] = root;
            _assetIdsByObjectId[objectId] = baseName;
            _proceduralByObjectId[objectId] = new List<CommandHistory.ProceduralPartData>(parts);

            if (recordHistory && commandHistory != null)
            {
                commandHistory.Push(new CommandHistory.UndoRecord
                {
                    type = CommandHistory.ActionType.Spawn,
                    objectId = objectId,
                    assetId = baseName,
                    proceduralParts = _proceduralByObjectId[objectId]
                });
            }

            return objectId;
        }

        private static GameObject CreatePartPrimitive(string shape)
        {
            string s = (shape ?? "cube").Trim().ToLowerInvariant();
            switch (s)
            {
                case "sphere":
                    return GameObject.CreatePrimitive(PrimitiveType.Sphere);
                case "cylinder":
                    return GameObject.CreatePrimitive(PrimitiveType.Cylinder);
                case "capsule":
                    return GameObject.CreatePrimitive(PrimitiveType.Capsule);
                case "cone":
                case "pyramid":
                    var go = new GameObject("Cone");
                    go.AddComponent<MeshFilter>().sharedMesh = GetOrCreateConeMesh();
                    go.AddComponent<MeshRenderer>();
                    return go;
                default:
                    return GameObject.CreatePrimitive(PrimitiveType.Cube);
            }
        }

        private static Shader GetUrpLitShader()
        {
            if (_cachedUrpLit == null)
            {
                _cachedUrpLit = Shader.Find("Universal Render Pipeline/Lit") ?? Shader.Find("Standard");
            }
            return _cachedUrpLit;
        }

        private static Mesh GetOrCreateConeMesh()
        {
            if (_cachedConeMesh != null) return _cachedConeMesh;

            const int segments = 20;
            var mesh = new Mesh { name = "ProceduralCone" };
            var verts = new List<Vector3>();
            var tris = new List<int>();

            Vector3 apex = new Vector3(0f, 0.5f, 0f);
            Vector3 bottomCenter = new Vector3(0f, -0.5f, 0f);

            // Side triangles (each face has own vertices for crisp flat shading)
            for (int i = 0; i < segments; i++)
            {
                float a0 = i * Mathf.PI * 2f / segments;
                float a1 = (i + 1) * Mathf.PI * 2f / segments;
                Vector3 v0 = new Vector3(Mathf.Cos(a0) * 0.5f, -0.5f, Mathf.Sin(a0) * 0.5f);
                Vector3 v1 = new Vector3(Mathf.Cos(a1) * 0.5f, -0.5f, Mathf.Sin(a1) * 0.5f);

                int idx = verts.Count;
                verts.Add(apex);
                verts.Add(v1);
                verts.Add(v0);
                tris.Add(idx);
                tris.Add(idx + 1);
                tris.Add(idx + 2);

                int bIdx = verts.Count;
                verts.Add(bottomCenter);
                verts.Add(v0);
                verts.Add(v1);
                tris.Add(bIdx);
                tris.Add(bIdx + 1);
                tris.Add(bIdx + 2);
            }

            mesh.SetVertices(verts);
            mesh.SetTriangles(tris, 0);
            mesh.RecalculateNormals();
            mesh.RecalculateBounds();
            _cachedConeMesh = mesh;
            return _cachedConeMesh;
        }

        private string NextObjectId(string assetId)
        {
            _spawnCounters.TryGetValue(assetId, out int count);
            count++;
            _spawnCounters[assetId] = count;
            string candidate = $"{assetId}_{count}";
            while (_objectsById.ContainsKey(candidate))
            {
                count++;
                _spawnCounters[assetId] = count;
                candidate = $"{assetId}_{count}";
            }
            return candidate;
        }

        private void RecordTransformHistory(string objectId, GameObject go)
        {
            if (commandHistory == null) return;
            commandHistory.Push(new CommandHistory.UndoRecord
            {
                type = CommandHistory.ActionType.Transform,
                objectId = objectId,
                position = go.transform.position,
                rotation = go.transform.rotation,
                scale = go.transform.localScale
            });
        }

        private Vector3 ResolveFreeGroundSpot(Vector3 preferredPoint, float minSpacing = 1.6f)
        {
            Vector3 floorPoint = SnapPointToGround(preferredPoint, 0f);
            if (!IsSpotOccupied(floorPoint, minSpacing))
            {
                return floorPoint;
            }

            for (int ring = 1; ring <= 4; ring++)
            {
                float radius = ring * 2.2f;
                for (int step = 0; step < 8; step++)
                {
                    float angle = step * (Mathf.PI * 0.25f);
                    Vector3 candidate = new Vector3(
                        floorPoint.x + Mathf.Cos(angle) * radius,
                        floorPoint.y,
                        floorPoint.z + Mathf.Sin(angle) * radius);
                    if (!IsSpotOccupied(candidate, minSpacing))
                    {
                        return candidate;
                    }
                }
            }
            return floorPoint;
        }

        private bool IsSpotOccupied(Vector3 point, float minSpacing)
        {
            float minSq = minSpacing * minSpacing;
            foreach (var kv in _objectsById)
            {
                if (kv.Value == null) continue;
                Vector3 p = kv.Value.transform.position;
                float dx = p.x - point.x;
                float dz = p.z - point.z;
                if (dx * dx + dz * dz < minSq) return true;
            }
            return false;
        }

        private bool IsDescendantOfSpawned(Collider col)
        {
            if (col == null || spawnedObjectsParent == null) return false;
            return col.transform.IsChildOf(spawnedObjectsParent);
        }

        private Vector3 ComputeGroundSnappedPosition(GameObject go, Vector3 referencePoint, bool ignoreSpawnedObjects = false)
        {
            Collider[] ownColliders = go.GetComponentsInChildren<Collider>(true);
            bool[] prevEnabled = new bool[ownColliders.Length];
            for (int i = 0; i < ownColliders.Length; i++)
            {
                prevEnabled[i] = ownColliders[i].enabled;
                ownColliders[i].enabled = false;
            }

            float targetGroundY = referencePoint.y;
            Vector3 rayOrigin = new Vector3(referencePoint.x, referencePoint.y + groundRaycastHeight, referencePoint.z);
            RaycastHit[] hits = Physics.RaycastAll(rayOrigin, Vector3.down, groundRaycastDistance, groundSnapMask, QueryTriggerInteraction.Ignore);
            float bestY = float.MinValue;
            bool foundHit = false;
            for (int i = 0; i < hits.Length; i++)
            {
                if (ignoreSpawnedObjects && IsDescendantOfSpawned(hits[i].collider)) continue;
                if (hits[i].point.y > bestY)
                {
                    bestY = hits[i].point.y;
                    foundHit = true;
                }
            }
            if (foundHit)
            {
                targetGroundY = bestY;
            }

            for (int i = 0; i < ownColliders.Length; i++)
            {
                ownColliders[i].enabled = prevEnabled[i];
            }

            float bottomOffset = GetBottomOffset(go);
            return new Vector3(referencePoint.x, targetGroundY + bottomOffset, referencePoint.z);
        }

        private static float GetBottomOffset(GameObject go)
        {
            Renderer[] renderers = go.GetComponentsInChildren<Renderer>();
            if (renderers.Length == 0) return 0f;

            Bounds combined = renderers[0].bounds;
            for (int i = 1; i < renderers.Length; i++)
            {
                combined.Encapsulate(renderers[i].bounds);
            }

            return go.transform.position.y - combined.min.y;
        }

        private static void EnsureCollider(GameObject go)
        {
            if (go.GetComponentInChildren<Collider>() != null) return;

            var box = go.AddComponent<BoxCollider>();
            Renderer[] renderers = go.GetComponentsInChildren<Renderer>();
            if (renderers.Length > 0)
            {
                Bounds combined = renderers[0].bounds;
                for (int i = 1; i < renderers.Length; i++)
                {
                    combined.Encapsulate(renderers[i].bounds);
                }
                box.center = go.transform.InverseTransformPoint(combined.center);
                box.size = Vector3.Scale(combined.size, new Vector3(
                    1f / Mathf.Max(0.001f, go.transform.lossyScale.x),
                    1f / Mathf.Max(0.001f, go.transform.lossyScale.y),
                    1f / Mathf.Max(0.001f, go.transform.lossyScale.z)
                ));
            }
        }

        private static bool TryParseColor(string value, out Color color)
        {
            if (string.IsNullOrWhiteSpace(value))
            {
                color = default;
                return false;
            }

            string trimmed = value.Trim();
            if (NamedColors.TryGetValue(trimmed, out color))
            {
                return true;
            }

            if (!trimmed.StartsWith("#", StringComparison.Ordinal) && (trimmed.Length == 6 || trimmed.Length == 8))
            {
                trimmed = "#" + trimmed;
            }

            return ColorUtility.TryParseHtmlString(trimmed, out color);
        }

        private static Color[] CaptureColors(GameObject go)
        {
            Renderer[] renderers = go.GetComponentsInChildren<Renderer>();
            var list = new List<Color>();
            for (int i = 0; i < renderers.Length; i++)
            {
                Material[] mats = renderers[i].materials;
                for (int j = 0; j < mats.Length; j++)
                {
                    list.Add(mats[j].HasProperty("_BaseColor") ? mats[j].GetColor("_BaseColor") : mats[j].color);
                }
            }
            return list.ToArray();
        }

        private static void ApplyColorToRenderers(GameObject go, Color color)
        {
            Renderer[] renderers = go.GetComponentsInChildren<Renderer>();
            for (int i = 0; i < renderers.Length; i++)
            {
                Material[] mats = renderers[i].materials;
                for (int j = 0; j < mats.Length; j++)
                {
                    if (mats[j].HasProperty("_BaseColor")) mats[j].SetColor("_BaseColor", color);
                    mats[j].color = color;
                }
            }
        }

        private static void RestoreColors(GameObject go, Color[] colors)
        {
            if (colors == null || colors.Length == 0) return;

            Renderer[] renderers = go.GetComponentsInChildren<Renderer>();
            int index = 0;
            for (int i = 0; i < renderers.Length; i++)
            {
                Material[] mats = renderers[i].materials;
                for (int j = 0; j < mats.Length && index < colors.Length; j++)
                {
                    Color c = colors[index++];
                    if (mats[j].HasProperty("_BaseColor")) mats[j].SetColor("_BaseColor", c);
                    mats[j].color = c;
                }
            }
        }
    }
}
