using System.Collections.Generic;
using UnityEngine;

namespace VoiceSceneBuilder.Core
{
    public class CommandHistory : MonoBehaviour
    {
        public enum ActionType
        {
            Spawn,
            Transform,
            Color,
            Delete
        }

        public struct ProceduralPartData
        {
            public string shape;
            public Vector3 localPosition;
            public Vector3 localRotation;
            public Vector3 localScale;
            public string color;
        }

        public struct UndoRecord
        {
            public ActionType type;
            public string objectId;
            public string assetId;
            public List<ProceduralPartData> proceduralParts;
            public Vector3 position;
            public Quaternion rotation;
            public Vector3 scale;
            public Color[] previousColors;
        }

        private readonly Stack<UndoRecord> _stack = new Stack<UndoRecord>();

        public int Count => _stack.Count;

        public void Push(UndoRecord record)
        {
            _stack.Push(record);
        }

        public bool TryPop(out UndoRecord record)
        {
            if (_stack.Count > 0)
            {
                record = _stack.Pop();
                return true;
            }

            record = default;
            return false;
        }

        public void Clear()
        {
            _stack.Clear();
        }
    }
}
