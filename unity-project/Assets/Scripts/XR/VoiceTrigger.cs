using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Events;
using UnityEngine.InputSystem;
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

        [Header("XR Voice SDK Hooks (Optional)")]
        [Tooltip("Bind to Meta Voice SDK Activate() when com.meta.xr.sdk.voice is installed.")]
        [SerializeField] private UnityEvent onStartListening;
        [Tooltip("Bind to Meta Voice SDK Deactivate() when com.meta.xr.sdk.voice is installed.")]
        [SerializeField] private UnityEvent onStopListening;

        [Header("Editor Keyboard Testing")]
        [SerializeField] private string editorTestTranscript = "spawn a modern chair here and color it blue";

        private InputAction _pushToTalkAction;
        private bool _isListening;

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

        public void BeginListening()
        {
            if (_isListening) return;
            _isListening = true;
            wristHud?.SetListening();
            onStartListening?.Invoke();
        }

        public void EndListening()
        {
            if (!_isListening) return;
            _isListening = false;
            onStopListening?.Invoke();

#if UNITY_EDITOR
            // In Editor without Meta Voice SDK, releasing Space immediately tests the full backend pipeline.
            if (onStartListening.GetPersistentEventCount() == 0 && !string.IsNullOrWhiteSpace(editorTestTranscript))
            {
                SubmitTranscript(editorTestTranscript);
            }
#endif
        }

        /// <summary>
        /// Entry point for both Quest 3 Voice SDK transcription callbacks and Editor keyboard tests.
        /// </summary>
        public void SubmitTranscript(string transcript)
        {
            if (string.IsNullOrWhiteSpace(transcript))
            {
                wristHud?.SetIdle();
                return;
            }

            if (backendClient == null || dispatcher == null)
            {
                wristHud?.SetError("Missing BackendClient or CommandDispatcher.");
                return;
            }

            Vector3 hitPoint = spatialPointer != null ? spatialPointer.CurrentHitPoint : new Vector3(0f, 0f, 1.5f);
            string selectedId = spatialPointer != null ? spatialPointer.SelectedObjectId : string.Empty;
            List<string> assets = executor != null && executor.Registry != null
                ? executor.Registry.GetAvailableAssetIds()
                : new List<string>();

            wristHud?.SetThinking(transcript);

            backendClient.ParseCommand(
                transcript,
                hitPoint,
                selectedId,
                assets,
                jsonResponse =>
                {
                    dispatcher.DispatchJson(jsonResponse, hitPoint, selectedId);
                    wristHud?.SetDone(transcript);
                },
                error =>
                {
                    Debug.LogWarning($"[VoiceTrigger] Backend request failed: {error}");
                    wristHud?.SetError(error);
                });
        }
    }
}
