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
        private readonly Dictionary<string, int> _spawnCounters = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);

        private static readonly Dictionary<string, Color> NamedColors = new Dictionary<string, Color>(StringComparer.OrdinalIgnoreCase)
        {
            { "red", Color.red },
            { "green", Color.green },
            { "blue", Color.blue },
            { "yellow", Color.yellow },
            { "white", Color.white },
            { "black", Color.black },
            { "gray", Color.gray },
            { "grey", Color.gray },
            { "cyan", Color.cyan },
            { "magenta", Color.magenta },
            { "orange", new Color(1f, 0.5f, 0.1f, 1f) },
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
            // Re-snap to ground after scale change so object doesn't float or sink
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
            if (commandHistory != null)
            {
                commandHistory.Push(new CommandHistory.UndoRecord
                {
                    type = CommandHistory.ActionType.Delete,
                    objectId = objectId,
                    assetId = assetId,
                    position = go.transform.position,
                    rotation = go.transform.rotation,
                    scale = go.transform.localScale,
                    previousColors = CaptureColors(go)
                });
            }

            _objectsById.Remove(objectId);
            _assetIdsByObjectId.Remove(objectId);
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
                    string restoredId = SpawnInternal(record.assetId, record.position, record.objectId, recordHistory: false);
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

            EnsureCollider(instance);
            instance.transform.position = ComputeGroundSnappedPosition(instance, hitPoint);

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

        private Vector3 ComputeGroundSnappedPosition(GameObject go, Vector3 referencePoint)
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
            if (Physics.Raycast(rayOrigin, Vector3.down, out RaycastHit hit, groundRaycastDistance, groundSnapMask, QueryTriggerInteraction.Ignore))
            {
                targetGroundY = hit.point.y;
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
