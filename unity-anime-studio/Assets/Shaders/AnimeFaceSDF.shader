Shader "AnimeStudio/AnimeFaceSDF"
{
    Properties
    {
        [MainTexture] _BaseMap ("Base Map", 2D) = "white" {}
        [MainColor] _BaseColor ("Base Color", Color) = (1.0, 0.94, 0.91, 1)

        [Header(SDF Face Shadow)]
        _UseTextureSDF ("Use Texture SDF (0=Procedural Head-Space, 1=Texture)", Float) = 0
        _FaceShadowMap ("Face Shadow SDF Map", 2D) = "white" {}
        _SDFReverseX ("Flip Texture SDF X", Float) = 0
        _ShadowColor ("Shadow Color", Color) = (0.86, 0.56, 0.54, 1)
        _ShadowStrength ("Shadow Strength", Range(0, 1)) = 0.72
        _ShadowThreshold ("Shadow Threshold Offset", Range(-0.6, 0.6)) = 0.14
        _ShadowSmooth ("Shadow Feather", Range(0.005, 0.25)) = 0.032
        _TerminatorColor ("Warm Terminator Tint", Color) = (1.0, 0.56, 0.44, 1)
        _TerminatorWidth ("Terminator Width", Range(0.0, 0.25)) = 0.08
        _HairShadowStrength ("Forehead Bangs Cast Shadow", Range(0, 1)) = 0.55

        [Header(Head Basis Driven By FaceShadowDriver)]
        _HeadForward ("Head Forward (World)", Vector) = (0, 0, 1, 0)
        _HeadRight ("Head Right (World)", Vector) = (1, 0, 0, 0)
        _HeadUp ("Head Up (World)", Vector) = (0, 1, 0, 0)
        _HeadCenter ("Head Center (World)", Vector) = (0, 1.4, 0, 0)
        _FaceRadius ("Face Width Scale (m)", Float) = 0.105

        [Header(Anime Rim and Skin Richness)]
        [HDR] _RimColor ("Rim Color", Color) = (1.6, 1.15, 0.95, 1)
        _RimThreshold ("Rim Threshold", Range(0, 1)) = 0.72
        _RimSoftness ("Rim Softness", Range(0.01, 0.35)) = 0.06
        _RimIntensity ("Rim Intensity", Range(0, 2)) = 0.55
        _AmbientLift ("Face Brightness", Range(0.75, 1.25)) = 0.94

        [Header(Outline)]
        _OutlineColor ("Outline Color", Color) = (0.20, 0.09, 0.11, 1)
        _OutlineWidth ("Outline Width (cm)", Range(0, 0.5)) = 0.042

        [Header(Lighting Influence)]
        _KeyLightTintAmount ("Key Light Tint Amount", Range(0, 1)) = 0.25
        _MinLightBrightness ("Min Face Brightness", Range(0.5, 1.2)) = 0.85
    }

    SubShader
    {
        Tags
        {
            "RenderType" = "Opaque"
            "RenderPipeline" = "UniversalPipeline"
            "Queue" = "Geometry+10"
        }

        Pass
        {
            Name "ForwardLit"
            Tags { "LightMode" = "UniversalForward" }
            Cull Off
            ZWrite On

            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE
            #pragma multi_compile _ _ADDITIONAL_LIGHTS
            #pragma multi_compile_fog

            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"

            struct Attributes
            {
                float4 positionOS : POSITION;
                float3 normalOS   : NORMAL;
                float2 uv         : TEXCOORD0;
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float3 positionWS : TEXCOORD0;
                float3 normalWS   : TEXCOORD1;
                float2 uv         : TEXCOORD2;
                float  fogFactor  : TEXCOORD3;
            };

            TEXTURE2D(_BaseMap);        SAMPLER(sampler_BaseMap);
            TEXTURE2D(_FaceShadowMap);  SAMPLER(sampler_FaceShadowMap);

            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST;
                float4 _BaseColor;
                float  _UseTextureSDF;
                float  _SDFReverseX;
                float4 _ShadowColor;
                float  _ShadowStrength;
                float  _ShadowThreshold;
                float  _ShadowSmooth;
                float4 _TerminatorColor;
                float  _TerminatorWidth;
                float  _HairShadowStrength;
                float4 _HeadForward;
                float4 _HeadRight;
                float4 _HeadUp;
                float4 _HeadCenter;
                float  _FaceRadius;
                float4 _RimColor;
                float  _RimThreshold;
                float  _RimSoftness;
                float  _RimIntensity;
                float  _AmbientLift;
                float4 _OutlineColor;
                float  _OutlineWidth;
                float  _KeyLightTintAmount;
                float  _MinLightBrightness;
            CBUFFER_END

            Varyings vert(Attributes IN)
            {
                Varyings OUT;
                VertexPositionInputs posInputs = GetVertexPositionInputs(IN.positionOS.xyz);
                VertexNormalInputs normInputs = GetVertexNormalInputs(IN.normalOS);
                OUT.positionCS = posInputs.positionCS;
                OUT.positionWS = posInputs.positionWS;
                OUT.normalWS = normInputs.normalWS;
                OUT.uv = TRANSFORM_TEX(IN.uv, _BaseMap);
                OUT.fogFactor = ComputeFogFactor(posInputs.positionCS.z);
                return OUT;
            }

            float3 BoostSaturation(float3 c, float sat)
            {
                float l = dot(c, float3(0.2126, 0.7152, 0.0722));
                return max(0.0, lerp(float3(l, l, l), c, sat));
            }

            // Clean UV-independent HoYoverse-inspired procedural SDF in head-local space.
            // Completely ignores noisy nose/nostril/eyelid triangles so zero zombie shadows occur.
            float EvalProceduralFaceShadow(float3 posWS, float3 lightDir, float3 headF, float3 headR, float3 headU, out float headLocalY)
            {
                float3 rel = posWS - _HeadCenter.xyz;
                float invR = 1.0 / max(_FaceRadius, 0.01);
                float x = dot(rel, headR) * invR;
                float y = dot(rel, headU) * invR;
                headLocalY = y;

                float3 lightXZ = lightDir - headU * dot(lightDir, headU);
                float lenXZ = length(lightXZ);
                float3 lDir = lenXZ > 1e-4 ? (lightXZ / lenXZ) : headF;

                float fDotL = dot(headF, lDir);
                float rDotL = dot(headR, lDir);

                float sideSign = (rDotL >= 0.0) ? 1.0 : -1.0;
                float xm = x * sideSign;

                // Sculpted anime cheek crescent + subtle brow contour + tapered chin
                float cheekCurve = 0.24 * exp(-pow((y + 0.14) * 1.45, 2.0));
                float browNotch  = -0.09 * exp(-pow((y - 0.32) * 2.8, 2.0));
                float chinTaper  = -0.16 * smoothstep(-0.30, -0.95, y);
                float sdfShape   = xm + cheekCurve + browNotch + chinTaper;

                float angle01 = clamp(fDotL * 0.5 + 0.5, 0.0, 1.0);
                float threshold = lerp(-0.85, 1.15, 1.0 - angle01) + _ShadowThreshold;

                return smoothstep(threshold - _ShadowSmooth, threshold + _ShadowSmooth, sdfShape);
            }

            half4 frag(Varyings IN, half facing : VFACE) : SV_Target
            {
                half4 tex = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, IN.uv) * _BaseColor;
                clip(tex.a - 0.15);

                Light mainLight = GetMainLight(TransformWorldToShadowCoord(IN.positionWS));
                float3 L = normalize(mainLight.direction);
                float3 N = normalize(IN.normalWS) * (facing >= 0 ? 1.0 : -1.0);
                float3 V = normalize(GetWorldSpaceViewDir(IN.positionWS));

                float3 headF = normalize(_HeadForward.xyz);
                float3 headR = normalize(_HeadRight.xyz);
                float3 headU = normalize(_HeadUp.xyz);

                float headY;
                float sdfLit = EvalProceduralFaceShadow(IN.positionWS, L, headF, headR, headU, headY);
                // Blend subtle soft 3D cheek/jaw normal shading with clean head-space SDF (never harsh nose shadows!)
                float soft3D = saturate(dot(N, L) * 0.5 + 0.5);
                float combinedLit = saturate(lerp(sdfLit, soft3D, 0.22));

                // Signature Genshin/Sakura-Rabbit forehead bangs shadow ONLY on upper brow/hairline
                float foreheadMask = smoothstep(0.12, 0.48, headY);
                float hairCast = lerp(1.0, lerp(1.0, mainLight.shadowAttenuation, _HairShadowStrength), foreheadMask);
                float litFactor = combinedLit * hairCast;

                // Radiant warm-peach lit anime skin calibrated for ACES (silky highlights, NEVER clipped white!)
                float3 litCol = BoostSaturation(tex.rgb, 1.06) * _AmbientLift * 0.86;
                float3 shadTint = lerp(float3(1, 1, 1), _ShadowColor.rgb, _ShadowStrength);
                float3 shadowCol = BoostSaturation(tex.rgb * shadTint, 1.18) * _AmbientLift * 0.72;

                // Subtle warm subsurface coral band right along the soft SDF terminator
                float edge = abs(litFactor - 0.5) * 2.0;
                float termBand = saturate(1.0 - edge / max(_TerminatorWidth * 5.0, 0.05));
                float3 col = lerp(shadowCol, litCol, litFactor);
                col = lerp(col, col * _TerminatorColor.rgb * 1.08, termBand * 0.25);

                // Subtle chin/neck underside grounding tint
                float chinAO = smoothstep(-0.38, -1.05, headY);
                col = lerp(col, col * lerp(float3(1, 1, 1), _ShadowColor.rgb, 0.32), chinAO * 0.32);

                // Crisp backlit silhouette rim ONLY at grazing edges
                float fresnel = 1.0 - saturate(dot(N, V));
                float rimMask = smoothstep(_RimThreshold - _RimSoftness, _RimThreshold + _RimSoftness, fresnel);
                float backFactor = saturate(0.28 + 0.72 * (1.0 - max(0.0, dot(headF, L))));
                col += _RimColor.rgb * rimMask * _RimIntensity * backFactor * 0.36;

                // Gentle mall neon light bounce + grazing edge rim from practical point lights
                #ifdef _ADDITIONAL_LIGHTS
                uint addCount = min(GetAdditionalLightsCount(), 4u);
                for (uint i = 0; i < addCount; i++)
                {
                    Light al = GetAdditionalLight(i, IN.positionWS);
                    float atten = saturate(al.distanceAttenuation * 0.22);
                    float softFill = saturate(dot(headF, al.direction) * 0.5 + 0.5) * 0.10;
                    float rimAdd = smoothstep(0.68, 0.90, fresnel) * saturate(dot(N, al.direction)) * 0.45;
                    col += al.color * atten * (softFill + rimAdd);
                }
                #endif

                col = MixFog(col, IN.fogFactor);
                return half4(col, tex.a);
            }
            ENDHLSL
        }

        Pass
        {
            Name "Outline"
            Tags { "LightMode" = "SRPDefaultUnlit" }
            Cull Front
            ZWrite On

            HLSLPROGRAM
            #pragma vertex vertOutline
            #pragma fragment fragOutline
            #pragma multi_compile_fog

            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"

            struct Attributes { float4 positionOS : POSITION; float3 normalOS : NORMAL; };
            struct Varyings { float4 positionCS : SV_POSITION; float fogFactor : TEXCOORD0; };

            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST; float4 _BaseColor; float _UseTextureSDF; float _SDFReverseX;
                float4 _ShadowColor; float _ShadowStrength; float _ShadowThreshold; float _ShadowSmooth;
                float4 _TerminatorColor; float _TerminatorWidth; float _HairShadowStrength;
                float4 _HeadForward; float4 _HeadRight; float4 _HeadUp; float4 _HeadCenter; float _FaceRadius;
                float4 _RimColor; float _RimThreshold; float _RimSoftness; float _RimIntensity; float _AmbientLift;
                float4 _OutlineColor; float _OutlineWidth; float _KeyLightTintAmount; float _MinLightBrightness;
            CBUFFER_END

            Varyings vertOutline(Attributes IN)
            {
                Varyings OUT;
                float3 posWS = TransformObjectToWorld(IN.positionOS.xyz);
                float3 normWS = normalize(TransformObjectToWorldNormal(IN.normalOS));
                float dist = distance(_WorldSpaceCameraPos, posWS);
                float scale = clamp(dist * 0.55, 0.55, 2.2);
                float3 extrudedWS = posWS + normWS * (_OutlineWidth * 0.01 * scale);
                OUT.positionCS = TransformWorldToHClip(extrudedWS);
                OUT.fogFactor = ComputeFogFactor(OUT.positionCS.z);
                return OUT;
            }

            half4 fragOutline(Varyings IN) : SV_Target
            {
                if (_OutlineWidth <= 0.0001) discard;
                float3 col = MixFog(_OutlineColor.rgb, IN.fogFactor);
                return half4(col, 1.0);
            }
            ENDHLSL
        }

        Pass
        {
            Name "ShadowCaster"
            Tags { "LightMode" = "ShadowCaster" }
            ZWrite On
            ZTest LEqual
            ColorMask 0
            Cull Off

            HLSLPROGRAM
            #pragma vertex ShadowPassVertex
            #pragma fragment ShadowPassFragment
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Shadows.hlsl"

            float3 _LightDirection;
            struct Attributes { float4 positionOS : POSITION; float3 normalOS : NORMAL; };
            struct Varyings { float4 positionCS : SV_POSITION; };

            Varyings ShadowPassVertex(Attributes IN)
            {
                Varyings OUT;
                float3 posWS = TransformObjectToWorld(IN.positionOS.xyz);
                float3 normWS = TransformObjectToWorldNormal(IN.normalOS);
                OUT.positionCS = TransformWorldToHClip(ApplyShadowBias(posWS, normWS, _LightDirection));
                return OUT;
            }

            half4 ShadowPassFragment(Varyings IN) : SV_Target { return 0; }
            ENDHLSL
        }

        Pass
        {
            Name "DepthOnly"
            Tags { "LightMode" = "DepthOnly" }
            ZWrite On
            ColorMask R
            Cull Off

            HLSLPROGRAM
            #pragma vertex DepthVert
            #pragma fragment DepthFrag
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"

            struct Attributes { float4 positionOS : POSITION; };
            struct Varyings { float4 positionCS : SV_POSITION; };

            Varyings DepthVert(Attributes IN)
            {
                Varyings OUT;
                OUT.positionCS = TransformObjectToHClip(IN.positionOS.xyz);
                return OUT;
            }

            half DepthFrag(Varyings IN) : SV_Target { return IN.positionCS.z; }
            ENDHLSL
        }

        Pass
        {
            Name "DepthNormals"
            Tags { "LightMode" = "DepthNormals" }
            ZWrite On
            Cull Off

            HLSLPROGRAM
            #pragma vertex DNVert
            #pragma fragment DNFrag
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"

            struct Attributes { float4 positionOS : POSITION; float3 normalOS : NORMAL; };
            struct Varyings { float4 positionCS : SV_POSITION; float3 normalWS : TEXCOORD0; };

            Varyings DNVert(Attributes IN)
            {
                Varyings OUT;
                OUT.positionCS = TransformObjectToHClip(IN.positionOS.xyz);
                OUT.normalWS = TransformObjectToWorldNormal(IN.normalOS);
                return OUT;
            }

            half4 DNFrag(Varyings IN, half facing : VFACE) : SV_Target
            {
                float3 nWS = normalize(IN.normalWS) * (facing >= 0 ? 1.0 : -1.0);
                return half4(NormalizeNormalPerPixel(nWS), 0.0);
            }
            ENDHLSL
        }
    }
    FallBack Off
}
