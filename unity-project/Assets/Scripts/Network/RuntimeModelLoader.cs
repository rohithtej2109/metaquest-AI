using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using Newtonsoft.Json.Linq;
using TMPro;
using UnityEngine;
using UnityEngine.Networking;
using VoiceSceneBuilder.Core;

namespace VoiceSceneBuilder.Network
{
    public class RuntimeModelLoader : MonoBehaviour
    {
        [Header("Dependencies")]
        [SerializeField] private BackendClient backendClient;
        [SerializeField] private SceneCommandExecutor executor;

        [Header("Polling & Cache")]
        [SerializeField] private float pollIntervalSeconds = 0.6f;

        private string _cacheFolder;
        private Shader _cachedUnlit;
        private Shader _cachedLit;

        private void Awake()
        {
            _cacheFolder = Path.Combine(Application.persistentDataPath, "GeneratedModels");
            Directory.CreateDirectory(_cacheFolder);

            if (backendClient == null) backendClient = GetComponent<BackendClient>();
            if (executor == null) executor = GetComponent<SceneCommandExecutor>();
        }

        public void Configure(BackendClient client, SceneCommandExecutor commandExecutor)
        {
            backendClient = client;
            executor = commandExecutor;
        }

        public void GenerateAndSpawn(
            string prompt,
            Vector3 hitPoint,
            float estimatedSizeMeters,
            Action<string, int> onProgress = null,
            Action<string> onSpawned = null,
            Action<string> onError = null)
        {
            if (backendClient == null || executor == null)
            {
                onError?.Invoke("Missing BackendClient or SceneCommandExecutor.");
                return;
            }

            StartCoroutine(GenerateAndSpawnCoroutine(prompt, hitPoint, estimatedSizeMeters, onProgress, onSpawned, onError));
        }

        public void SpawnFromGlbUrl(
            string prompt,
            string glbUrl,
            Vector3 hitPoint,
            float estimatedSizeMeters,
            Action<string, int> onProgress = null,
            Action<string> onSpawned = null,
            Action<string> onError = null)
        {
            if (executor == null)
            {
                onError?.Invoke("Missing SceneCommandExecutor.");
                return;
            }

            StartCoroutine(SpawnFromGlbUrlCoroutine(prompt, glbUrl, hitPoint, estimatedSizeMeters, onProgress, onSpawned, onError));
        }

        private IEnumerator GenerateAndSpawnCoroutine(
            string prompt,
            Vector3 hitPoint,
            float estimatedSizeMeters,
            Action<string, int> onProgress,
            Action<string> onSpawned,
            Action<string> onError)
        {
            GameObject placeholder = CreateHolographicPlaceholder(prompt, hitPoint, estimatedSizeMeters, out TMP_Text progressText);
            onProgress?.Invoke(prompt, 0);

            Generate3DJobStatus job = null;
            string startErr = null;
            bool startDone = false;

            backendClient.StartGenerate3D(
                prompt,
                estimatedSizeMeters,
                res => { job = res; startDone = true; },
                err => { startErr = err; startDone = true; });

            yield return new WaitUntil(() => startDone);

            if (!string.IsNullOrEmpty(startErr) || job == null)
            {
                if (placeholder != null) Destroy(placeholder);
                onError?.Invoke(startErr ?? "Failed to start 3D generation job.");
                yield break;
            }

            while (job.status != "completed" && job.status != "failed")
            {
                UpdatePlaceholderLabel(progressText, prompt, job.progress);
                onProgress?.Invoke(prompt, job.progress);
                yield return new WaitForSeconds(pollIntervalSeconds);

                bool pollDone = false;
                string pollErr = null;
                backendClient.PollGenerate3D(
                    job.job_id,
                    res => { job = res; pollDone = true; },
                    err => { pollErr = err; pollDone = true; });

                yield return new WaitUntil(() => pollDone);

                if (!string.IsNullOrEmpty(pollErr) || job == null)
                {
                    if (placeholder != null) Destroy(placeholder);
                    onError?.Invoke(pollErr ?? "Polling 3D job failed.");
                    yield break;
                }
            }

            if (job.status == "failed" || string.IsNullOrEmpty(job.glb_url))
            {
                if (placeholder != null) Destroy(placeholder);
                onError?.Invoke(job.error ?? "3D generation failed.");
                yield break;
            }

            UpdatePlaceholderLabel(progressText, prompt, 100);
            onProgress?.Invoke(prompt, 100);

            yield return DownloadCacheAndInstantiate(prompt, job.glb_url, hitPoint, estimatedSizeMeters, placeholder, onSpawned, onError);
        }

        private IEnumerator SpawnFromGlbUrlCoroutine(
            string prompt,
            string glbUrl,
            Vector3 hitPoint,
            float estimatedSizeMeters,
            Action<string, int> onProgress,
            Action<string> onSpawned,
            Action<string> onError)
        {
            GameObject placeholder = CreateHolographicPlaceholder(prompt, hitPoint, estimatedSizeMeters, out TMP_Text progressText);
            UpdatePlaceholderLabel(progressText, prompt, 90);
            onProgress?.Invoke(prompt, 90);
            yield return DownloadCacheAndInstantiate(prompt, glbUrl, hitPoint, estimatedSizeMeters, placeholder, onSpawned, onError);
        }

        private IEnumerator DownloadCacheAndInstantiate(
            string prompt,
            string glbUrl,
            Vector3 hitPoint,
            float estimatedSizeMeters,
            GameObject placeholder,
            Action<string> onSpawned,
            Action<string> onError)
        {
            string localPath = Path.Combine(_cacheFolder, ComputePromptHash(glbUrl + "|v5") + ".glb");
            byte[] glbBytes = null;

            if (File.Exists(localPath))
            {
                glbBytes = File.ReadAllBytes(localPath);
            }
            else
            {
                using var req = UnityWebRequest.Get(glbUrl);
                req.timeout = 60;
                yield return req.SendWebRequest();

                if (req.result != UnityWebRequest.Result.Success)
                {
                    if (placeholder != null) Destroy(placeholder);
                    onError?.Invoke($"GLB download failed: {req.error}");
                    yield break;
                }

                glbBytes = req.downloadHandler.data;
                if (glbBytes != null && glbBytes.Length > 0)
                {
                    File.WriteAllBytes(localPath, glbBytes);
                }
            }

            if (glbBytes == null || glbBytes.Length < 20)
            {
                if (placeholder != null) Destroy(placeholder);
                onError?.Invoke("Downloaded GLB file is empty or invalid.");
                yield break;
            }

            GameObject loadedModel = null;
            string loadError = null;

#if HAS_GLTFAST
            var gltf = new GLTFast.GltfImport();
            Task<bool> loadTask = gltf.LoadGltfBinary(glbBytes, new Uri(localPath));
            while (!loadTask.IsCompleted) yield return null;

            if (loadTask.Result)
            {
                loadedModel = new GameObject(prompt);
                Task<bool> instTask = gltf.InstantiateMainSceneAsync(loadedModel.transform);
                while (!instTask.IsCompleted) yield return null;
                if (!instTask.Result)
                {
                    Destroy(loadedModel);
                    loadedModel = null;
                    loadError = "glTFast failed to instantiate scene.";
                }
            }
            else
            {
                loadError = "glTFast failed to parse GLB.";
            }
#else
            yield return ParseGlbFallbackCoroutine(prompt, glbBytes, go => loadedModel = go, err => loadError = err);
#endif

            if (placeholder != null) Destroy(placeholder);

            if (loadedModel == null)
            {
                onError?.Invoke(loadError ?? "Failed to instantiate GLB model.");
                yield break;
            }

            NormalizeBoundsScale(loadedModel, estimatedSizeMeters);
            OrientModelThreeQuarterTowardCamera(loadedModel, hitPoint);
            string objectId = executor.RegisterExternalObject(prompt, loadedModel, hitPoint, recordHistory: true);
            onSpawned?.Invoke(objectId);
        }

        private static void OrientModelThreeQuarterTowardCamera(GameObject root, Vector3 targetPos)
        {
            if (Camera.main == null) return;
            Vector3 toCam = Camera.main.transform.position - targetPos;
            toCam.y = 0f;
            if (toCam.sqrMagnitude < 0.001f) return;

            Quaternion lookAtCam = Quaternion.LookRotation(toCam.normalized, Vector3.up);
            // +38 deg gives an expressive 3/4 view showing front + side silhouettes (wheels, cab, screen)
            root.transform.rotation = lookAtCam * Quaternion.Euler(0f, 38f, 0f);
        }

        private IEnumerator ParseGlbFallbackCoroutine(
            string prompt,
            byte[] glbBytes,
            Action<GameObject> onLoaded,
            Action<string> onError)
        {
            uint magic = BitConverter.ToUInt32(glbBytes, 0);
            if (magic != 0x46546C67)
            {
                onError?.Invoke("Invalid GLB magic header.");
                yield break;
            }

            int offset = 12;
            string jsonStr = null;
            byte[] binChunk = null;

            while (offset + 8 <= glbBytes.Length)
            {
                int chunkLen = BitConverter.ToInt32(glbBytes, offset);
                uint chunkType = BitConverter.ToUInt32(glbBytes, offset + 4);
                offset += 8;
                if (offset + chunkLen > glbBytes.Length) break;

                if (chunkType == 0x4E4F534A)
                {
                    jsonStr = Encoding.UTF8.GetString(glbBytes, offset, chunkLen);
                }
                else if (chunkType == 0x004E4942)
                {
                    binChunk = new byte[chunkLen];
                    Buffer.BlockCopy(glbBytes, offset, binChunk, 0, chunkLen);
                }
                offset += chunkLen;
            }

            if (string.IsNullOrEmpty(jsonStr) || binChunk == null)
            {
                onError?.Invoke("GLB missing JSON or BIN chunk.");
                yield break;
            }

            JObject gltf = JObject.Parse(jsonStr);
            var accessors = gltf["accessors"] as JArray;
            var bufferViews = gltf["bufferViews"] as JArray;
            var materials = gltf["materials"] as JArray;
            var meshes = gltf["meshes"] as JArray;
            var nodes = gltf["nodes"] as JArray;
            var scenes = gltf["scenes"] as JArray;

            if (accessors == null || bufferViews == null || meshes == null)
            {
                onError?.Invoke("Unsupported GLB structure.");
                yield break;
            }

            var root = new GameObject(prompt);
            Shader litShader = GetLitShader();

            if (nodes != null && scenes != null && scenes.Count > 0)
            {
                int sceneIdx = gltf["scene"]?.Value<int>() ?? 0;
                sceneIdx = Mathf.Clamp(sceneIdx, 0, scenes.Count - 1);
                var rootNodes = scenes[sceneIdx]?["nodes"] as JArray;
                if (rootNodes != null)
                {
                    for (int r = 0; r < rootNodes.Count; r++)
                    {
                        InstantiateGltfNode(
                            rootNodes[r].Value<int>(),
                            root.transform,
                            nodes,
                            meshes,
                            accessors,
                            bufferViews,
                            materials,
                            binChunk,
                            litShader);
                        yield return null;
                    }
                }
            }
            else
            {
                for (int m = 0; m < meshes.Count; m++)
                {
                    InstantiateGltfMeshPrimitives(m, root.transform, meshes, accessors, bufferViews, materials, binChunk, litShader);
                    yield return null;
                }
            }

            onLoaded?.Invoke(root);
        }

        private void InstantiateGltfNode(
            int nodeIdx,
            Transform parent,
            JArray nodes,
            JArray meshes,
            JArray accessors,
            JArray bufferViews,
            JArray materials,
            byte[] binChunk,
            Shader litShader)
        {
            if (nodeIdx < 0 || nodeIdx >= nodes.Count) return;
            if (nodes[nodeIdx] is not JObject node) return;

            string nodeName = node["name"]?.ToString();
            var nodeGo = new GameObject(string.IsNullOrEmpty(nodeName) ? $"Node_{nodeIdx}" : nodeName);
            nodeGo.transform.SetParent(parent, false);

            if (node["translation"] is JArray tr && tr.Count >= 3)
            {
                // glTF RH (+X right) -> Unity LH (-X)
                nodeGo.transform.localPosition = new Vector3(-tr[0].Value<float>(), tr[1].Value<float>(), tr[2].Value<float>());
            }

            if (node["rotation"] is JArray rot && rot.Count >= 4)
            {
                // Exact X-mirror quaternion mapping from glTF RH to Unity LH
                nodeGo.transform.localRotation = new Quaternion(
                    rot[0].Value<float>(),
                    -rot[1].Value<float>(),
                    -rot[2].Value<float>(),
                    rot[3].Value<float>());
            }

            if (node["scale"] is JArray sc && sc.Count >= 3)
            {
                nodeGo.transform.localScale = new Vector3(sc[0].Value<float>(), sc[1].Value<float>(), sc[2].Value<float>());
            }

            if (node["mesh"] != null)
            {
                InstantiateGltfMeshPrimitives(
                    node["mesh"].Value<int>(),
                    nodeGo.transform,
                    meshes,
                    accessors,
                    bufferViews,
                    materials,
                    binChunk,
                    litShader);
            }

            if (node["children"] is JArray children)
            {
                for (int c = 0; c < children.Count; c++)
                {
                    InstantiateGltfNode(
                        children[c].Value<int>(),
                        nodeGo.transform,
                        nodes,
                        meshes,
                        accessors,
                        bufferViews,
                        materials,
                        binChunk,
                        litShader);
                }
            }
        }

        private void InstantiateGltfMeshPrimitives(
            int meshIdx,
            Transform parent,
            JArray meshes,
            JArray accessors,
            JArray bufferViews,
            JArray materials,
            byte[] binChunk,
            Shader litShader)
        {
            if (meshIdx < 0 || meshIdx >= meshes.Count) return;
            var prims = meshes[meshIdx]["primitives"] as JArray;
            if (prims == null) return;

            for (int p = 0; p < prims.Count; p++)
            {
                var prim = prims[p] as JObject;
                var attrs = prim?["attributes"] as JObject;
                if (attrs == null || attrs["POSITION"] == null) continue;

                int posAccIdx = attrs["POSITION"].Value<int>();
                Vector3[] positions = ReadVec3Accessor(accessors, bufferViews, binChunk, posAccIdx);
                Vector3[] normals = attrs["NORMAL"] != null
                    ? ReadVec3Accessor(accessors, bufferViews, binChunk, attrs["NORMAL"].Value<int>())
                    : null;
                int[] indices = prim["indices"] != null
                    ? ReadIndexAccessor(accessors, bufferViews, binChunk, prim["indices"].Value<int>())
                    : BuildSequentialIndices(positions.Length);

                var mesh = new Mesh { name = $"GlbMesh_{meshIdx}_{p}" };
                if (positions.Length > 65000) mesh.indexFormat = UnityEngine.Rendering.IndexFormat.UInt32;
                mesh.vertices = positions;
                if (normals != null && normals.Length == positions.Length) mesh.normals = normals;
                mesh.triangles = indices;
                if (normals == null) mesh.RecalculateNormals();
                mesh.RecalculateBounds();

                var partGo = new GameObject($"Part_{meshIdx}_{p}");
                partGo.transform.SetParent(parent, false);
                partGo.AddComponent<MeshFilter>().sharedMesh = mesh;
                var mr = partGo.AddComponent<MeshRenderer>();

                ApplyGltfMaterial(mr, materials, prim["material"], litShader);
            }
        }

        private static void ApplyGltfMaterial(MeshRenderer mr, JArray materials, JToken materialIndexToken, Shader litShader)
        {
            if (litShader == null) return;

            var mat = new Material(litShader);
            Color baseCol = Color.white;
            float metallic = 0.15f;
            float roughness = 0.55f;
            bool transparent = false;

            if (materials != null && materialIndexToken != null)
            {
                int matIdx = materialIndexToken.Value<int>();
                if (matIdx >= 0 && matIdx < materials.Count && materials[matIdx] is JObject matDef)
                {
                    var pbr = matDef["pbrMetallicRoughness"] as JObject;
                    if (pbr != null)
                    {
                        if (pbr["baseColorFactor"] is JArray factor && factor.Count >= 4)
                        {
                            baseCol = new Color(
                                factor[0].Value<float>(),
                                factor[1].Value<float>(),
                                factor[2].Value<float>(),
                                factor[3].Value<float>());
                        }
                        if (pbr["metallicFactor"] != null) metallic = pbr["metallicFactor"].Value<float>();
                        if (pbr["roughnessFactor"] != null) roughness = pbr["roughnessFactor"].Value<float>();
                    }

                    string alphaMode = matDef["alphaMode"]?.ToString();
                    if (string.Equals(alphaMode, "BLEND", StringComparison.OrdinalIgnoreCase) || baseCol.a < 0.99f)
                    {
                        transparent = true;
                    }

                    if (matDef["emissiveFactor"] is JArray em && em.Count >= 3)
                    {
                        var emCol = new Color(em[0].Value<float>(), em[1].Value<float>(), em[2].Value<float>());
                        if (emCol.maxColorComponent > 0.01f)
                        {
                            mat.EnableKeyword("_EMISSION");
                            if (mat.HasProperty("_EmissionColor")) mat.SetColor("_EmissionColor", emCol * 1.6f);
                        }
                    }
                }
            }

            if (transparent)
            {
                mat.SetFloat("_Surface", 1f);
                mat.SetFloat("_Blend", 0f);
                mat.SetInt("_SrcBlend", (int)UnityEngine.Rendering.BlendMode.SrcAlpha);
                mat.SetInt("_DstBlend", (int)UnityEngine.Rendering.BlendMode.OneMinusSrcAlpha);
                mat.SetInt("_ZWrite", 0);
                mat.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
                mat.renderQueue = 3000;
            }

            if (mat.HasProperty("_BaseColor")) mat.SetColor("_BaseColor", baseCol);
            mat.color = baseCol;
            if (mat.HasProperty("_Metallic")) mat.SetFloat("_Metallic", Mathf.Clamp01(metallic));
            if (mat.HasProperty("_Smoothness")) mat.SetFloat("_Smoothness", Mathf.Clamp01(1f - roughness));
            mr.material = mat;
        }

        private GameObject CreateHolographicPlaceholder(string prompt, Vector3 hitPoint, float sizeMeters, out TMP_Text label)
        {
            float size = Mathf.Clamp(sizeMeters, 0.35f, 4.0f);
            Vector3 groundPos = executor.SnapPointToGround(hitPoint, size * 0.5f);

            var root = new GameObject($"Placeholder_{prompt}");
            root.transform.position = groundPos;

            // Translucent glowing fill box
            var fillBox = GameObject.CreatePrimitive(PrimitiveType.Cube);
            fillBox.name = "HoloFill";
            Destroy(fillBox.GetComponent<Collider>());
            fillBox.transform.SetParent(root.transform, false);
            fillBox.transform.localScale = Vector3.one * size;
            var fillMat = CreateHoloMaterial(new Color(0.22f, 0.74f, 0.97f, 0.16f), transparent: true);
            if (fillMat != null) fillBox.GetComponent<Renderer>().material = fillMat;

            // Wireframe edge box via LineRenderer
            var lr = root.AddComponent<LineRenderer>();
            lr.useWorldSpace = false;
            lr.startWidth = 0.014f;
            lr.endWidth = 0.014f;
            lr.loop = false;
            var wireMat = CreateHoloMaterial(new Color(0.22f, 0.74f, 0.97f, 0.95f), transparent: false);
            if (wireMat != null) lr.material = wireMat;
            lr.startColor = new Color(0.22f, 0.74f, 0.97f, 0.95f);
            lr.endColor = new Color(0.55f, 0.36f, 0.96f, 0.95f);

            float h = size * 0.5f;
            Vector3[] wirePath =
            {
                new(-h, -h, -h), new(h, -h, -h), new(h, -h, h), new(-h, -h, h), new(-h, -h, -h),
                new(-h, h, -h), new(h, h, -h), new(h, -h, -h), new(h, h, -h),
                new(h, h, h), new(h, -h, h), new(h, h, h),
                new(-h, h, h), new(-h, -h, h), new(-h, h, h), new(-h, h, -h)
            };
            lr.positionCount = wirePath.Length;
            lr.SetPositions(wirePath);

            root.AddComponent<HoloPulseAnimator>();

            // Live 3D progress label floating above placeholder
            var labelGo = new GameObject("ProgressLabel");
            labelGo.transform.SetParent(root.transform, false);
            labelGo.transform.localPosition = new Vector3(0f, h + 0.25f, 0f);
            var tmp = labelGo.AddComponent<TextMeshPro>();
            tmp.fontSize = 2.4f;
            tmp.alignment = TextAlignmentOptions.Center;
            tmp.color = new Color(0.22f, 0.74f, 0.97f, 1f);
            tmp.text = $"Generating \"{prompt}\"... 0%";
            label = tmp;

            return root;
        }

        private static void UpdatePlaceholderLabel(TMP_Text label, string prompt, int progress)
        {
            if (label == null) return;
            label.text = $"Generating \"{prompt}\"... {progress}%";
            if (Camera.main != null)
            {
                label.transform.rotation = Quaternion.LookRotation(label.transform.position - Camera.main.transform.position);
            }
        }

        private Material CreateHoloMaterial(Color color, bool transparent)
        {
            if (_cachedUnlit == null) _cachedUnlit = Shader.Find("Universal Render Pipeline/Unlit") ?? Shader.Find("Unlit/Color");
            if (_cachedUnlit == null) return null;

            var mat = new Material(_cachedUnlit);
            if (transparent)
            {
                mat.SetFloat("_Surface", 1f);
                mat.SetFloat("_Blend", 0f);
                mat.SetInt("_SrcBlend", (int)UnityEngine.Rendering.BlendMode.SrcAlpha);
                mat.SetInt("_DstBlend", (int)UnityEngine.Rendering.BlendMode.OneMinusSrcAlpha);
                mat.SetInt("_ZWrite", 0);
                mat.renderQueue = 3000;
            }
            if (mat.HasProperty("_BaseColor")) mat.SetColor("_BaseColor", color);
            mat.color = color;
            return mat;
        }

        private Shader GetLitShader()
        {
            if (_cachedLit == null) _cachedLit = Shader.Find("Universal Render Pipeline/Lit") ?? Shader.Find("Standard");
            return _cachedLit;
        }

        private static void NormalizeBoundsScale(GameObject root, float targetSizeMeters)
        {
            Renderer[] renderers = root.GetComponentsInChildren<Renderer>();
            if (renderers.Length == 0) return;

            Bounds combined = renderers[0].bounds;
            for (int i = 1; i < renderers.Length; i++) combined.Encapsulate(renderers[i].bounds);

            float maxDim = Mathf.Max(combined.size.x, Mathf.Max(combined.size.y, combined.size.z));
            if (maxDim > 0.001f && targetSizeMeters > 0.05f)
            {
                float factor = targetSizeMeters / maxDim;
                root.transform.localScale *= factor;
            }
        }

        private static string ComputePromptHash(string prompt)
        {
            string normalized = (prompt ?? string.Empty).Trim().ToLowerInvariant();
            using var sha = SHA256.Create();
            byte[] bytes = sha.ComputeHash(Encoding.UTF8.GetBytes(normalized));
            var sb = new StringBuilder(16);
            for (int i = 0; i < 8; i++) sb.Append(bytes[i].ToString("x2"));
            return sb.ToString();
        }

        private static Vector3[] ReadVec3Accessor(JArray accessors, JArray bufferViews, byte[] bin, int accIdx)
        {
            var acc = accessors[accIdx];
            int bvIdx = acc["bufferView"].Value<int>();
            int count = acc["count"].Value<int>();
            int accOffset = acc["byteOffset"]?.Value<int>() ?? 0;

            var bv = bufferViews[bvIdx];
            int bvOffset = bv["byteOffset"]?.Value<int>() ?? 0;
            int stride = bv["byteStride"]?.Value<int>() ?? 12;

            var result = new Vector3[count];
            int start = bvOffset + accOffset;
            for (int i = 0; i < count; i++)
            {
                int pos = start + i * stride;
                float x = BitConverter.ToSingle(bin, pos);
                float y = BitConverter.ToSingle(bin, pos + 4);
                float z = BitConverter.ToSingle(bin, pos + 8);
                // Convert glTF right-handed (+Z out) to Unity left-handed
                result[i] = new Vector3(-x, y, z);
            }
            return result;
        }

        private static int[] ReadIndexAccessor(JArray accessors, JArray bufferViews, byte[] bin, int accIdx)
        {
            var acc = accessors[accIdx];
            int bvIdx = acc["bufferView"].Value<int>();
            int count = acc["count"].Value<int>();
            int compType = acc["componentType"].Value<int>();
            int accOffset = acc["byteOffset"]?.Value<int>() ?? 0;

            var bv = bufferViews[bvIdx];
            int bvOffset = bv["byteOffset"]?.Value<int>() ?? 0;
            int start = bvOffset + accOffset;

            var indices = new int[count];
            for (int i = 0; i < count; i++)
            {
                indices[i] = compType switch
                {
                    5121 => bin[start + i],
                    5123 => BitConverter.ToUInt16(bin, start + i * 2),
                    _ => BitConverter.ToInt32(bin, start + i * 4)
                };
            }

            // Flip triangle winding due to X-axis inversion from glTF -> Unity
            for (int i = 0; i + 2 < indices.Length; i += 3)
            {
                (indices[i + 1], indices[i + 2]) = (indices[i + 2], indices[i + 1]);
            }
            return indices;
        }

        private static int[] BuildSequentialIndices(int vertexCount)
        {
            var idx = new int[vertexCount];
            for (int i = 0; i < vertexCount; i++) idx[i] = i;
            return idx;
        }

        private class HoloPulseAnimator : MonoBehaviour
        {
            private void Update()
            {
                transform.Rotate(0f, 38f * Time.deltaTime, 0f, Space.World);
            }
        }
    }
}
