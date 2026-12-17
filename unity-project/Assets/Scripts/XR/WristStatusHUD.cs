using UnityEngine;
using UnityEngine.UI;

namespace VoiceSceneBuilder.XR
{
    public class WristStatusHUD : MonoBehaviour
    {
        [SerializeField] private Text statusText;
        [SerializeField] private Text transcriptText;
        [SerializeField] private Image statusIndicator;

        [Header("Status Colors")]
        [SerializeField] private Color idleColor = new Color(0.55f, 0.6f, 0.68f, 1f);
        [SerializeField] private Color listeningColor = new Color(0.2f, 0.78f, 1f, 1f);
        [SerializeField] private Color thinkingColor = new Color(1f, 0.72f, 0.2f, 1f);
        [SerializeField] private Color doneColor = new Color(0.28f, 0.86f, 0.45f, 1f);
        [SerializeField] private Color errorColor = new Color(0.95f, 0.3f, 0.3f, 1f);

        private void Awake()
        {
            SetIdle();
        }

        public void Configure(Text status, Text transcript, Image indicator = null)
        {
            statusText = status;
            transcriptText = transcript;
            statusIndicator = indicator;
            SetIdle();
        }

        public void SetIdle()
        {
            Apply("Ready (Hold Trigger / Space)", "Say a command to build or edit the scene.", idleColor);
        }

        public void SetListening()
        {
            Apply("Listening...", "Speak now...", listeningColor);
        }

        public void SetThinking(string transcript)
        {
            Apply("Thinking...", transcript, thinkingColor);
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
            if (statusText != null)
            {
                statusText.text = status;
            }

            if (transcriptText != null)
            {
                transcriptText.text = string.IsNullOrEmpty(transcript) ? string.Empty : $"\"{transcript}\"";
            }

            if (statusIndicator != null)
            {
                statusIndicator.color = color;
            }
        }
    }
}
