using System;
using System.Collections;
using System.Collections.Generic;
using System.Text;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using UnityEngine;
using UnityEngine.Networking;

namespace VoiceSceneBuilder.Network
{
    [Serializable]
    public class Generate3DJobStatus
    {
        public string job_id;
        public string prompt;
        public string status;
        public int progress;
        public string glb_url;
        public bool cache_hit;
        public string provider;
        public float estimated_size_meters = 1.0f;
        public string error;
    }

    [Serializable]
    public class LibraryModelItem
    {
        public string hash;
        public string prompt;
        public string provider;
        public string glb_url;
    }

    public class BackendClient : MonoBehaviour
    {
        [SerializeField] private string baseUrl = "http://127.0.0.1:8000";
        [SerializeField] private int timeoutSeconds = 25;

        [Serializable]
        private class ParseCommandPayload
        {
            public string transcript;
            public float[] hit_point;
            public string selected_object_id;
            public List<string> available_assets;
        }

        [Serializable]
        private class ParseAudioPayload
        {
            public string audio_base64;
            public string mime_type;
            public float[] hit_point;
            public string selected_object_id;
            public List<string> available_assets;
        }

        [Serializable]
        private class Generate3DPayload
        {
            public string prompt;
            public float estimated_size_meters;
        }

        public string BaseUrl => baseUrl.TrimEnd('/');

        public void SetBaseUrl(string url)
        {
            if (!string.IsNullOrWhiteSpace(url))
            {
                baseUrl = url.TrimEnd('/');
            }
        }

        public void CheckHealth(Action<bool, bool, string, bool, string> onResult)
        {
            StartCoroutine(CheckHealthCoroutine(onResult));
        }

        public void ParseCommand(
            string transcript,
            Vector3 hitPoint,
            string selectedObjectId,
            List<string> availableAssets,
            Action<string> onSuccess,
            Action<string> onError)
        {
            var payload = new ParseCommandPayload
            {
                transcript = transcript,
                hit_point = new[] { hitPoint.x, hitPoint.y, hitPoint.z },
                selected_object_id = selectedObjectId ?? string.Empty,
                available_assets = availableAssets ?? new List<string>()
            };

            StartCoroutine(PostJsonCoroutine($"{BaseUrl}/parse-command", JsonConvert.SerializeObject(payload), onSuccess, onError));
        }

        public void ParseAudioCommand(
            byte[] wavBytes,
            Vector3 hitPoint,
            string selectedObjectId,
            List<string> availableAssets,
            Action<string, string> onSuccess,
            Action<string> onError)
        {
            var payload = new ParseAudioPayload
            {
                audio_base64 = Convert.ToBase64String(wavBytes),
                mime_type = "audio/wav",
                hit_point = new[] { hitPoint.x, hitPoint.y, hitPoint.z },
                selected_object_id = selectedObjectId ?? string.Empty,
                available_assets = availableAssets ?? new List<string>()
            };

            StartCoroutine(PostJsonCoroutine(
                $"{BaseUrl}/parse-audio",
                JsonConvert.SerializeObject(payload),
                responseText =>
                {
                    var obj = JObject.Parse(responseText);
                    string transcript = obj["transcript"]?.ToString() ?? string.Empty;
                    string commandsJson = obj["commands"]?.ToString(Formatting.None) ?? "[]";
                    onSuccess?.Invoke(transcript, commandsJson);
                },
                onError));
        }

        public void StartGenerate3D(
            string prompt,
            float estimatedSizeMeters,
            Action<Generate3DJobStatus> onSuccess,
            Action<string> onError)
        {
            var payload = new Generate3DPayload
            {
                prompt = prompt,
                estimated_size_meters = Mathf.Clamp(estimatedSizeMeters, 0.1f, 20f)
            };

            StartCoroutine(PostJsonCoroutine(
                $"{BaseUrl}/generate-3d",
                JsonConvert.SerializeObject(payload),
                json => onSuccess?.Invoke(JsonConvert.DeserializeObject<Generate3DJobStatus>(json)),
                onError));
        }

        public void PollGenerate3D(
            string jobId,
            Action<Generate3DJobStatus> onSuccess,
            Action<string> onError)
        {
            StartCoroutine(GetJsonCoroutine(
                $"{BaseUrl}/generate-3d/{UnityWebRequest.EscapeURL(jobId)}",
                json => onSuccess?.Invoke(JsonConvert.DeserializeObject<Generate3DJobStatus>(json)),
                onError));
        }

        public void FetchLibrary(
            Action<List<LibraryModelItem>> onSuccess,
            Action<string> onError)
        {
            StartCoroutine(GetJsonCoroutine(
                $"{BaseUrl}/library",
                json =>
                {
                    var obj = JObject.Parse(json);
                    var items = obj["generated"]?.ToObject<List<LibraryModelItem>>() ?? new List<LibraryModelItem>();
                    onSuccess?.Invoke(items);
                },
                onError));
        }

        private IEnumerator CheckHealthCoroutine(Action<bool, bool, string, bool, string> onResult)
        {
            using var req = UnityWebRequest.Get($"{BaseUrl}/health");
            req.timeout = 3;
            yield return req.SendWebRequest();

            if (req.result == UnityWebRequest.Result.Success)
            {
                try
                {
                    var obj = JObject.Parse(req.downloadHandler.text);
                    bool geminiConfigured = obj["gemini_configured"]?.Value<bool>() ?? false;
                    string model = obj["model"]?.ToString() ?? string.Empty;
                    bool mock3d = obj["mock_3d_mode"]?.Value<bool>() ?? true;
                    string provider3d = obj["provider_3d"]?.ToString() ?? "mock";
                    onResult?.Invoke(true, geminiConfigured, model, mock3d, provider3d);
                }
                catch
                {
                    onResult?.Invoke(true, false, string.Empty, true, "mock");
                }
            }
            else
            {
                onResult?.Invoke(false, false, string.Empty, true, "offline");
            }
        }

        private IEnumerator GetJsonCoroutine(string url, Action<string> onSuccess, Action<string> onError)
        {
            using var req = UnityWebRequest.Get(url);
            req.timeout = timeoutSeconds;
            yield return req.SendWebRequest();

            if (req.result == UnityWebRequest.Result.Success)
            {
                onSuccess?.Invoke(req.downloadHandler.text);
            }
            else
            {
                string detail = string.IsNullOrEmpty(req.downloadHandler.text) ? req.error : req.downloadHandler.text;
                onError?.Invoke($"HTTP {req.responseCode}: {detail}");
            }
        }

        private IEnumerator PostJsonCoroutine(string url, string jsonBody, Action<string> onSuccess, Action<string> onError)
        {
            byte[] rawBody = Encoding.UTF8.GetBytes(jsonBody);

            using var req = new UnityWebRequest(url, UnityWebRequest.kHttpVerbPOST);
            req.uploadHandler = new UploadHandlerRaw(rawBody);
            req.downloadHandler = new DownloadHandlerBuffer();
            req.timeout = timeoutSeconds;
            req.SetRequestHeader("Content-Type", "application/json");

            yield return req.SendWebRequest();

            if (req.result == UnityWebRequest.Result.Success)
            {
                onSuccess?.Invoke(req.downloadHandler.text);
            }
            else
            {
                string detail = string.IsNullOrEmpty(req.downloadHandler.text) ? req.error : req.downloadHandler.text;
                onError?.Invoke($"HTTP {req.responseCode}: {detail}");
            }
        }
    }
}
