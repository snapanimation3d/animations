using System;
using System.Collections.Generic;
using UnityEngine;

namespace AnimeStudio.Core
{
    /// <summary>
    /// Reusable character wardrobe & mesh sanitizer for both cinematic playback and playable gameplay.
    /// - Strips untextured MMD `+` overlay shells (eliminates white hair/face Z-fighting)
    /// - Strips capes, coattails, tails, hoods, removable coats, and dangling coat sleeves
    /// - Builds non-destructive flat-loafer masked clones for sculpted high-heel swaps
    /// </summary>
    public static class CharacterOutfitMasker
    {
        private static readonly string[] CoattailBoneKeys = { "后摆", "燕尾", "长摆", "衣摆", "衣襬", "下摆", "前摆", "coattail", "clothback", "clothcorner", "尾_", "ribbonb", "後結", "后结", "后飾" };
        // Keep `裙子1`/`裙子2`/`裙子内侧`/`袖带` SAFE so dresses/sleeves never lose body panels!
        private static readonly string[] CoattailMatKeys  = { "衣摆", "衣襬", "裙摆", "裙1", "裙2", "裙3", "腰布", "燕尾", "后摆", "下摆", "前摆", "后结带", "背饰", "背带", "裙後結", "裙結帶", "脖環後結", "脖环后结", "coattail" };
        private static readonly string[] CapeBoneKeys     = { "披风", "斗篷", "披肩", "披", "cape", "mantle", "cloak" };
        private static readonly string[] CapeMatKeys      = { "披风", "斗篷", "披肩", "披", "cape", "mantle", "cloak" };
        private static readonly string[] LingshaCoatBones = { "前袖", "下袖", "上袖", "袖l", "袖r", "后袖", "后飾" };

        private static bool ContainsAny(string hay, string[] keys)
        {
            if (string.IsNullOrEmpty(hay)) return false;
            string low = hay.ToLowerInvariant();
            for (int i = 0; i < keys.Length; i++)
                if (low.Contains(keys[i])) return true;
            return false;
        }

        private static bool IsMmdOverlayShellMat(Material mat)
        {
            if (mat == null) return false;
            string nm = mat.name ?? "";
            int inst = nm.IndexOf(" (Instance)", StringComparison.OrdinalIgnoreCase);
            if (inst >= 0) nm = nm.Substring(0, inst);
            if (nm.EndsWith("_AnimePro", StringComparison.OrdinalIgnoreCase)) nm = nm.Substring(0, nm.Length - 9);
            int dot = nm.LastIndexOf('.');
            if (dot > 0 && dot >= nm.Length - 4)
            {
                bool allDigits = true;
                for (int i = dot + 1; i < nm.Length; i++) if (!char.IsDigit(nm[i])) { allDigits = false; break; }
                if (allDigits) nm = nm.Substring(0, dot);
            }
            bool endsPlus = nm.EndsWith("+", StringComparison.Ordinal);
            bool hasNoTex = mat.HasProperty("_BaseMap") && mat.GetTexture("_BaseMap") == null;
            return endsPlus && hasNoTex;
        }

        public static Mesh BuildStudioOutfitMaskedMesh(SkinnedMeshRenderer smr, Transform charRoot)
        {
            if (smr == null || smr.sharedMesh == null) return null;
            Mesh src = smr.sharedMesh;
            Vector3[] verts = src.vertices;
            if (verts == null || verts.Length == 0) return null;

            Transform[] bones = smr.bones;
            BoneWeight[] bws = src.boneWeights;
            Material[] mats = smr.sharedMaterials;

            Matrix4x4 toRoot = charRoot.worldToLocalMatrix * smr.transform.localToWorldMatrix;
            float maxY = 0.01f;
            float[] rootY = new float[verts.Length];
            for (int v = 0; v < verts.Length; v++)
            {
                float y = toRoot.MultiplyPoint3x4(verts[v]).y;
                rootY[v] = y;
                if (y > maxY) maxY = y;
            }
            float coattailMaxY = maxY * 0.62f;

            string charLow = charRoot != null ? charRoot.name.ToLowerInvariant() : "";
            bool isHuTao = charLow.Contains("hutao");
            bool isHimeko = charLow.Contains("himeko");
            bool isLingsha = charLow.Contains("lingsha");
            bool isQingque = charLow.Contains("qingque") || charLow.Contains("crowds360_3");
            bool isChiori = charLow.Contains("chiori");
            bool isSilverWolf = charLow.Contains("silverwolf");
            bool isHoodedChar = charLow.Contains("escrider") || charLow.Contains("lucia");

            bool[] isCoattailBone = new bool[bones != null ? bones.Length : 0];
            bool[] isCapeBone = new bool[bones != null ? bones.Length : 0];
            for (int b = 0; b < isCoattailBone.Length; b++)
            {
                string bn = bones[b] != null ? bones[b].name : "";
                bool isHuTaoFrontStrings = isHuTao && bn.StartsWith("带_", StringComparison.Ordinal);
                isCoattailBone[b] = ContainsAny(bn, CoattailBoneKeys) || isHuTaoFrontStrings;
                isCapeBone[b] = ContainsAny(bn, CapeBoneKeys)
                             || (isLingsha && ContainsAny(bn, LingshaCoatBones))
                             || (isQingque && (bn.Contains("袖結帶") || bn.Contains("袖结带")))
                             || (isChiori && (bn.Contains("后结") || bn.Contains("後結")))
                             || (isHoodedChar && (bn.Contains("後髪") || bn.Contains("帽挂")));
            }

            bool[] hideVert = new bool[verts.Length];
            int hideVertCount = 0;
            if (bws != null && bws.Length == verts.Length && isCoattailBone.Length > 0)
            {
                for (int v = 0; v < verts.Length; v++)
                {
                    var bw = bws[v];
                    float wCoat = 0f, wCape = 0f;
                    if (bw.boneIndex0 >= 0 && bw.boneIndex0 < isCoattailBone.Length) { if (isCoattailBone[bw.boneIndex0]) wCoat += bw.weight0; if (isCapeBone[bw.boneIndex0]) wCape += bw.weight0; }
                    if (bw.boneIndex1 >= 0 && bw.boneIndex1 < isCoattailBone.Length) { if (isCoattailBone[bw.boneIndex1]) wCoat += bw.weight1; if (isCapeBone[bw.boneIndex1]) wCape += bw.weight1; }
                    if (bw.boneIndex2 >= 0 && bw.boneIndex2 < isCoattailBone.Length) { if (isCoattailBone[bw.boneIndex2]) wCoat += bw.weight2; if (isCapeBone[bw.boneIndex2]) wCape += bw.weight2; }
                    if (bw.boneIndex3 >= 0 && bw.boneIndex3 < isCoattailBone.Length) { if (isCoattailBone[bw.boneIndex3]) wCoat += bw.weight3; if (isCapeBone[bw.boneIndex3]) wCape += bw.weight3; }

                    if (wCape >= 0.20f || (wCoat >= 0.20f && rootY[v] <= coattailMaxY))
                    {
                        hideVert[v] = true;
                        hideVertCount++;
                    }
                }
            }

            bool[] hideSub = new bool[src.subMeshCount];
            bool anySubHidden = false;
            for (int s = 0; s < src.subMeshCount; s++)
            {
                Material mat = (s < mats.Length) ? mats[s] : null;
                string mname = mat != null ? mat.name : "";
                bool exactTail = string.Equals(mname, "尾", StringComparison.Ordinal) || mname.StartsWith("尾.", StringComparison.Ordinal);
                bool isMmdShell = IsMmdOverlayShellMat(mat);
                // Remove ONLY true removable overcoats/hoods/dangling empty coat sleeves — NEVER full dress bodices (`衣2`, `衣饰`, `裙.005`, `袖`)!
                bool isRemovableCoat = (!isSilverWolf && (mname.Contains("外套") || mname.Contains("大衣") || mname.Contains("风衣")))
                                    || (isHimeko && mname.Contains("袖子"))
                                    || (charLow.Contains("astra") && mname.Contains("墨镜"))
                                    || (isHoodedChar && mname.Contains("帽"));
                bool isBlankFaceMask = mname.ToLowerInvariant().Contains("face_mask") && mat != null && mat.HasProperty("_BaseMap") && mat.GetTexture("_BaseMap") == null;
                bool isBlankPlusAny = mname.Contains("+") && mat != null && mat.HasProperty("_BaseMap") && mat.GetTexture("_BaseMap") == null;
                bool isBiaoqOrHyoujou = mname.ToLowerInvariant().Contains("biaoq") || mname.ToLowerInvariant().Contains("hyoujou");
                if (exactTail || isMmdShell || isBlankPlusAny || isBlankFaceMask || isBiaoqOrHyoujou || isRemovableCoat || ContainsAny(mname, CoattailMatKeys) || ContainsAny(mname, CapeMatKeys))
                {
                    hideSub[s] = true;
                    anySubHidden = true;
                    if (charLow.Contains("s360") || charLow.Contains("qingque") || charLow.Contains("saber"))
                        Debug.Log($"[OutfitMasker] {charRoot.name} hideSub[{s}] = '{mname}' (shell={isMmdShell}, plus={isBlankPlusAny}, faceMask={isBlankFaceMask}, biaoq={isBiaoqOrHyoujou})");
                }
            }

            if (isLingsha)
            {
                // Strip only Lingsha's REAR hanging black coattails (`z < -0.10m` in root space) so front ornaments & dress stay 100% intact!
                for (int s = 0; s < src.subMeshCount; s++)
                {
                    string mname = (s < mats.Length && mats[s] != null) ? mats[s].name : "";
                    if (!mname.Contains("饰")) continue;
                    int[] tris = src.GetTriangles(s);
                    for (int t = 0; t < tris.Length; t += 3)
                    {
                        float z0 = toRoot.MultiplyPoint3x4(verts[tris[t]]).z;
                        float z1 = toRoot.MultiplyPoint3x4(verts[tris[t + 1]]).z;
                        float z2 = toRoot.MultiplyPoint3x4(verts[tris[t + 2]]).z;
                        if (rootY[tris[t]] < 1.05f && (z0 > 0.10f || z1 > 0.10f || z2 > 0.10f))
                        {
                            hideVert[tris[t]] = true; hideVert[tris[t + 1]] = true; hideVert[tris[t + 2]] = true;
                            hideVertCount += 3;
                        }
                    }
                }
            }

            if (hideVertCount == 0 && !anySubHidden) return null;

            if (hideVertCount > 0)
            {
                var adj = new List<int>[verts.Length];
                for (int sub = 0; sub < src.subMeshCount; sub++)
                {
                    int[] tris = src.GetTriangles(sub);
                    for (int t = 0; t < tris.Length; t += 3)
                    {
                        int a = tris[t], b = tris[t + 1], c = tris[t + 2];
                        if (adj[a] == null) adj[a] = new List<int>(6);
                        if (adj[b] == null) adj[b] = new List<int>(6);
                        if (adj[c] == null) adj[c] = new List<int>(6);
                        adj[a].Add(b); adj[a].Add(c);
                        adj[b].Add(a); adj[b].Add(c);
                        adj[c].Add(a); adj[c].Add(b);
                    }
                }
                float zCap = coattailMaxY + 0.02f;
                var q = new Queue<int>();
                for (int v = 0; v < verts.Length; v++)
                    if (hideVert[v]) q.Enqueue(v);
                while (q.Count > 0)
                {
                    int cur = q.Dequeue();
                    var nbrs = adj[cur];
                    if (nbrs == null) continue;
                    for (int k = 0; k < nbrs.Count; k++)
                    {
                        int nb = nbrs[k];
                        if (!hideVert[nb] && rootY[nb] <= zCap)
                        {
                            hideVert[nb] = true;
                            q.Enqueue(nb);
                        }
                    }
                }
            }

            Mesh dst = UnityEngine.Object.Instantiate(src);
            dst.name = src.name + "_StudioMasked";
            for (int sub = 0; sub < dst.subMeshCount; sub++)
            {
                int[] tris = dst.GetTriangles(sub);
                if (hideSub[sub])
                {
                    dst.SetTriangles(Array.Empty<int>(), sub);
                    if (charLow.Contains("crowds360_1") || charLow.Contains("crowds360_3"))
                        Debug.Log($"[OutfitMasker] {charRoot.name} CLEARED sub[{sub}] -> idxCnt={dst.GetIndexCount(sub)}");
                    continue;
                }
                var kept = new List<int>(tris.Length);
                for (int t = 0; t < tris.Length; t += 3)
                {
                    int i0 = tris[t], i1 = tris[t + 1], i2 = tris[t + 2];
                    if (hideVert[i0] || hideVert[i1] || hideVert[i2]) continue;
                    kept.Add(i0); kept.Add(i1); kept.Add(i2);
                }
                dst.SetTriangles(kept, sub);
            }
            return dst;
        }

        public static Mesh BuildLoaferMaskedMesh(SkinnedMeshRenderer smr, float cutHeightY = 0.100f)
        {
            Mesh src = smr.sharedMesh;
            Mesh dst = UnityEngine.Object.Instantiate(src);
            dst.name = src.name + "_HeelsMasked";
            Vector3[] verts = src.vertices;
            Material[] mats = smr.sharedMaterials;
            Matrix4x4 l2w = smr.transform.localToWorldMatrix;
            for (int sub = 0; sub < dst.subMeshCount; sub++)
            {
                string mname = (sub < mats.Length && mats[sub] != null) ? mats[sub].name.ToLowerInvariant() : "";
                bool isShoeSlot = mname.Contains("鞋") || mname.Contains("靴") || mname.Contains("shoe") || mname.Contains("boot") || mname.Contains("sock");
                if (!isShoeSlot) continue;
                int[] tris = dst.GetTriangles(sub);
                var kept = new List<int>(tris.Length);
                for (int t = 0; t < tris.Length; t += 3)
                {
                    float y0 = l2w.MultiplyPoint3x4(verts[tris[t]]).y;
                    float y1 = l2w.MultiplyPoint3x4(verts[tris[t + 1]]).y;
                    float y2 = l2w.MultiplyPoint3x4(verts[tris[t + 2]]).y;
                    if (y0 < cutHeightY && y1 < cutHeightY && y2 < cutHeightY) continue;
                    kept.Add(tris[t]); kept.Add(tris[t + 1]); kept.Add(tris[t + 2]);
                }
                dst.SetTriangles(kept, sub);
            }
            return dst;
        }
    }
}
