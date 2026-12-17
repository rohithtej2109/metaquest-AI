using System;
using System.Collections.Generic;
using UnityEngine;

namespace VoiceSceneBuilder.Core
{
    [CreateAssetMenu(fileName = "PrefabRegistry", menuName = "VoiceSceneBuilder/Prefab Registry")]
    public class PrefabRegistry : ScriptableObject
    {
        [Serializable]
        public struct Entry
        {
            public string assetId;
            public GameObject prefab;
        }

        [SerializeField] private List<Entry> entries = new List<Entry>();

        public bool TryGetPrefab(string assetId, out GameObject prefab)
        {
            if (!string.IsNullOrWhiteSpace(assetId))
            {
                string key = assetId.Trim();
                for (int i = 0; i < entries.Count; i++)
                {
                    if (string.Equals(entries[i].assetId, key, StringComparison.OrdinalIgnoreCase) && entries[i].prefab != null)
                    {
                        prefab = entries[i].prefab;
                        return true;
                    }
                }
            }

            prefab = null;
            return false;
        }

        public List<string> GetAvailableAssetIds()
        {
            var ids = new List<string>(entries.Count);
            for (int i = 0; i < entries.Count; i++)
            {
                if (!string.IsNullOrWhiteSpace(entries[i].assetId) && entries[i].prefab != null)
                {
                    ids.Add(entries[i].assetId);
                }
            }
            return ids;
        }

        public void SetEntries(List<Entry> newEntries)
        {
            entries = newEntries ?? new List<Entry>();
        }
    }
}
