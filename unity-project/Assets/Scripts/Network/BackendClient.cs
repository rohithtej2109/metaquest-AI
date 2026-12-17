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
    public class BackendClient : MonoBehaviour
    {
        [SerializeField] private string endpointUrl = "http://127.0.0.1:8000/parse-command";
        [SerializeField] private string audioEndpointUrl = "http://127.0.0.1:8000/parse-audio";
        [SerializeField] private string healthEndpointUrl = "http://127.0.0.1:8000/health";
        [SerializeField] private int timeoutSeconds = 25;

        public void CheckHealth(Action<bool, bool, string> onResult)
        {
            StartCoroutine(CheckHealthCoroutine(onResult));
        }

        private IEnumerator CheckHealthCoroutine(Action<bool, bool, string> onResult)
        {
            using var req = UnityWebRequest.Get(healthEndpointUrl);
            req.timeout = 3;
            yield return req.SendWebRequest();

            if (req.result == UnityWebRequest.Result.Success)
            {
                try
                {
                    var obj = JObject.Parse(req.downloadHandler.text);
                    bool geminiConfigured = obj["gemini_configured"]?.Value<bool>() ?? false;
                    string model = obj["model"]?.ToString() ?? string.Empty;
                    onResult?.Invoke(true, geminiConfigured, model);
                }
                catch
                {
                    onResult?.Invoke(true, false, string.Empty);
                }
            }
            else
            {
                onResult?.Invoke(false, false, string.Empty);
            }
        }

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

            StartCoroutine(PostJsonCoroutine(endpointUrl, JsonConvert.SerializeObject(payload), onSuccess, onError));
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
                audioEndpointUrl,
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

        private IEnumerator PostJsonCoroutine(
            string url,
            string jsonBody,
            Action<string> onSuccess,
            Action<string> onError)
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
