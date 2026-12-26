Shader "AnimeStudio/AnimeToonPro"
{
    Properties
    {
        [MainTexture] _BaseMap ("Base Map", 2D) = "white" {}
        [MainColor] _BaseColor ("Base Color", Color) = (1, 1, 1, 1)
        _AlphaClip ("Alpha Clip", Range(0, 0.95)) = 0.0
        _AsUnlit ("Unlit Lift (for eyes/decals)", Range(0, 1)) = 0.0
        _BaseSaturation ("Base Saturation Boost", Range(0.8, 1.5)) = 1.06
        _ShadowSaturation ("Shadow Saturation Boost", Range(0.8, 1.6)) = 1.18

        [Header(Crisp 2D Anime Two Tone Cel)]
        _UseShadow ("Enable Cel Shadow", Float) = 1
        _ShadowColor ("1st Shadow Tint", Color) = (0.72, 0.64, 0.78, 1)
        _Shadow2ndColor ("2nd Deep Shadow Tint", Color) = (0.56, 0.48, 0.64, 1)
        _ShadowBorder ("1st Shadow Border", Range(0, 1)) = 0.46
        _ShadowBlur ("1st Shadow Feather", Range(0.004, 0.15)) = 0.016
        _Shadow2ndBorder ("2nd Shadow Border", Range(0, 1)) = 0.18
        _Shadow2ndBlur ("2nd Shadow Feather", Range(0.004, 0.15)) = 0.024
        _ShadowReceive ("Cast Shadow Influence", Range(0, 1)) = 0.20
        _TerminatorColor ("Subtle Warm Terminator", Color) = (1.0, 0.78, 0.72, 1)
        _TerminatorStrength ("Terminator Strength", Range(0, 0.5)) = 0.08

        [Header(Delicate Anime Hair Sheen and Metallic Specular)]
        [HDR] _SpecColor ("Specular Color", Color) = (1.0, 0.96, 0.92, 1)
        _SpecPower ("Specular Tightness", Range(8, 160)) = 64
        _SpecIntensity ("Specular Intensity", Range(0, 1.5)) = 0.14
        _HairAniso ("Delicate Hair Sheen Mode (0/1)", Float) = 0

        [Header(MatCap)]
        _UseMatCap ("Use MatCap", Float) = 0
        _MatCapTex ("MatCap Texture", 2D) = "black" {}
        [HDR] _MatCapColor ("MatCap Color", Color) = (1.1, 1.0, 0.9, 1)
        _MatCapBlend ("MatCap Strength", Range(0, 1.0)) = 0.25

        [Header(Crisp Sunlit Silhouette Rim)]
        [HDR] _RimColor ("Rim Color", Color) = (1.15, 1.08, 1.0, 1)
        _RimThreshold ("Rim Threshold", Range(0, 1)) = 0.74
        _RimSoftness ("Rim Feather", Range(0.01, 0.25)) = 0.04
        _RimIntensity ("Rim Intensity", Range(0, 1.5)) = 0.32

        [Header(Emission HDR)]
        [HDR] _EmissionColor ("Emission Color", Color) = (0, 0, 0, 1)

        [Header(Bold Clean Anime Ink Outline)]
        _OutlineColor ("Outline Color", Color) = (0.08, 0.04, 0.07, 1)
        _OutlineWidth ("Outline Width (cm)", Range(0, 0.6)) = 0.115
    }

    SubShader
    {
        Tags
        {
            "RenderType" = "Opaque"
            "RenderPipeline" = "UniversalPipeline"
            "Queue" = "Geometry"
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

            TEXTURE2D(_BaseMap);   SAMPLER(sampler_BaseMap);
            TEXTURE2D(_MatCapTex); SAMPLER(sampler_MatCapTex);

            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST;
                float4 _BaseColor;
                float  _AlphaClip;
                float  _AsUnlit;
                float  _BaseSaturation;
                float  _ShadowSaturation;
                float  _UseShadow;
                float4 _ShadowColor;
                float4 _Shadow2ndColor;
                float  _ShadowBorder;
                float  _ShadowBlur;
                float  _Shadow2ndBorder;
                float  _Shadow2ndBlur;
                float  _ShadowReceive;
                float4 _TerminatorColor;
                float  _TerminatorStrength;
                float4 _SpecColor;
                float  _SpecPower;
                float  _SpecIntensity;
                float  _HairAniso;
                float  _UseMatCap;
                float4 _MatCapColor;
                float  _MatCapBlend;
                float4 _RimColor;
                float  _RimThreshold;
                float  _RimSoftness;
                float  _RimIntensity;
                float4 _EmissionColor;
                float4 _OutlineColor;
                float  _OutlineWidth;
            CBUFFER_END

            Varyings vert(Attributes IN)
            {
                Varyings OUT;
                VertexPositionInputs pi = GetVertexPositionInputs(IN.positionOS.xyz);
                OUT.positionCS = pi.positionCS;
                OUT.positionWS = pi.positionWS;
                OUT.normalWS = TransformObjectToWorldNormal(IN.normalOS);
                OUT.uv = TRANSFORM_TEX(IN.uv, _BaseMap);
                OUT.fogFactor = ComputeFogFactor(pi.positionCS.z);
                return OUT;
            }

            float3 BoostSat(float3 c, float sat)
            {
                float l = dot(c, float3(0.2126, 0.7152, 0.0722));
                return max(0.0, lerp(float3(l, l, l), c, sat));
            }

            half4 frag(Varyings IN, half facing : VFACE) : SV_Target
            {
                half4 tex = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, IN.uv) * _BaseColor;
                if (_AlphaClip > 0.001) clip(tex.a - _AlphaClip);

                // Preserve true rich texture colors without chalky over-brightening
                float3 baseCol = BoostSat(tex.rgb, _BaseSaturation);
                float3 N = normalize(IN.normalWS) * (facing >= 0 ? 1.0 : -1.0);
                float3 V = normalize(GetWorldSpaceViewDir(IN.positionWS));
                Light mainLight = GetMainLight(TransformWorldToShadowCoord(IN.positionWS));
                float3 L = normalize(mainLight.direction);

                float3 col = baseCol;

                if (_UseShadow > 0.5)
                {
                    // Smooth Sakura Rabbit 3D form shading + crisp two-tone anime cel ramp (prevents flat blown-out paper-white skin/cloth under ACES!)
                    float ndl = dot(N, L) * 0.5 + 0.5;
                    float shadowAtten = lerp(1.0, mainLight.shadowAttenuation, _ShadowReceive);
                    float litMetric = ndl * shadowAtten;

                    float step1 = smoothstep(_ShadowBorder - _ShadowBlur, _ShadowBorder + _ShadowBlur, litMetric);
                    float step2 = smoothstep(_Shadow2ndBorder - _Shadow2ndBlur, _Shadow2ndBorder + _Shadow2ndBlur, litMetric);

                    // Energy-conserving linear reflectance (0.82 ceiling) + gentle cylindrical 3D form rolloff so skin & white socks look sculpted, never clipped!
                    float softForm = lerp(0.84, 1.00, smoothstep(0.12, 0.92, ndl));
                    float3 deepShad = BoostSat(baseCol * _Shadow2ndColor.rgb, _ShadowSaturation) * 0.80;
                    float3 midShad  = BoostSat(baseCol * _ShadowColor.rgb, _ShadowSaturation * 0.96) * 0.82;
                    float3 litCol   = baseCol * softForm * 0.82;

                    float3 cel = lerp(deepShad, midShad, step2);
                    cel = lerp(cel, litCol, step1);

                    // Subtle warm terminator edge
                    float edge = saturate(1.0 - abs(step1 - 0.5) * 5.0);
                    cel = lerp(cel, cel * _TerminatorColor.rgb * 1.10, edge * _TerminatorStrength);

                    col = lerp(cel, baseCol * 0.86, _AsUnlit);

                    // Delicate, natural HoYoverse hair sheen (tinted by base hair color — NEVER chalky white stripes!)
                    float3 H = normalize(L + V);
                    if (_HairAniso > 0.5 && _SpecIntensity > 0.001)
                    {
                        float3 viewN = normalize(TransformWorldToViewDir(N));
                        float ribbon = exp(-pow((viewN.y - 0.30) * 11.0, 2.0));
                        float viewGate = smoothstep(0.35, 0.72, saturate(dot(N, V)));
                        float specStep = smoothstep(0.45, 0.62, ribbon * viewGate) * step1;
                        // Tint highlight by hair albedo so chestnut/plum hair gets rich satin sheen, never white chalk!
                        float3 hairTint = lerp(baseCol * 1.6 + 0.08, _SpecColor.rgb, 0.32);
                        col += hairTint * specStep * _SpecIntensity;
                    }
                    else if (_SpecIntensity > 0.001)
                    {
                        float spec = smoothstep(0.48, 0.56, pow(max(0.0, dot(N, H)), _SpecPower));
                        col += _SpecColor.rgb * spec * _SpecIntensity * step1;
                    }
                }

                // Subtle MatCap ONLY for metallic/glossy ornaments
                if (_UseMatCap > 0.5)
                {
                    float3 viewN = normalize(TransformWorldToViewDir(N));
                    float2 mcUV = viewN.xy * 0.48 + 0.5;
                    float3 mc = SAMPLE_TEXTURE2D(_MatCapTex, sampler_MatCapTex, mcUV).rgb;
                    col += mc * _MatCapColor.rgb * _MatCapBlend * 0.35;
                }

                // Razor-thin sunlit anime silhouette rim ONLY on light-facing outer grazing edge
                float fresnel = 1.0 - saturate(dot(N, V));
                float rimMask = smoothstep(_RimThreshold - _RimSoftness, _RimThreshold + _RimSoftness, fresnel);
                float lightSide = smoothstep(0.10, 0.55, dot(N, L) * 0.5 + 0.5);
                col += _RimColor.rgb * rimMask * lightSide * _RimIntensity * 0.45;

                col += _EmissionColor.rgb * baseCol;
                col = MixFog(col, IN.fogFactor);
                return half4(col, tex.a);
            }
            ENDHLSL
        }

        // Bold, crisp Attack-on-Titan / 2D anime dark ink outline
        Pass
        {
            Name "Outline"
            Tags { "LightMode" = "SRPDefaultUnlit" }
            Cull Front
            ZWrite On

            HLSLPROGRAM
            #pragma vertex vertO
            #pragma fragment fragO
            #pragma multi_compile_fog

            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"

            struct Attributes { float4 positionOS : POSITION; float3 normalOS : NORMAL; float2 uv : TEXCOORD0; };
            struct Varyings { float4 positionCS : SV_POSITION; float2 uv : TEXCOORD0; float fogFactor : TEXCOORD1; };

            TEXTURE2D(_BaseMap); SAMPLER(sampler_BaseMap);

            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST; float4 _BaseColor; float _AlphaClip; float _AsUnlit;
                float _BaseSaturation; float _ShadowSaturation;
                float _UseShadow; float4 _ShadowColor; float4 _Shadow2ndColor;
                float _ShadowBorder; float _ShadowBlur; float _Shadow2ndBorder; float _Shadow2ndBlur;
                float _ShadowReceive; float4 _TerminatorColor; float _TerminatorStrength;
                float4 _SpecColor; float _SpecPower; float _SpecIntensity; float _HairAniso;
                float _UseMatCap; float4 _MatCapColor; float _MatCapBlend;
                float4 _RimColor; float _RimThreshold; float _RimSoftness; float _RimIntensity;
                float4 _EmissionColor; float4 _OutlineColor; float _OutlineWidth;
            CBUFFER_END

            Varyings vertO(Attributes IN)
            {
                Varyings OUT;
                float3 posWS = TransformObjectToWorld(IN.positionOS.xyz);
                float3 normWS = normalize(TransformObjectToWorldNormal(IN.normalOS));
                float dist = distance(_WorldSpaceCameraPos, posWS);
                // World-space extrusion immune to PMX root scale: bold crisp 2D AoT-S1 / Sakura Rabbit ink!
                float scale = clamp(dist * 0.55, 0.55, 2.2);
                float3 extrudedWS = posWS + normWS * (_OutlineWidth * 0.01 * scale);
                OUT.positionCS = TransformWorldToHClip(extrudedWS);
                OUT.uv = TRANSFORM_TEX(IN.uv, _BaseMap);
                OUT.fogFactor = ComputeFogFactor(OUT.positionCS.z);
                return OUT;
            }

            half4 fragO(Varyings IN) : SV_Target
            {
                if (_OutlineWidth <= 0.0001) discard;
                half4 tex = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, IN.uv) * _BaseColor;
                if (_AlphaClip > 0.001) clip(tex.a - _AlphaClip);
                float3 ink = lerp(_OutlineColor.rgb, _OutlineColor.rgb * tex.rgb * 1.2, 0.20);
                ink = MixFog(ink, IN.fogFactor);
                return half4(ink, 1.0);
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
            #pragma vertex ShadowVert
            #pragma fragment ShadowFrag
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Shadows.hlsl"

            float3 _LightDirection;
            TEXTURE2D(_BaseMap); SAMPLER(sampler_BaseMap);
            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST; float4 _BaseColor; float _AlphaClip; float _AsUnlit;
                float _BaseSaturation; float _ShadowSaturation;
                float _UseShadow; float4 _ShadowColor; float4 _Shadow2ndColor;
                float _ShadowBorder; float _ShadowBlur; float _Shadow2ndBorder; float _Shadow2ndBlur;
                float _ShadowReceive; float4 _TerminatorColor; float _TerminatorStrength;
                float4 _SpecColor; float _SpecPower; float _SpecIntensity; float _HairAniso;
                float _UseMatCap; float4 _MatCapColor; float _MatCapBlend;
                float4 _RimColor; float _RimThreshold; float _RimSoftness; float _RimIntensity;
                float4 _EmissionColor; float4 _OutlineColor; float _OutlineWidth;
            CBUFFER_END

            struct Attributes { float4 positionOS : POSITION; float3 normalOS : NORMAL; float2 uv : TEXCOORD0; };
            struct Varyings { float4 positionCS : SV_POSITION; float2 uv : TEXCOORD0; };

            Varyings ShadowVert(Attributes IN)
            {
                Varyings OUT;
                float3 posWS = TransformObjectToWorld(IN.positionOS.xyz);
                float3 normWS = TransformObjectToWorldNormal(IN.normalOS);
                OUT.positionCS = TransformWorldToHClip(ApplyShadowBias(posWS, normWS, _LightDirection));
                OUT.uv = TRANSFORM_TEX(IN.uv, _BaseMap);
                return OUT;
            }

            half4 ShadowFrag(Varyings IN) : SV_Target
            {
                if (_AlphaClip > 0.001)
                {
                    half a = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, IN.uv).a * _BaseColor.a;
                    clip(a - _AlphaClip);
                }
                return 0;
            }
            ENDHLSL
        }

        // DepthOnly pass so URP Bokeh DOF and SSAO read exact pixel depth on anime characters!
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

            TEXTURE2D(_BaseMap); SAMPLER(sampler_BaseMap);
            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST; float4 _BaseColor; float _AlphaClip; float _AsUnlit;
                float _BaseSaturation; float _ShadowSaturation;
                float _UseShadow; float4 _ShadowColor; float4 _Shadow2ndColor;
                float _ShadowBorder; float _ShadowBlur; float _Shadow2ndBorder; float _Shadow2ndBlur;
                float _ShadowReceive; float4 _TerminatorColor; float _TerminatorStrength;
                float4 _SpecColor; float _SpecPower; float _SpecIntensity; float _HairAniso;
                float _UseMatCap; float4 _MatCapColor; float _MatCapBlend;
                float4 _RimColor; float _RimThreshold; float _RimSoftness; float _RimIntensity;
                float4 _EmissionColor; float4 _OutlineColor; float _OutlineWidth;
            CBUFFER_END

            struct Attributes { float4 positionOS : POSITION; float2 uv : TEXCOORD0; };
            struct Varyings { float4 positionCS : SV_POSITION; float2 uv : TEXCOORD0; };

            Varyings DepthVert(Attributes IN)
            {
                Varyings OUT;
                OUT.positionCS = TransformObjectToHClip(IN.positionOS.xyz);
                OUT.uv = TRANSFORM_TEX(IN.uv, _BaseMap);
                return OUT;
            }

            half DepthFrag(Varyings IN) : SV_Target
            {
                if (_AlphaClip > 0.001)
                {
                    half a = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, IN.uv).a * _BaseColor.a;
                    clip(a - _AlphaClip);
                }
                return IN.positionCS.z;
            }
            ENDHLSL
        }

        // DepthNormals pass so URP SSAO renders crisp dark contact shadows under shoes, limbs & fallen poses!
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

            TEXTURE2D(_BaseMap); SAMPLER(sampler_BaseMap);
            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST; float4 _BaseColor; float _AlphaClip; float _AsUnlit;
                float _BaseSaturation; float _ShadowSaturation;
                float _UseShadow; float4 _ShadowColor; float4 _Shadow2ndColor;
                float _ShadowBorder; float _ShadowBlur; float _Shadow2ndBorder; float _Shadow2ndBlur;
                float _ShadowReceive; float4 _TerminatorColor; float _TerminatorStrength;
                float4 _SpecColor; float _SpecPower; float _SpecIntensity; float _HairAniso;
                float _UseMatCap; float4 _MatCapColor; float _MatCapBlend;
                float4 _RimColor; float _RimThreshold; float _RimSoftness; float _RimIntensity;
                float4 _EmissionColor; float4 _OutlineColor; float _OutlineWidth;
            CBUFFER_END

            struct Attributes { float4 positionOS : POSITION; float3 normalOS : NORMAL; float2 uv : TEXCOORD0; };
            struct Varyings { float4 positionCS : SV_POSITION; float3 normalWS : TEXCOORD0; float2 uv : TEXCOORD1; };

            Varyings DNVert(Attributes IN)
            {
                Varyings OUT;
                OUT.positionCS = TransformObjectToHClip(IN.positionOS.xyz);
                OUT.normalWS = TransformObjectToWorldNormal(IN.normalOS);
                OUT.uv = TRANSFORM_TEX(IN.uv, _BaseMap);
                return OUT;
            }

            half4 DNFrag(Varyings IN, half facing : VFACE) : SV_Target
            {
                if (_AlphaClip > 0.001)
                {
                    half a = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, IN.uv).a * _BaseColor.a;
                    clip(a - _AlphaClip);
                }
                float3 nWS = normalize(IN.normalWS) * (facing >= 0 ? 1.0 : -1.0);
                return half4(NormalizeNormalPerPixel(nWS), 0.0);
            }
            ENDHLSL
        }
    }
    FallBack Off
}
