using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;
using UnityEngine.Events;
using UnityEngine.InputSystem;
using UnityEngine.UI;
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

        [Header("Desktop Test UI (Optional)")]
        [SerializeField] private InputField promptInputField;
        [SerializeField] private Text desktopStatusText;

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

        private void Awake()
        {
            _pushToTalkAction = new InputAction("PushToTalk", InputActionType.Button);
            _pushToTalkAction.AddBinding("<XRController>{RightHand}/triggerPressed");
            _pushToTalkAction.AddBinding("<XRController>{RightHand}/primaryButton");
            _pushToTalkAction.AddBinding("<Keyboard>/space");
            _pushToTalkAction.started += _ => BeginListening();
            _pushToTalkAction.canceled += _ => EndListening();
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
                SubmitTranscript("spawn a wooden table here");
            }
            else if (kb.digit2Key.wasPressedThisFrame)
            {
                SubmitTranscript("spawn a floor lamp here");
            }
            else if (kb.digit3Key.wasPressedThisFrame)
            {
                SubmitTranscript("scale this object to 1.5 and make it red");
            }
            else if (kb.digit4Key.wasPressedThisFrame)
            {
                SubmitTranscript("undo the last action");
            }
#endif
        }

        public void SubmitFromInputField()
        {
            if (promptInputField == null) return;
            string text = promptInputField.text;
            if (string.IsNullOrWhiteSpace(text)) return;
            promptInputField.text = string.Empty;
            SubmitTranscript(text);
        }

        public void BeginListening()
        {
            if (_isListening) return;
            if (promptInputField != null && promptInputField.isFocused) return;

            _isListening = true;
            SetHudListening();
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

                if (sampleCount > sampleRate / 5) // at least 0.2s of audio
                {
                    byte[] wavBytes = EncodeClipToWav(_micClip, sampleCount);
                    Destroy(_micClip);
                    _micClip = null;
                    SubmitAudio(wavBytes);
                    return;
                }

                Destroy(_micClip);
                _micClip = null;
            }

#if UNITY_EDITOR
            // Fallback when no mic is available or tap was too short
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
                SetHudError("Missing BackendClient or CommandDispatcher.");
                return;
            }

            Vector3 hitPoint = spatialPointer != null ? spatialPointer.CurrentHitPoint : new Vector3(0f, 0f, 1.5f);
            string selectedId = spatialPointer != null ? spatialPointer.SelectedObjectId : string.Empty;
            List<string> assets = executor != null && executor.Registry != null
                ? executor.Registry.GetAvailableAssetIds()
                : new List<string>();

            SetHudThinking("Processing voice audio...");

            backendClient.ParseAudioCommand(
                wavBytes,
                hitPoint,
                selectedId,
                assets,
                (transcript, commandsJson) =>
                {
                    if (string.IsNullOrWhiteSpace(transcript))
                    {
                        SetHudError("Could not hear speech.");
                        return;
                    }
                    dispatcher.DispatchJson(commandsJson, hitPoint, selectedId);
                    SetHudDone(transcript);
                },
                error =>
                {
                    Debug.LogWarning($"[VoiceTrigger] Audio request failed: {error}");
                    SetHudError(error);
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
                if (desktopStatusText != null) desktopStatusText.text = "Ready";
                return;
            }

            if (backendClient == null || dispatcher == null)
            {
                SetHudError("Missing BackendClient or CommandDispatcher.");
                return;
            }

            Vector3 hitPoint = spatialPointer != null ? spatialPointer.CurrentHitPoint : new Vector3(0f, 0f, 1.5f);
            string selectedId = spatialPointer != null ? spatialPointer.SelectedObjectId : string.Empty;
            List<string> assets = executor != null && executor.Registry != null
                ? executor.Registry.GetAvailableAssetIds()
                : new List<string>();

            SetHudThinking(transcript);

            backendClient.ParseCommand(
                transcript,
                hitPoint,
                selectedId,
                assets,
                jsonResponse =>
                {
                    dispatcher.DispatchJson(jsonResponse, hitPoint, selectedId);
                    SetHudDone(transcript);
                },
                error =>
                {
                    Debug.LogWarning($"[VoiceTrigger] Backend request failed: {error}");
                    SetHudError(error);
                });
        }

        private void SetHudListening()
        {
            wristHud?.SetListening();
            if (desktopStatusText != null) desktopStatusText.text = "Listening... (release Space to send)";
        }

        private void SetHudThinking(string transcript)
        {
            wristHud?.SetThinking(transcript);
            if (desktopStatusText != null) desktopStatusText.text = $"Thinking: \"{transcript}\"";
        }

        private void SetHudDone(string transcript)
        {
            wristHud?.SetDone(transcript);
            if (desktopStatusText != null) desktopStatusText.text = $"Done: \"{transcript}\"";
        }

        private void SetHudError(string message)
        {
            wristHud?.SetError(message);
            if (desktopStatusText != null) desktopStatusText.text = $"Error: {message}";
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
