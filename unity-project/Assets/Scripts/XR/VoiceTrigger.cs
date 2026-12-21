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
        [SerializeField] private SpatialCommandUI spatialUI;
        [SerializeField] private BackendClient backendClient;
        [SerializeField] private SceneCommandExecutor executor;
        [SerializeField] private CommandDispatcher dispatcher;

        public void Configure(
            SpatialPointer pointer,
            WristStatusHUD wrist,
            SpatialCommandUI ui,
            BackendClient client,
            SceneCommandExecutor commandExecutor,
            CommandDispatcher commandDispatcher)
        {
            spatialPointer = pointer;
            wristHud = wrist;
            spatialUI = ui;
            backendClient = client;
            executor = commandExecutor;
            dispatcher = commandDispatcher;
        }

        [Header("Desktop Test UI (TextMeshPro)")]
        [SerializeField] private TMP_InputField promptInputField;
        [SerializeField] private TMP_Text desktopStatusText;
        [SerializeField] private TMP_Text backendStatusText;
        [SerializeField] private Image backendStatusDot;
        [SerializeField] private TMP_Text selectedTargetText;
        [SerializeField] private TMP_Text micLabelText;
        [SerializeField] private Image micLevelFill;

        [Header("PC Microphone (Editor / Desktop Testing)")]
        [SerializeField] private bool usePcMicrophone = true;
        [SerializeField] private int preferredSampleRate = 44100;
        [SerializeField] private int maxRecordSeconds = 20;

        [Header("XR Voice SDK Hooks (Optional)")]
        [Tooltip("Bind to Meta Voice SDK Activate() when com.meta.xr.sdk.voice is installed.")]
        [SerializeField] private UnityEvent onStartListening;
        [Tooltip("Bind to Meta Voice SDK Deactivate() when com.meta.xr.sdk.voice is installed.")]
        [SerializeField] private UnityEvent onStopListening;

        [Header("Editor Keyboard Testing")]
        [SerializeField] private string editorTestTranscript = "spawn a red car and a pine tree";

        private InputAction _pushToTalkAction;
        private bool _isListening;
        private AudioClip _micClip;
        private string _activeMicDevice;
        private int _micDeviceIndex = -1; // -1 = OS Default (null)
        private int _captureSampleRate = 44100;
        private float[] _meterWindow = new float[256];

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
            if (wristHud != null && !XRSettings.isDeviceActive)
            {
                wristHud.gameObject.SetActive(false);
            }

            UpdateMicLabel();
            UpdateMicMeter(0f);
            RefreshBackendStatus();
            spatialUI?.SetStateIdle();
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
            if (_isListening && _micClip != null)
            {
                float rms = SampleCurrentMicRms();
                UpdateMicMeter(rms);
                spatialUI?.SetMicLevel(rms);
            }

            if (selectedTargetText != null && spatialPointer != null)
            {
                string id = spatialPointer.SelectedObjectId;
                Vector3 pt = spatialPointer.CurrentHitPoint;
                selectedTargetText.text = string.IsNullOrEmpty(id)
                    ? $"Aim: ({pt.x:F1}, {pt.y:F1}, {pt.z:F1})  |  Target: Floor"
                    : $"Aim: ({pt.x:F1}, {pt.y:F1}, {pt.z:F1})  |  Target: <color=#4ADE80>{id}</color>";
            }

#if UNITY_EDITOR
            if (IsAnyInputFocused()) return;

            var kb = Keyboard.current;
            if (kb == null) return;

            if (kb.tKey.wasPressedThisFrame)
            {
                SubmitTranscript(editorTestTranscript);
            }
            else if (kb.digit1Key.wasPressedThisFrame)
            {
                SubmitTranscript("spawn a red sports car");
            }
            else if (kb.digit2Key.wasPressedThisFrame)
            {
                SubmitTranscript("spawn a pine tree");
            }
            else if (kb.digit3Key.wasPressedThisFrame)
            {
                SubmitTranscript("spawn a blue sofa");
            }
            else if (kb.digit4Key.wasPressedThisFrame)
            {
                UndoLast();
            }
#endif
        }

        public void CycleMicrophone()
        {
            string[] devices = Microphone.devices;
            if (devices == null || devices.Length == 0)
            {
                _micDeviceIndex = -1;
            }
            else
            {
                _micDeviceIndex++;
                if (_micDeviceIndex >= devices.Length) _micDeviceIndex = -1;
            }
            UpdateMicLabel();
        }

        public void RefreshBackendStatus()
        {
            if (backendClient == null) return;

            if (backendStatusText != null) backendStatusText.text = "Backend: Checking...";
            if (backendStatusDot != null) backendStatusDot.color = WarnAmber;

            backendClient.CheckHealth((reachable, geminiConfigured, model, mock3d, provider3d) =>
            {
                spatialUI?.SetBackendStatus(reachable, geminiConfigured, model, mock3d, provider3d);

                if (!reachable)
                {
                    if (backendStatusText != null) backendStatusText.text = "Backend: Offline (start uvicorn on :8000)";
                    if (backendStatusDot != null) backendStatusDot.color = ErrorRed;
                }
                else if (provider3d == "meshy" || provider3d == "tripo")
                {
                    if (backendStatusText != null) backendStatusText.text = $"AI: {provider3d.ToUpperInvariant()} Cloud 3D";
                    if (backendStatusDot != null) backendStatusDot.color = ReadyGreen;
                }
                else if (geminiConfigured || provider3d == "gemini_3d")
                {
                    if (backendStatusText != null) backendStatusText.text = $"AI: Gemini 3D ({model})";
                    if (backendStatusDot != null) backendStatusDot.color = ReadyGreen;
                }
                else
                {
                    if (backendStatusText != null) backendStatusText.text = "AI: Smart 3D Composer";
                    if (backendStatusDot != null) backendStatusDot.color = AccentCyan;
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

        public void QuickSpawn(string promptOrAsset)
        {
            SubmitTranscript(promptOrAsset);
        }

        public void UndoLast()
        {
            if (executor != null && executor.UndoLastAction())
            {
                spatialUI?.SetStateDone("Undid last action.");
                SetStatus("Undid last action", AccentCyan);
            }
            else
            {
                spatialUI?.SetStateError("Nothing to undo.");
                SetStatus("Nothing to undo", WarnAmber);
            }
        }

        public void BeginListening()
        {
            if (_isListening) return;
            if (IsAnyInputFocused()) return;

            _isListening = true;
            wristHud?.SetListening();
            spatialUI?.SetStateListening();
            onStartListening?.Invoke();

            if (usePcMicrophone && onStartListening.GetPersistentEventCount() == 0 && Microphone.devices.Length > 0)
            {
                _activeMicDevice = GetSelectedMicDeviceName();
                Microphone.GetDeviceCaps(_activeMicDevice, out int minFreq, out int maxFreq);
                _captureSampleRate = maxFreq > 0
                    ? Mathf.Clamp(preferredSampleRate, minFreq, maxFreq)
                    : preferredSampleRate;

                _micClip = Microphone.Start(_activeMicDevice, false, maxRecordSeconds, _captureSampleRate);
                string listenMsg = $"Listening on {GetSelectedMicDisplayName()}... release when done";
                spatialUI?.SetStateListening(listenMsg);
                SetStatus(listenMsg, AccentCyan);
            }
            else
            {
                SetStatus("Listening...", AccentCyan);
            }
        }

        public void EndListening()
        {
            if (!_isListening) return;
            _isListening = false;
            UpdateMicMeter(0f);
            spatialUI?.SetMicLevel(0f);
            onStopListening?.Invoke();

            if (_micClip != null)
            {
                int sampleCount = Microphone.GetPosition(_activeMicDevice);
                Microphone.End(_activeMicDevice);

                if (sampleCount <= _captureSampleRate / 4)
                {
                    Destroy(_micClip);
                    _micClip = null;
                    const string shortMsg = "Hold Space longer while speaking (at least 0.5s), or type below.";
                    spatialUI?.SetStateError(shortMsg);
                    SetStatus(shortMsg, WarnAmber);
                    return;
                }

                byte[] wavBytes = EncodeClipToWav(_micClip, sampleCount, out float peakAmplitude);
                Destroy(_micClip);
                _micClip = null;

                if (peakAmplitude < 0.004f)
                {
                    string silenceMsg = $"Mic '{GetSelectedMicDisplayName()}' heard silence — click Mic to switch device.";
                    spatialUI?.SetStateError(silenceMsg);
                    SetStatus(silenceMsg, WarnAmber);
                    return;
                }

                SubmitAudio(wavBytes);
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

            wristHud?.SetThinking("Transcribing voice...");
            spatialUI?.SetStateThinking("Transcribing voice...");
            SetStatus("Transcribing voice & parsing 3D command...", WarnAmber);

            backendClient.ParseAudioCommand(
                wavBytes,
                hitPoint,
                selectedId,
                assets,
                (transcript, commandsJson) =>
                {
                    if (string.IsNullOrWhiteSpace(transcript))
                    {
                        wristHud?.SetError("Could not understand speech.");
                        spatialUI?.SetStateError("Could not recognize speech — speak clearly or switch Mic.");
                        SetStatus("Could not recognize speech — speak clearly or switch Mic.", WarnAmber);
                        return;
                    }

                    ExecuteDispatchedCommands(transcript, commandsJson, hitPoint, selectedId);
                },
                error =>
                {
                    Debug.LogWarning($"[VoiceTrigger] Audio request failed: {error}");
                    wristHud?.SetError(error);
                    spatialUI?.SetStateError(error);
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
                spatialUI?.SetStateIdle();
                SetStatus("Ready — Hold [Space] to speak or type any 3D object/scenario below.", Color.white);
                return;
            }

            if (backendClient == null || dispatcher == null)
            {
                spatialUI?.SetStateError("Missing BackendClient or CommandDispatcher.");
                SetStatus("Missing BackendClient or CommandDispatcher.", ErrorRed);
                return;
            }

            Vector3 hitPoint = spatialPointer != null ? spatialPointer.CurrentHitPoint : new Vector3(0f, 0f, 1.5f);
            string selectedId = spatialPointer != null ? spatialPointer.SelectedObjectId : string.Empty;
            List<string> assets = executor != null && executor.Registry != null
                ? executor.Registry.GetAvailableAssetIds()
                : new List<string>();

            wristHud?.SetThinking(transcript);
            spatialUI?.SetStateThinking(transcript);
            SetStatus($"Thinking: \"{transcript}\"...", WarnAmber);

            backendClient.ParseCommand(
                transcript,
                hitPoint,
                selectedId,
                assets,
                jsonResponse => ExecuteDispatchedCommands(transcript, jsonResponse, hitPoint, selectedId),
                error =>
                {
                    Debug.LogWarning($"[VoiceTrigger] Backend request failed: {error}");
                    wristHud?.SetError(error);
                    spatialUI?.SetStateError(error);
                    SetStatus($"Backend error: {error}", ErrorRed);
                    RefreshBackendStatus();
                });
        }

        private void ExecuteDispatchedCommands(string transcript, string commandsJson, Vector3 hitPoint, string selectedId)
        {
            bool generationStarted = false;
            var outcomes = dispatcher.DispatchJson(
                commandsJson,
                hitPoint,
                selectedId,
                onGenerationProgress: (prompt, pct) =>
                {
                    wristHud?.SetGenerating(prompt, pct);
                    spatialUI?.SetStateGenerating(prompt, pct);
                    SetStatus($"Generating 3D \"{prompt}\"... {pct}%", AccentCyan);
                },
                onGenerationDone: spawnedId =>
                {
                    wristHud?.SetDone(spawnedId);
                    spatialUI?.SetStateDone($"Spawned: {spawnedId}");
                    spatialUI?.RefreshLibrary();
                    SetStatus($"Done: spawned {spawnedId}", ReadyGreen);
                    RefreshBackendStatus();
                },
                onGenerationError: err =>
                {
                    Debug.LogWarning($"[VoiceTrigger] 3D generation failed: {err}");
                    wristHud?.SetError(err);
                    spatialUI?.SetStateError(err);
                    SetStatus($"3D generation error: {err}", ErrorRed);
                    RefreshBackendStatus();
                });

            for (int i = 0; i < outcomes.Count; i++)
            {
                if (outcomes[i].StartsWith("generate_and_spawn_object:started(", StringComparison.Ordinal))
                {
                    generationStarted = true;
                    break;
                }
            }

            if (generationStarted)
            {
                return;
            }

            if (outcomes.Count > 0)
            {
                wristHud?.SetDone(transcript);
                spatialUI?.SetStateDone($"\"{transcript}\" -> {outcomes.Count} action(s)");
                SetStatus($"Heard: \"{transcript}\" -> {outcomes.Count} action(s)", ReadyGreen);
            }
            else
            {
                wristHud?.SetError("No matching 3D action.");
                spatialUI?.SetStateError($"No matching action for \"{transcript}\"");
                SetStatus($"No matching action for \"{transcript}\"", WarnAmber);
            }

            RefreshBackendStatus();
        }

        private bool IsAnyInputFocused()
        {
            return (promptInputField != null && promptInputField.isFocused)
                || (spatialUI != null && spatialUI.IsInputFocused);
        }

        private string GetSelectedMicDeviceName()
        {
            string[] devices = Microphone.devices;
            if (devices == null || _micDeviceIndex < 0 || _micDeviceIndex >= devices.Length)
            {
                return null; // OS Default recording device
            }
            return devices[_micDeviceIndex];
        }

        private string GetSelectedMicDisplayName()
        {
            string[] devices = Microphone.devices;
            if (devices == null || devices.Length == 0) return "None";
            if (_micDeviceIndex < 0 || _micDeviceIndex >= devices.Length)
            {
                return $"Default ({devices[0]})";
            }
            return devices[_micDeviceIndex];
        }

        private void UpdateMicLabel()
        {
            string name = GetSelectedMicDisplayName();
            if (name.Length > 20) name = name.Substring(0, 17) + "...";
            string formatted = $"Mic: {name}";
            spatialUI?.SetMicInfo(formatted);
            if (micLabelText != null)
            {
                micLabelText.text = formatted;
            }
        }

        private float SampleCurrentMicRms()
        {
            int pos = Microphone.GetPosition(_activeMicDevice);
            int offset = pos - _meterWindow.Length;
            if (offset < 0) return 0f;
            _micClip.GetData(_meterWindow, offset);
            float sum = 0f;
            for (int i = 0; i < _meterWindow.Length; i++)
            {
                sum += _meterWindow[i] * _meterWindow[i];
            }
            return Mathf.Clamp01(Mathf.Sqrt(sum / _meterWindow.Length) * 6f);
        }

        private void UpdateMicMeter(float level01)
        {
            if (micLevelFill != null)
            {
                micLevelFill.rectTransform.localScale = new Vector3(Mathf.Clamp01(level01), 1f, 1f);
            }
        }

        private void SetStatus(string text, Color color)
        {
            if (desktopStatusText != null)
            {
                desktopStatusText.text = text;
                desktopStatusText.color = color;
            }
        }

        private static byte[] EncodeClipToWav(AudioClip clip, int sampleCount, out float peakAmplitude)
        {
            int channels = clip.channels;
            int frames = Mathf.Min(sampleCount, clip.samples);
            float[] interleaved = new float[frames * channels];
            clip.GetData(interleaved, 0);

            // Downmix to mono 16kHz if captured at 44.1kHz/48kHz for fast, crisp speech recognition
            int targetRate = clip.frequency > 24000 ? 16000 : clip.frequency;
            float step = (float)clip.frequency / targetRate;
            int outSamples = Mathf.Max(1, Mathf.FloorToInt(frames / step));

            peakAmplitude = 0f;
            float[] mono = new float[outSamples];
            for (int i = 0; i < outSamples; i++)
            {
                int srcFrame = Mathf.Min(frames - 1, Mathf.FloorToInt(i * step));
                float sum = 0f;
                for (int c = 0; c < channels; c++)
                {
                    sum += interleaved[srcFrame * channels + c];
                }
                float val = sum / channels;
                float abs = Mathf.Abs(val);
                if (abs > peakAmplitude) peakAmplitude = abs;
                mono[i] = val;
            }

            using var stream = new MemoryStream(44 + outSamples * 2);
            using var writer = new BinaryWriter(stream);

            int byteRate = targetRate * 2;
            writer.Write(System.Text.Encoding.ASCII.GetBytes("RIFF"));
            writer.Write(36 + outSamples * 2);
            writer.Write(System.Text.Encoding.ASCII.GetBytes("WAVE"));
            writer.Write(System.Text.Encoding.ASCII.GetBytes("fmt "));
            writer.Write(16);
            writer.Write((short)1);
            writer.Write((short)1);
            writer.Write(targetRate);
            writer.Write(byteRate);
            writer.Write((short)2);
            writer.Write((short)16);
            writer.Write(System.Text.Encoding.ASCII.GetBytes("data"));
            writer.Write(outSamples * 2);

            for (int i = 0; i < outSamples; i++)
            {
                short pcm = (short)Mathf.Clamp(mono[i] * short.MaxValue, short.MinValue, short.MaxValue);
                writer.Write(pcm);
            }

            return stream.ToArray();
        }
    }
}
