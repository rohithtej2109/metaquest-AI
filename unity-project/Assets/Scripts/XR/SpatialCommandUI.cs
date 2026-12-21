using System;
using System.Collections.Generic;
using TMPro;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.UI;
using UnityEngine.XR;
using VoiceSceneBuilder.Core;
using VoiceSceneBuilder.Network;

namespace VoiceSceneBuilder.XR
{
    public enum SpatialUIState
    {
        Idle,
        Listening,
        Thinking,
        Generating,
        Done,
        Error
    }

    /// <summary>
    /// Quest-safe frosted-glass spatial HUD controller (#0B101B fill, #38BDF8 accent borders).
    /// Avoids full-screen camera blur passes to preserve 72+ FPS on Meta Quest 3.
    /// </summary>
    public class SpatialCommandUI : MonoBehaviour
    {
        [Header("Core References")]
        [SerializeField] private VoiceTrigger voiceTrigger;
        [SerializeField] private BackendClient backendClient;
        [SerializeField] private SceneCommandExecutor executor;
        [SerializeField] private RuntimeModelLoader modelLoader;
        [SerializeField] private SpatialPointer spatialPointer;

        [Header("State & Progress")]
        [SerializeField] private TMP_Text stateBadgeText;
        [SerializeField] private Image stateOrbImage;
        [SerializeField] private Image headerBorderImage;
        [SerializeField] private TMP_Text statusDetailText;
        [SerializeField] private GameObject progressBarContainer;
        [SerializeField] private Image progressBarFill;
        [SerializeField] private TMP_Text backendStatusText;
        [SerializeField] private Image backendStatusDot;
        [SerializeField] private TMP_Text aimTargetText;

        [Header("Dual Input Controls")]
        [SerializeField] private TMP_InputField promptInputField;
        [SerializeField] private Button sendButton;
        [SerializeField] private Button holdToSpeakButton;
        [SerializeField] private Button micCycleButton;
        [SerializeField] private TMP_Text micLabelText;
        [SerializeField] private Image micLevelFill;

        [Header("Action Bar & Library Drawer")]
        [SerializeField] private Button undoButton;
        [SerializeField] private Button clearButton;
        [SerializeField] private Button libraryToggleButton;
        [SerializeField] private TMP_Text libraryToggleLabel;
        [SerializeField] private GameObject libraryDrawerRoot;
        [SerializeField] private Transform libraryListParent;
        [SerializeField] private TMP_Text libraryEmptyText;

        [Header("Quest 3 XR Spatial Placement")]
        [SerializeField] private bool switchToWorldSpaceInXR = true;
        [SerializeField] private float xrPanelDistanceMeters = 1.35f;
        [SerializeField] private float xrPanelScale = 0.0011f;

        // Quest-safe palette: #0B101B dark glass + #38BDF8 crisp cyan accent
        public static readonly Color GlassFill = new Color(0.043f, 0.063f, 0.106f, 0.90f);
        public static readonly Color GlassSurface = new Color(0.075f, 0.106f, 0.173f, 0.92f);
        public static readonly Color AccentCyan = new Color(0.220f, 0.741f, 0.973f, 1f);
        public static readonly Color IdleSlate = new Color(0.58f, 0.64f, 0.74f, 1f);
        public static readonly Color ThinkingAmber = new Color(0.98f, 0.75f, 0.22f, 1f);
        public static readonly Color ReadyGreen = new Color(0.20f, 0.84f, 0.56f, 1f);
        public static readonly Color ErrorRed = new Color(0.97f, 0.32f, 0.32f, 1f);

        private SpatialUIState _state = SpatialUIState.Idle;
        private Color _activeStateColor = IdleSlate;
        private float _targetProgress01;
        private float _displayedProgress01;
        public bool IsInputFocused => promptInputField != null && promptInputField.isFocused;

        private bool _libraryOpen;
        private bool _wiredListeners;
        private string _lastAimText = string.Empty;
        private float _nextAimUpdateTime;
        private readonly List<LibraryModelItem> _cachedCloudModels = new List<LibraryModelItem>();
        private TMP_FontAsset _sharedFont;

        public void Configure(
            VoiceTrigger trigger,
            BackendClient client,
            SceneCommandExecutor commandExecutor,
            RuntimeModelLoader loader,
            SpatialPointer pointer,
            TMP_Text stateBadge,
            Image stateOrb,
            Image headerBorder,
            TMP_Text statusDetail,
            GameObject progressContainer,
            Image progressFill,
            TMP_Text backendText,
            Image backendDot,
            TMP_Text aimText,
            TMP_InputField inputField,
            Button sendBtn,
            Button speakBtn,
            Button micBtn,
            TMP_Text micText,
            Image micFill,
            Button undoBtn,
            Button clearBtn,
            Button libraryBtn,
            TMP_Text libraryBtnLabel,
            GameObject drawerRoot,
            Transform listParent,
            TMP_Text emptyText)
        {
            voiceTrigger = trigger;
            backendClient = client;
            executor = commandExecutor;
            modelLoader = loader;
            spatialPointer = pointer;

            stateBadgeText = stateBadge;
            stateOrbImage = stateOrb;
            headerBorderImage = headerBorder;
            statusDetailText = statusDetail;
            progressBarContainer = progressContainer;
            progressBarFill = progressFill;
            backendStatusText = backendText;
            backendStatusDot = backendDot;
            aimTargetText = aimText;

            promptInputField = inputField;
            sendButton = sendBtn;
            holdToSpeakButton = speakBtn;
            micCycleButton = micBtn;
            micLabelText = micText;
            micLevelFill = micFill;

            undoButton = undoBtn;
            clearButton = clearBtn;
            libraryToggleButton = libraryBtn;
            libraryToggleLabel = libraryBtnLabel;
            libraryDrawerRoot = drawerRoot;
            libraryListParent = listParent;
            libraryEmptyText = emptyText;

            WireUIListeners();
            SetStateIdle();
        }

        private void Awake()
        {
            WireUIListeners();
            if (libraryDrawerRoot != null)
            {
                libraryDrawerRoot.SetActive(_libraryOpen);
            }
            SetProgressVisible(false);
        }

        private void Start()
        {
            ConfigureCanvasForActiveDevice();
            SetStateIdle();
            RefreshLibrary();
        }

        private void ConfigureCanvasForActiveDevice()
        {
            if (!switchToWorldSpaceInXR || !XRSettings.isDeviceActive) return;

            var canvas = GetComponentInChildren<Canvas>(true);
            if (canvas == null) canvas = GetComponentInParent<Canvas>();
            if (canvas == null) return;

            canvas.renderMode = RenderMode.WorldSpace;
            canvas.worldCamera = Camera.main;
            var rect = canvas.GetComponent<RectTransform>();
            if (rect != null)
            {
                rect.sizeDelta = new Vector2(1280f, 720f);
                rect.localScale = Vector3.one * xrPanelScale;
                Transform cam = Camera.main != null ? Camera.main.transform : null;
                Vector3 anchorPos = cam != null
                    ? cam.position + cam.forward * xrPanelDistanceMeters - Vector3.up * 0.12f
                    : new Vector3(0f, 1.15f, xrPanelDistanceMeters);
                rect.position = anchorPos;
                if (cam != null)
                {
                    rect.rotation = Quaternion.LookRotation(rect.position - cam.position, Vector3.up);
                }
            }
        }

        private void Update()
        {
            AnimateStateOrb();
            AnimateProgressBar();
            UpdateAimReadout();
        }

        public void SetStateIdle()
        {
            ApplyState(SpatialUIState.Idle, "IDLE", "Hold [Space] / Speak or type a 3D prompt below.", IdleSlate, 0f, false);
        }

        public void SetStateListening(string detail = null)
        {
            ApplyState(
                SpatialUIState.Listening,
                "LISTENING...",
                string.IsNullOrWhiteSpace(detail) ? "Speak naturally — release when finished." : detail,
                AccentCyan,
                0f,
                false);
        }

        public void SetStateThinking(string transcript)
        {
            string msg = string.IsNullOrWhiteSpace(transcript) ? "Parsing spatial command..." : $"Thinking: \"{transcript}\"";
            ApplyState(SpatialUIState.Thinking, "THINKING...", msg, ThinkingAmber, 0f, false);
        }

        public void SetStateGenerating(string prompt, int percent)
        {
            int clamped = Mathf.Clamp(percent, 0, 100);
            string label = string.IsNullOrWhiteSpace(prompt) ? "3D Asset" : prompt.Trim();
            ApplyState(
                SpatialUIState.Generating,
                $"GENERATING 3D... {clamped}%",
                $"Synthesizing \"{label}\" at aim point...",
                AccentCyan,
                clamped / 100f,
                true);
        }

        public void SetStateDone(string message)
        {
            ApplyState(
                SpatialUIState.Done,
                "DONE",
                string.IsNullOrWhiteSpace(message) ? "Scene updated." : message,
                ReadyGreen,
                1f,
                false);
        }

        public void SetStateError(string message)
        {
            ApplyState(
                SpatialUIState.Error,
                "ERROR",
                string.IsNullOrWhiteSpace(message) ? "Request failed." : message,
                ErrorRed,
                0f,
                false);
        }

        public void SetBackendStatus(bool reachable, bool geminiConfigured, string model, bool mock3d, string provider3d)
        {
            if (backendStatusText != null)
            {
                if (!reachable)
                {
                    backendStatusText.text = "Backend: Offline (start uvicorn on :8000)";
                }
                else if (provider3d == "meshy" || provider3d == "tripo")
                {
                    string nlp = geminiConfigured ? model : "Local NLP";
                    backendStatusText.text = $"AI: {provider3d.ToUpperInvariant()} Cloud 3D + {nlp}";
                }
                else if (geminiConfigured || provider3d == "gemini_3d")
                {
                    backendStatusText.text = $"AI: Gemini 3D Architect ({model})";
                }
                else
                {
                    backendStatusText.text = "AI: Smart 3D Composer (Local)";
                }
            }

            if (backendStatusDot != null)
            {
                if (!reachable) backendStatusDot.color = ErrorRed;
                else if (geminiConfigured || provider3d == "meshy" || provider3d == "tripo") backendStatusDot.color = ReadyGreen;
                else backendStatusDot.color = AccentCyan;
            }
        }

        public void SetMicInfo(string label)
        {
            if (micLabelText != null)
            {
                micLabelText.text = string.IsNullOrWhiteSpace(label) ? "Mic: Default" : label;
            }
        }

        public void SetMicLevel(float level01)
        {
            if (micLevelFill != null)
            {
                micLevelFill.rectTransform.localScale = new Vector3(Mathf.Clamp01(level01), 1f, 1f);
            }
        }

        public void ToggleLibrary()
        {
            _libraryOpen = !_libraryOpen;
            if (libraryDrawerRoot != null)
            {
                libraryDrawerRoot.SetActive(_libraryOpen);
            }
            if (libraryToggleLabel != null)
            {
                libraryToggleLabel.text = _libraryOpen ? "Library (Hide)" : "Library";
            }
            if (_libraryOpen)
            {
                RefreshLibrary();
            }
        }

        public void RefreshLibrary()
        {
            RebuildLibraryItems();
            if (backendClient == null) return;

            backendClient.FetchLibrary(
                items =>
                {
                    _cachedCloudModels.Clear();
                    if (items != null) _cachedCloudModels.AddRange(items);
                    RebuildLibraryItems();
                },
                _ => { /* Ignore offline error while drawing local prebuilt list */ });
        }

        public void OnSendClicked()
        {
            if (promptInputField != null && !string.IsNullOrWhiteSpace(promptInputField.text))
            {
                string prompt = promptInputField.text.Trim();
                promptInputField.text = string.Empty;
                if (voiceTrigger != null)
                {
                    voiceTrigger.SubmitTranscript(prompt);
                }
                else
                {
                    SpawnAdhocFromLibraryOrPrompt(prompt);
                }
                return;
            }

            if (voiceTrigger != null)
            {
                voiceTrigger.SubmitFromInputField();
            }
        }

        public void OnUndoClicked()
        {
            if (voiceTrigger != null)
            {
                voiceTrigger.UndoLast();
                return;
            }

            if (executor != null && executor.UndoLastAction())
            {
                SetStateDone("Undid last action.");
            }
            else
            {
                SetStateError("Nothing to undo.");
            }
        }

        public void OnClearClicked()
        {
            if (executor == null) return;
            int removed = executor.ClearAllSpawned();
            SetStateDone(removed > 0 ? $"Cleared {removed} object(s) from scene." : "Scene is already clear.");
        }

        private void WireUIListeners()
        {
            if (!Application.isPlaying || _wiredListeners) return;

            if (sendButton != null)
            {
                sendButton.onClick.AddListener(OnSendClicked);
            }

            if (promptInputField != null)
            {
                promptInputField.onSubmit.AddListener(_ => OnSendClicked());
            }

            if (undoButton != null)
            {
                undoButton.onClick.AddListener(OnUndoClicked);
            }

            if (clearButton != null)
            {
                clearButton.onClick.AddListener(OnClearClicked);
            }

            if (libraryToggleButton != null)
            {
                libraryToggleButton.onClick.AddListener(ToggleLibrary);
            }

            if (micCycleButton != null && voiceTrigger != null)
            {
                micCycleButton.onClick.AddListener(() => voiceTrigger.CycleMicrophone());
            }

            if (holdToSpeakButton != null && voiceTrigger != null)
            {
                var trigger = holdToSpeakButton.gameObject.GetComponent<EventTrigger>()
                    ?? holdToSpeakButton.gameObject.AddComponent<EventTrigger>();
                trigger.triggers.Clear();

                var downEntry = new EventTrigger.Entry { eventID = EventTriggerType.PointerDown };
                downEntry.callback.AddListener(_ => voiceTrigger.BeginListening());
                trigger.triggers.Add(downEntry);

                var upEntry = new EventTrigger.Entry { eventID = EventTriggerType.PointerUp };
                upEntry.callback.AddListener(_ => voiceTrigger.EndListening());
                trigger.triggers.Add(upEntry);
            }

            _wiredListeners = true;
        }

        private void ApplyState(
            SpatialUIState newState,
            string badge,
            string detail,
            Color color,
            float progress01,
            bool showProgress)
        {
            _state = newState;
            _activeStateColor = color;
            _targetProgress01 = Mathf.Clamp01(progress01);
            if (!showProgress) _displayedProgress01 = 0f;

            if (stateBadgeText != null)
            {
                stateBadgeText.text = badge;
                stateBadgeText.color = color;
            }

            if (statusDetailText != null)
            {
                statusDetailText.text = detail;
            }

            if (stateOrbImage != null)
            {
                stateOrbImage.color = color;
            }

            if (headerBorderImage != null)
            {
                headerBorderImage.color = new Color(color.r, color.g, color.b, 0.72f);
            }

            SetProgressVisible(showProgress);
        }

        private void SetProgressVisible(bool visible)
        {
            if (progressBarContainer != null && progressBarContainer.activeSelf != visible)
            {
                progressBarContainer.SetActive(visible);
            }

            if (progressBarFill != null)
            {
                progressBarFill.rectTransform.localScale = new Vector3(visible ? _displayedProgress01 : 0f, 1f, 1f);
            }
        }

        private void AnimateStateOrb()
        {
            if (stateOrbImage == null) return;

            bool animated = _state == SpatialUIState.Listening
                || _state == SpatialUIState.Thinking
                || _state == SpatialUIState.Generating;

            if (animated)
            {
                float speed = _state == SpatialUIState.Listening ? 7.5f : 5.0f;
                float pulse = 0.5f + 0.5f * Mathf.Sin(Time.unscaledTime * speed);
                float scale = Mathf.Lerp(0.92f, 1.18f, pulse);
                stateOrbImage.rectTransform.localScale = new Vector3(scale, scale, 1f);
                Color c = _activeStateColor;
                c.a = Mathf.Lerp(0.55f, 1f, pulse);
                stateOrbImage.color = c;
            }
            else
            {
                stateOrbImage.rectTransform.localScale = Vector3.one;
                stateOrbImage.color = _activeStateColor;
            }
        }

        private void AnimateProgressBar()
        {
            if (_state != SpatialUIState.Generating || progressBarFill == null) return;
            _displayedProgress01 = Mathf.MoveTowards(_displayedProgress01, _targetProgress01, Time.unscaledDeltaTime * 2.5f);
            progressBarFill.rectTransform.localScale = new Vector3(Mathf.Clamp01(_displayedProgress01), 1f, 1f);
        }

        private void UpdateAimReadout()
        {
            if (aimTargetText == null || spatialPointer == null) return;
            if (Time.unscaledTime < _nextAimUpdateTime) return;
            _nextAimUpdateTime = Time.unscaledTime + 0.08f;

            string id = spatialPointer.SelectedObjectId;
            Vector3 pt = spatialPointer.CurrentHitPoint;
            string formatted = string.IsNullOrEmpty(id)
                ? $"Aim ({pt.x:F1}, {pt.y:F1}, {pt.z:F1})  |  Target: <color=#38BDF8>Floor</color>"
                : $"Aim ({pt.x:F1}, {pt.y:F1}, {pt.z:F1})  |  Target: <color=#34D399>{id}</color>";

            if (!string.Equals(_lastAimText, formatted, StringComparison.Ordinal))
            {
                _lastAimText = formatted;
                aimTargetText.text = formatted;
            }
        }

        private void RebuildLibraryItems()
        {
            if (libraryListParent == null) return;

            for (int i = libraryListParent.childCount - 1; i >= 0; i--)
            {
                Destroy(libraryListParent.GetChild(i).gameObject);
            }

            if (_sharedFont == null)
            {
                _sharedFont = TMP_Settings.defaultFontAsset;
            }

            int total = 0;

            if (executor != null && executor.Registry != null)
            {
                foreach (string assetId in executor.Registry.GetAvailableAssetIds())
                {
                    string captured = assetId;
                    CreateLibraryRow(
                        $"Prefab: {assetId}",
                        "LOCAL",
                        ReadyGreen,
                        () =>
                        {
                            Vector3 hit = spatialPointer != null ? spatialPointer.CurrentHitPoint : new Vector3(0f, 0f, 1.5f);
                            string spawned = executor.SpawnObject(captured, hit);
                            SetStateDone($"Spawned local prefab: {spawned}");
                        });
                    total++;
                }
            }

            foreach (var item in _cachedCloudModels)
            {
                LibraryModelItem captured = item;
                string label = string.IsNullOrWhiteSpace(item.prompt) ? item.hash : item.prompt;
                if (label.Length > 26) label = label.Substring(0, 26) + "...";

                CreateLibraryRow(
                    $"Cloud: {label}",
                    "CACHED",
                    AccentCyan,
                    () => SpawnCachedCloudItem(captured));
                total++;
            }

            if (libraryEmptyText != null)
            {
                libraryEmptyText.gameObject.SetActive(total == 0);
            }
        }

        private void SpawnCachedCloudItem(LibraryModelItem item)
        {
            if (modelLoader == null)
            {
                SetStateError("RuntimeModelLoader is not configured.");
                return;
            }

            Vector3 hit = spatialPointer != null ? spatialPointer.CurrentHitPoint : new Vector3(0f, 0f, 1.5f);
            SetStateGenerating(item.prompt, 75);
            modelLoader.SpawnFromGlbUrl(
                item.prompt,
                item.glb_url,
                hit,
                1.0f,
                onProgress: (p, pct) => SetStateGenerating(p, pct),
                onSpawned: spawnedId => SetStateDone($"Spawned cached: {spawnedId}"),
                onError: err => SetStateError($"Load failed: {err}"));
        }

        private void SpawnAdhocFromLibraryOrPrompt(string prompt)
        {
            if (voiceTrigger != null)
            {
                voiceTrigger.SubmitTranscript(prompt);
            }
        }

        private void CreateLibraryRow(string labelText, string tagText, Color tagColor, Action onClick)
        {
            var rowGo = new GameObject($"Lib_{labelText}", typeof(RectTransform), typeof(Image), typeof(Button), typeof(LayoutElement));
            rowGo.transform.SetParent(libraryListParent, false);

            var layout = rowGo.GetComponent<LayoutElement>();
            layout.preferredHeight = 28f;
            layout.flexibleWidth = 1f;

            var bg = rowGo.GetComponent<Image>();
            bg.color = GlassSurface;

            var btn = rowGo.GetComponent<Button>();
            var colors = btn.colors;
            colors.highlightedColor = new Color(0.14f, 0.22f, 0.34f, 1f);
            colors.pressedColor = new Color(0.220f, 0.741f, 0.973f, 0.45f);
            btn.colors = colors;
            btn.onClick.AddListener(() => onClick?.Invoke());

            var textGo = new GameObject("Label", typeof(RectTransform), typeof(TextMeshProUGUI));
            textGo.transform.SetParent(rowGo.transform, false);
            var textRect = textGo.GetComponent<RectTransform>();
            textRect.anchorMin = Vector2.zero;
            textRect.anchorMax = Vector2.one;
            textRect.offsetMin = new Vector2(10f, 2f);
            textRect.offsetMax = new Vector2(-68f, -2f);

            var tmp = textGo.GetComponent<TextMeshProUGUI>();
            if (_sharedFont != null) tmp.font = _sharedFont;
            tmp.text = labelText;
            tmp.fontSize = 13f;
            tmp.color = Color.white;
            tmp.alignment = TextAlignmentOptions.MidlineLeft;
            tmp.textWrappingMode = TextWrappingModes.NoWrap;

            var tagGo = new GameObject("Tag", typeof(RectTransform), typeof(TextMeshProUGUI));
            tagGo.transform.SetParent(rowGo.transform, false);
            var tagRect = tagGo.GetComponent<RectTransform>();
            tagRect.anchorMin = new Vector2(1f, 0f);
            tagRect.anchorMax = new Vector2(1f, 1f);
            tagRect.pivot = new Vector2(1f, 0.5f);
            tagRect.sizeDelta = new Vector2(60f, 0f);
            tagRect.anchoredPosition = new Vector2(-8f, 0f);

            var tagTmp = tagGo.GetComponent<TextMeshProUGUI>();
            if (_sharedFont != null) tagTmp.font = _sharedFont;
            tagTmp.text = tagText;
            tagTmp.fontSize = 11f;
            tagTmp.fontStyle = FontStyles.Bold;
            tagTmp.color = tagColor;
            tagTmp.alignment = TextAlignmentOptions.MidlineRight;
        }
    }
}
