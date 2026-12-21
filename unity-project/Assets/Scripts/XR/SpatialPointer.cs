using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.InputSystem;

namespace VoiceSceneBuilder.XR
{
    public class SpatialPointer : MonoBehaviour
    {
        [Header("Raycast")]
        [SerializeField] private Transform rayOrigin;
        [SerializeField] private float maxDistance = 20f;
        [SerializeField] private float defaultFallbackDistance = 2.5f;
        [SerializeField] private LayerMask raycastMask = ~0;
        [SerializeField] private bool editorMouseFallback = true;

        [Header("Visuals (Optional)")]
        [SerializeField] private LineRenderer rayLine;
        [SerializeField] private Transform reticle;
        [SerializeField] private Color missColor = new Color(0.75f, 0.85f, 1f, 0.6f);
        [SerializeField] private Color hitObjectColor = new Color(0.25f, 0.95f, 0.55f, 0.9f);

        public Vector3 CurrentHitPoint { get; private set; }
        public string SelectedObjectId { get; private set; } = string.Empty;
        public GameObject SelectedObject { get; private set; }

        private bool _usingEditorMouse;

        private void Start()
        {
            CurrentHitPoint = new Vector3(0f, 0f, 3.2f);
        }

        private void Reset()
        {
            rayOrigin = transform;
            rayLine = GetComponent<LineRenderer>();
        }

        private void Update()
        {
#if UNITY_EDITOR
            UpdateEditorCameraFly();
            if (EventSystem.current != null && EventSystem.current.IsPointerOverGameObject())
            {
                return;
            }
            if (!UnityEngine.XR.XRSettings.isDeviceActive && Mouse.current != null)
            {
                Vector2 mPos = Mouse.current.position.ReadValue();
                // Keep previous/center-stage aim point when mouse is resting at (0,0) or moving toward bottom CommandDock
                if (mPos.x <= 2f || mPos.y <= Screen.height * 0.22f || mPos.x >= Screen.width - 2f || mPos.y >= Screen.height - 2f)
                {
                    if (CurrentHitPoint == Vector3.zero) CurrentHitPoint = new Vector3(0f, 0f, 3.2f);
                    return;
                }
            }
#endif
            Ray ray = GetPointerRay();
            Vector3 endPoint = ray.origin + ray.direction * defaultFallbackDistance;
            SelectedObject = null;
            SelectedObjectId = string.Empty;
            bool hitSelectable = false;

            if (Physics.Raycast(ray, out RaycastHit hit, maxDistance, raycastMask, QueryTriggerInteraction.Ignore))
            {
                endPoint = hit.point;
                GameObject target = ResolveTargetObject(hit.collider);
                if (target != null && target.name != "GroundPlane")
                {
                    SelectedObject = target;
                    SelectedObjectId = target.name;
                    hitSelectable = true;
                }
            }

            CurrentHitPoint = endPoint;
            UpdateVisuals(ray.origin, endPoint, hitSelectable);
        }

        private static void UpdateEditorCameraFly()
        {
            var cam = Camera.main;
            var mouse = Mouse.current;
            var kb = Keyboard.current;
            if (cam == null || mouse == null || kb == null) return;

            if (mouse.rightButton.isPressed)
            {
                Vector2 delta = mouse.delta.ReadValue() * 0.15f;
                Vector3 euler = cam.transform.localEulerAngles;
                float pitch = euler.x > 180f ? euler.x - 360f : euler.x;
                pitch = Mathf.Clamp(pitch - delta.y, -80f, 80f);
                cam.transform.localEulerAngles = new Vector3(pitch, euler.y + delta.x, 0f);

                Vector3 move = Vector3.zero;
                if (kb.wKey.isPressed) move += cam.transform.forward;
                if (kb.sKey.isPressed) move -= cam.transform.forward;
                if (kb.dKey.isPressed) move += cam.transform.right;
                if (kb.aKey.isPressed) move -= cam.transform.right;
                if (kb.eKey.isPressed) move += Vector3.up;
                if (kb.qKey.isPressed) move -= Vector3.up;
                cam.transform.position += move.normalized * (3f * Time.deltaTime);
            }
        }

        private Ray GetPointerRay()
        {
            Transform origin = rayOrigin != null ? rayOrigin : transform;
            _usingEditorMouse = false;

#if UNITY_EDITOR
            if (editorMouseFallback && !UnityEngine.XR.XRSettings.isDeviceActive && Mouse.current != null && Camera.main != null)
            {
                Vector2 mousePos = Mouse.current.position.ReadValue();
                if (mousePos.x >= 0f && mousePos.y >= 0f && mousePos.x <= Screen.width && mousePos.y <= Screen.height)
                {
                    _usingEditorMouse = true;
                    return Camera.main.ScreenPointToRay(mousePos);
                }
            }
#endif
            return new Ray(origin.position, origin.forward);
        }

        private static GameObject ResolveTargetObject(Collider col)
        {
            if (col == null) return null;
            Transform t = col.transform;
            while (t.parent != null && t.parent.name != "SpawnedObjects")
            {
                t = t.parent;
            }
            return t.gameObject;
        }

        private void UpdateVisuals(Vector3 start, Vector3 end, bool hitSelectable)
        {
            Color c = hitSelectable ? hitObjectColor : missColor;

            if (rayLine != null)
            {
                rayLine.enabled = !_usingEditorMouse;
                if (rayLine.enabled)
                {
                    rayLine.positionCount = 2;
                    rayLine.SetPosition(0, start);
                    rayLine.SetPosition(1, end);
                    rayLine.startColor = c;
                    rayLine.endColor = c;
                }
            }

            if (reticle != null)
            {
                reticle.position = end + Vector3.up * 0.01f;
                var rend = reticle.GetComponent<Renderer>();
                if (rend != null)
                {
                    rend.material.color = c;
                }
            }
        }
    }
}
