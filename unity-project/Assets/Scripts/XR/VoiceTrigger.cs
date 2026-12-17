using System;
using System.Collections.Generic;
using System.IO;
using TMPro;
using UnityEngine;
using UnityEngine.Events;
using UnityEngine.InputSystem;
using UnityEngine.UI;
using UnityEngine.XR;
using VoiceSceneBuilder.Core;
using VoiceSceneBuilder.Network;

namespace VoiceSceneBuilder.XR
{
    public class VoiceTrigger : MonoBehaviour
    {
        [Header("Scene References")]
        [SerializeField] private SpatialPointer spatialPointer;
        [SerializeField] private WristStatusHUD wristHud;
        [SerializeField] private BackendClient backendClient;
        [SerializeField] private SceneCommandExecutor executor;
        [SerializeField] private CommandDispatcher dispatcher;

        [Header("Desktop Test UI (TextMeshPro)")]
        [SerializeField] private TMP_InputField promptInputField;
        [SerializeField] private TMP_Text desktopStatusText;
        [SerializeField] private TMP_Text backendStatusText;
        [SerializeField] private Image backendStatusDot;
        [SerializeField] private TMP_Text selectedTargetText;

        [Header("PC Microphone (Editor / Desktop Testing)")]
        [SerializeField] private bool usePcMicrophone = true;
        [SerializeField] private int sampleRate = 16000;
        [SerializeField] private int maxRecordSeconds = 15;

        [Header("XR Voice SDK Hooks (Optional)")]
        [Tooltip("Bind to Meta Voice SDK Activate() when com.meta.xr.sdk.voice is installed.")]
        [SerializeField] private UnityEvent onStartListening;
        [Tooltip("Bind to Meta Voice SDK Deactivate() when com.meta.xr.sdk.voice is installed.")]
        [SerializeField] private UnityEvent onStopListening;

        [Header("Editor Keyboard Testing")]
        [SerializeField] private string editorTestTranscript = "spawn a modern chair here and color it blue";

        private InputAction _pushToTalkAction;
        private bool _isListening;
        private AudioClip _micClip;
        private string _micDevice;

        private static readonly Color ReadyGreen = new Color(0.13f, 0.77f, 0.37f, 1f);
        private static readonly Color WarnAmber = new Color(0.96f, 0.62f, 0.04f, 1f);
        private static readonly Color ErrorRed = new Color(0.94f, 0.27f, 0.27f, 1f);
        private static readonly Color AccentCyan = new Color(0.22f, 0.74f, 0.97f, 1f);

        private void Awake()
        {
            _pushToTalkAction = new InputAction("PushToTalk", InputActionType.Button);
            _pushToTalkAction.AddBinding("<XRController>{RightHand}/triggerPressed");
            _pushToTalkAction.AddBinding("<XRController>{RightHand}/primaryButton");
            _pushToTalkAction.AddBinding("<Keyboard>/space");
            _pushToTalkAction.started += _ => BeginListening();
            _pushToTalkAction.canceled += _ => EndListening();
        }

        private void Start()
        {
            // Hide 3D VR wrist HUD when testing on Desktop so it doesn't float in front of the scene.
            if (wristHud != null && !XRSettings.isDeviceActive)
            {
                wristHud.gameObject.SetActive(false);
            }

            RefreshBackendStatus();
        }

        private void OnEnable()
        {
            _pushToTalkAction?.Enable();
        }

        private void OnDisable()
        {
            _pushToTalkAction?.Disable();
        }

        private void OnDestroy()
        {
            _pushToTalkAction?.Dispose();
        }

        private void Update()
        {
            if (selectedTargetText != null && spatialPointer != null)
            {
                string id = spatialPointer.SelectedObjectId;
                Vector3 pt = spatialPointer.CurrentHitPoint;
                selectedTargetText.text = string.IsNullOrEmpty(id)
                    ? $"Aim: ({pt.x:F1}, {pt.y:F1}, {pt.z:F1})  |  Target: Floor"
                    : $"Aim: ({pt.x:F1}, {pt.y:F1}, {pt.z:F1})  |  Target: <color=#4ADE80>{id}</color>";
            }

#if UNITY_EDITOR
            if (promptInputField != null && promptInputField.isFocused) return;

            var kb = Keyboard.current;
            if (kb == null) return;

            if (kb.tKey.wasPressedThisFrame)
            {
                SubmitTranscript(editorTestTranscript);
            }
            else if (kb.digit1Key.wasPressedThisFrame)
            {
                QuickSpawn("table_wood");
            }
            else if (kb.digit2Key.wasPressedThisFrame)
            {
                QuickSpawn("lamp_floor");
            }
            else if (kb.digit3Key.wasPressedThisFrame)
            {
                QuickSpawn("chair_modern");
            }
            else if (kb.digit4Key.wasPressedThisFrame)
            {
                UndoLast();
            }
#endif
        }

        public void RefreshBackendStatus()
        {
            if (backendClient == null) return;

            if (backendStatusText != null) backendStatusText.text = "Backend: Checking...";
            if (backendStatusDot != null) backendStatusDot.color = WarnAmber;

            backendClient.CheckHealth((reachable, geminiConfigured, model) =>
            {
                if (!reachable)
                {
                    if (backendStatusText != null) backendStatusText.text = "Backend: Offline (start uvicorn on :8000)";
                    if (backendStatusDot != null) backendStatusDot.color = ErrorRed;
                }
                else if (!geminiConfigured)
                {
                    if (backendStatusText != null) backendStatusText.text = "Backend: Ready (Local Mode — add GEMINI_API_KEY for AI)";
                    if (backendStatusDot != null) backendStatusDot.color = AccentCyan;
                }
                else
                {
                    if (backendStatusText != null) backendStatusText.text = $"Backend: Ready ({model})";
                    if (backendStatusDot != null) backendStatusDot.color = ReadyGreen;
                }
            });
        }

        public void SubmitFromInputField()
        {
            if (promptInputField == null) return;
            string text = promptInputField.text;
            if (string.IsNullOrWhiteSpace(text)) return;
            promptInputField.text = string.Empty;
            SubmitTranscript(text);
        }

        public void QuickSpawn(string assetId)
        {
            if (executor == null) return;
            Vector3 hitPoint = spatialPointer != null ? spatialPointer.CurrentHitPoint : new Vector3(0f, 0f, 1.5f);
            string id = executor.SpawnObject(assetId, hitPoint);
            if (!string.IsNullOrEmpty(id))
            {
                SetStatus($"Spawned {id} (offline quick test)", ReadyGreen);
            }
        }

        public void UndoLast()
        {
            if (executor != null && executor.UndoLastAction())
            {
                SetStatus("Undid last action", AccentCyan);
            }
            else
            {
                SetStatus("Nothing to undo", WarnAmber);
            }
        }

        public void BeginListening()
        {
            if (_isListening) return;
            if (promptInputField != null && promptInputField.isFocused) return;

            _isListening = true;
            wristHud?.SetListening();
            SetStatus("Listening... speak now, then release Space", AccentCyan);
            onStartListening?.Invoke();

            if (usePcMicrophone && onStartListening.GetPersistentEventCount() == 0 && Microphone.devices.Length > 0)
            {
                _micDevice = Microphone.devices[0];
                _micClip = Microphone.Start(_micDevice, false, maxRecordSeconds, sampleRate);
            }
        }

        public void EndListening()
        {
            if (!_isListening) return;
            _isListening = false;
            onStopListening?.Invoke();

            if (_micClip != null)
            {
                int sampleCount = Microphone.GetPosition(_micDevice);
                Microphone.End(_micDevice);

                if (sampleCount > sampleRate / 5)
                {
                    byte[] wavBytes = EncodeClipToWav(_micClip, sampleCount);
                    Destroy(_micClip);
                    _micClip = null;
                    SubmitAudio(wavBytes);
                    return;
                }

                Destroy(_micClip);
                _micClip = null;
                SetStatus("Hold Space a bit longer while speaking (or type below).", WarnAmber);
                return;
            }

#if UNITY_EDITOR
            if (onStartListening.GetPersistentEventCount() == 0 && !string.IsNullOrWhiteSpace(editorTestTranscript))
            {
                SubmitTranscript(editorTestTranscript);
            }
#endif
        }

        public void SubmitAudio(byte[] wavBytes)
        {
            if (backendClient == null || dispatcher == null)
            {
                SetStatus("Missing BackendClient or CommandDispatcher.", ErrorRed);
                return;
            }

            Vector3 hitPoint = spatialPointer != null ? spatialPointer.CurrentHitPoint : new Vector3(0f, 0f, 1.5f);
            string selectedId = spatialPointer != null ? spatialPointer.SelectedObjectId : string.Empty;
            List<string> assets = executor != null && executor.Registry != null
                ? executor.Registry.GetAvailableAssetIds()
                : new List<string>();

            wristHud?.SetThinking("Processing voice audio...");
            SetStatus("Transcribing & generating 3D commands...", WarnAmber);

            backendClient.ParseAudioCommand(
                wavBytes,
                hitPoint,
                selectedId,
                assets,
                (transcript, commandsJson) =>
                {
                    if (string.IsNullOrWhiteSpace(transcript))
                    {
                        wristHud?.SetError("Could not hear speech.");
                        SetStatus("Could not hear speech — try speaking closer to mic.", WarnAmber);
                        return;
                    }
                    dispatcher.DispatchJson(commandsJson, hitPoint, selectedId);
                    wristHud?.SetDone(transcript);
                    SetStatus($"Done: \"{transcript}\"", ReadyGreen);
                    RefreshBackendStatus();
                },
                error =>
                {
                    Debug.LogWarning($"[VoiceTrigger] Audio request failed: {error}");
                    wristHud?.SetError(error);
                    SetStatus($"Backend error: {error}", ErrorRed);
                    RefreshBackendStatus();
                });
        }

        /// <summary>
        /// Entry point for both Quest 3 Voice SDK transcription callbacks and Editor text/keyboard tests.
        /// </summary>
        public void SubmitTranscript(string transcript)
        {
            if (string.IsNullOrWhiteSpace(transcript))
            {
                wristHud?.SetIdle();
                SetStatus("Ready — Hold [Space] to speak or type a command below.", Color.white);
                return;
            }

            if (backendClient == null || dispatcher == null)
            {
                SetStatus("Missing BackendClient or CommandDispatcher.", ErrorRed);
                return;
            }

            Vector3 hitPoint = spatialPointer != null ? spatialPointer.CurrentHitPoint : new Vector3(0f, 0f, 1.5f);
            string selectedId = spatialPointer != null ? spatialPointer.SelectedObjectId : string.Empty;
            List<string> assets = executor != null && executor.Registry != null
                ? executor.Registry.GetAvailableAssetIds()
                : new List<string>();

            wristHud?.SetThinking(transcript);
            SetStatus($"Thinking: \"{transcript}\"", WarnAmber);

            backendClient.ParseCommand(
                transcript,
                hitPoint,
                selectedId,
                assets,
                jsonResponse =>
                {
                    dispatcher.DispatchJson(jsonResponse, hitPoint, selectedId);
                    wristHud?.SetDone(transcript);
                    SetStatus($"Done: \"{transcript}\"", ReadyGreen);
                    RefreshBackendStatus();
                },
                error =>
                {
                    Debug.LogWarning($"[VoiceTrigger] Backend request failed: {error}");
                    wristHud?.SetError(error);
                    SetStatus($"Backend error: {error}", ErrorRed);
                    RefreshBackendStatus();
                });
        }

        private void SetStatus(string text, Color color)
        {
            if (desktopStatusText != null)
            {
                desktopStatusText.text = text;
                desktopStatusText.color = color;
            }
        }

        private static byte[] EncodeClipToWav(AudioClip clip, int sampleCount)
        {
            int channels = clip.channels;
            int totalSamples = Mathf.Min(sampleCount * channels, clip.samples * channels);
            float[] floatData = new float[totalSamples];
            clip.GetData(floatData, 0);

            using var stream = new MemoryStream(44 + totalSamples * 2);
            using var writer = new BinaryWriter(stream);

            int byteRate = clip.frequency * channels * 2;
            writer.Write(System.Text.Encoding.ASCII.GetBytes("RIFF"));
            writer.Write(36 + totalSamples * 2);
            writer.Write(System.Text.Encoding.ASCII.GetBytes("WAVE"));
            writer.Write(System.Text.Encoding.ASCII.GetBytes("fmt "));
            writer.Write(16);
            writer.Write((short)1);
            writer.Write((short)channels);
            writer.Write(clip.frequency);
            writer.Write(byteRate);
            writer.Write((short)(channels * 2));
            writer.Write((short)16);
            writer.Write(System.Text.Encoding.ASCII.GetBytes("data"));
            writer.Write(totalSamples * 2);

            for (int i = 0; i < totalSamples; i++)
            {
                short pcm = (short)Mathf.Clamp(floatData[i] * short.MaxValue, short.MinValue, short.MaxValue);
                writer.Write(pcm);
            }

            return stream.ToArray();
        }
    }
}
