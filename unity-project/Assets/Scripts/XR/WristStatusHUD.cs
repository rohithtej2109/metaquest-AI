using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace VoiceSceneBuilder.XR
{
    public class WristStatusHUD : MonoBehaviour
    {
        [Header("Legacy UI (Optional)")]
        [SerializeField] private Text statusText;
        [SerializeField] private Text transcriptText;
        [SerializeField] private Image statusIndicator;

        [Header("Spatial TMP UI (Optional)")]
        [SerializeField] private TMP_Text tmpStatusText;
        [SerializeField] private TMP_Text tmpTranscriptText;
        [SerializeField] private Image panelFill;
        [SerializeField] private Image panelBorder;

        [Header("Frosted Glass & Status Colors")]
        [SerializeField] private Color glassFillColor = new Color(0.043f, 0.063f, 0.106f, 0.88f); // #0B101B
        [SerializeField] private Color accentCyanColor = new Color(0.220f, 0.741f, 0.973f, 1f); // #38BDF8
        [SerializeField] private Color idleColor = new Color(0.58f, 0.64f, 0.74f, 1f);
        [SerializeField] private Color listeningColor = new Color(0.220f, 0.741f, 0.973f, 1f); // #38BDF8
        [SerializeField] private Color thinkingColor = new Color(0.98f, 0.75f, 0.22f, 1f);
        [SerializeField] private Color generatingColor = new Color(0.220f, 0.741f, 0.973f, 1f); // #38BDF8
        [SerializeField] private Color doneColor = new Color(0.20f, 0.84f, 0.56f, 1f);
        [SerializeField] private Color errorColor = new Color(0.97f, 0.32f, 0.32f, 1f);

        private void Awake()
        {
            ApplyGlassTheme();
            SetIdle();
        }

        public void Configure(Text status, Text transcript, Image indicator = null)
        {
            statusText = status;
            transcriptText = transcript;
            statusIndicator = indicator;
            ApplyGlassTheme();
            SetIdle();
        }

        public void ConfigureTMP(
            TMP_Text status,
            TMP_Text transcript,
            Image indicator = null,
            Image fill = null,
            Image border = null)
        {
            tmpStatusText = status;
            tmpTranscriptText = transcript;
            if (indicator != null) statusIndicator = indicator;
            panelFill = fill;
            panelBorder = border;
            ApplyGlassTheme();
            SetIdle();
        }

        private void ApplyGlassTheme()
        {
            if (panelFill != null) panelFill.color = glassFillColor;
            if (panelBorder != null) panelBorder.color = new Color(accentCyanColor.r, accentCyanColor.g, accentCyanColor.b, 0.65f);
        }

        public void SetIdle()
        {
            Apply("Idle — Ready", "Hold Trigger / Space or type a prompt.", idleColor);
        }

        public void SetListening()
        {
            Apply("Listening...", "Speak now...", listeningColor);
        }

        public void SetThinking(string transcript)
        {
            Apply("Thinking...", transcript, thinkingColor);
        }

        public void SetGenerating(string prompt, int percent)
        {
            int clamped = Mathf.Clamp(percent, 0, 100);
            string shortPrompt = string.IsNullOrWhiteSpace(prompt) ? "3D Model" : prompt.Trim();
            if (shortPrompt.Length > 28) shortPrompt = shortPrompt.Substring(0, 28) + "...";
            Apply($"Generating 3D... {clamped}%", shortPrompt, generatingColor);
        }

        public void SetDone(string transcript)
        {
            Apply("Done", transcript, doneColor);
        }

        public void SetError(string message)
        {
            Apply("Error", message, errorColor);
        }

        private void Apply(string status, string transcript, Color color)
        {
            string formattedTranscript = string.IsNullOrEmpty(transcript) ? string.Empty : $"\"{transcript}\"";

            if (statusText != null)
            {
                statusText.text = status;
            }

            if (transcriptText != null)
            {
                transcriptText.text = formattedTranscript;
            }

            if (tmpStatusText != null)
            {
                tmpStatusText.text = status;
            }

            if (tmpTranscriptText != null)
            {
                tmpTranscriptText.text = formattedTranscript;
            }

            if (statusIndicator != null)
            {
                statusIndicator.color = color;
            }

            if (panelBorder != null)
            {
                panelBorder.color = new Color(color.r, color.g, color.b, 0.72f);
            }
        }
    }
}
