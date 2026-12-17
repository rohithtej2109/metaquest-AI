using System;
using System.Collections;
using System.Collections.Generic;
using System.Text;
using Newtonsoft.Json;
using UnityEngine;
using UnityEngine.Networking;

namespace VoiceSceneBuilder.Network
{
    public class BackendClient : MonoBehaviour
    {
        [SerializeField] private string endpointUrl = "http://127.0.0.1:8000/parse-command";
        [SerializeField] private int timeoutSeconds = 20;

        [Serializable]
        private class ParseCommandPayload
        {
            public string transcript;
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
            StartCoroutine(PostCommandCoroutine(transcript, hitPoint, selectedObjectId, availableAssets, onSuccess, onError));
        }

        private IEnumerator PostCommandCoroutine(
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

            string jsonBody = JsonConvert.SerializeObject(payload);
            byte[] rawBody = Encoding.UTF8.GetBytes(jsonBody);

            using var req = new UnityWebRequest(endpointUrl, UnityWebRequest.kHttpVerbPOST);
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
