using UnityEngine;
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

        private void Reset()
        {
            rayOrigin = transform;
            rayLine = GetComponent<LineRenderer>();
        }

        private void Update()
        {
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

        private Ray GetPointerRay()
        {
            Transform origin = rayOrigin != null ? rayOrigin : transform;

#if UNITY_EDITOR
            if (editorMouseFallback && Mouse.current != null && Camera.main != null)
            {
                Vector2 mousePos = Mouse.current.position.ReadValue();
                if (mousePos.x >= 0f && mousePos.y >= 0f && mousePos.x <= Screen.width && mousePos.y <= Screen.height)
                {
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
            if (rayLine != null)
            {
                rayLine.positionCount = 2;
                rayLine.SetPosition(0, start);
                rayLine.SetPosition(1, end);
                Color c = hitSelectable ? hitObjectColor : missColor;
                rayLine.startColor = c;
                rayLine.endColor = c;
            }

            if (reticle != null)
            {
                reticle.position = end;
            }
        }
    }
}
