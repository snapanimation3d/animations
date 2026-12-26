Shader "AnimeStudio/AnimeToonFallback"
{
    Properties
    {
        [MainTexture] _BaseMap ("Base Map", 2D) = "white" {}
        [MainColor] _BaseColor ("Base Color", Color) = (1, 1, 1, 1)
        _ShadowColor ("Shadow Color", Color) = (0.76, 0.72, 0.84, 1)
        _ShadowBorder ("Shadow Border", Range(0, 1)) = 0.48
        _ShadowBlur ("Shadow Feather", Range(0.005, 0.3)) = 0.035
        _RimColor ("Rim Color", Color) = (1.0, 0.92, 0.86, 1)
        _RimThreshold ("Rim Threshold", Range(0, 1)) = 0.62
        _RimIntensity ("Rim Intensity", Range(0, 2)) = 0.42
        _SpecColor ("Spec Color", Color) = (1.0, 0.96, 0.92, 1)
        _SpecPower ("Spec Power", Range(8, 128)) = 48
        _SpecIntensity ("Spec Intensity", Range(0, 1)) = 0.18
        _OutlineColor ("Outline Color", Color) = (0.16, 0.10, 0.14, 1)
        _OutlineWidth ("Outline Width (cm)", Range(0, 0.5)) = 0.11
        _AlphaClip ("Alpha Clip", Range(0, 0.95)) = 0.0
    }

    SubShader
    {
        Tags { "RenderType"="Opaque" "RenderPipeline"="UniversalPipeline" }

        Pass
        {
            Name "ForwardLit"
            Tags { "LightMode"="UniversalForward" }
            Cull Off

            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE
            #pragma multi_compile _ _ADDITIONAL_LIGHTS
            #pragma multi_compile_fog

            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"

            struct Attributes { float4 positionOS : POSITION; float3 normalOS : NORMAL; float2 uv : TEXCOORD0; };
            struct Varyings { float4 positionCS : SV_POSITION; float3 positionWS : TEXCOORD0; float3 normalWS : TEXCOORD1; float2 uv : TEXCOORD2; float fog : TEXCOORD3; };

            TEXTURE2D(_BaseMap); SAMPLER(sampler_BaseMap);
            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST;
                float4 _BaseColor;
                float4 _ShadowColor;
                float _ShadowBorder;
                float _ShadowBlur;
                float4 _RimColor;
                float _RimThreshold;
                float _RimIntensity;
                float4 _SpecColor;
                float _SpecPower;
                float _SpecIntensity;
                float4 _OutlineColor;
                float _OutlineWidth;
                float _AlphaClip;
            CBUFFER_END

            Varyings vert(Attributes IN)
            {
                Varyings OUT;
                VertexPositionInputs pi = GetVertexPositionInputs(IN.positionOS.xyz);
                OUT.positionCS = pi.positionCS;
                OUT.positionWS = pi.positionWS;
                OUT.normalWS = TransformObjectToWorldNormal(IN.normalOS);
                OUT.uv = TRANSFORM_TEX(IN.uv, _BaseMap);
                OUT.fog = ComputeFogFactor(pi.positionCS.z);
                return OUT;
            }

            half4 frag(Varyings IN, half facing : VFACE) : SV_Target
            {
                half4 tex = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, IN.uv) * _BaseColor;
                if (_AlphaClip > 0.001) clip(tex.a - _AlphaClip);
                Light light = GetMainLight(TransformWorldToShadowCoord(IN.positionWS));
                float3 N = normalize(IN.normalWS) * (facing >= 0 ? 1.0 : -1.0);
                float3 L = normalize(light.direction);
                float3 V = normalize(GetWorldSpaceViewDir(IN.positionWS));
                float ndl = dot(N, L) * 0.5 + 0.5;
                float shade = smoothstep(_ShadowBorder - _ShadowBlur, _ShadowBorder + _ShadowBlur, ndl * lerp(0.55, 1.0, light.shadowAttenuation));
                float3 col = lerp(tex.rgb * _ShadowColor.rgb, tex.rgb * 1.05, shade);

                // Stepped anime specular band
                float3 H = normalize(L + V);
                float spec = smoothstep(0.5, 0.56, pow(max(0.0, dot(N, H)), _SpecPower));
                col += _SpecColor.rgb * spec * _SpecIntensity * shade;

                // Crisp rim light
                float rim = smoothstep(_RimThreshold - 0.06, _RimThreshold + 0.06, 1.0 - saturate(dot(N, V)));
                col += _RimColor.rgb * rim * _RimIntensity;

                col = MixFog(col, IN.fog);
                return half4(col, tex.a);
            }
            ENDHLSL
        }

        Pass
        {
            Name "Outline"
            Tags { "LightMode"="SRPDefaultUnlit" }
            Cull Front
            HLSLPROGRAM
            #pragma vertex vertO
            #pragma fragment fragO
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            struct Attributes { float4 positionOS : POSITION; float3 normalOS : NORMAL; };
            struct Varyings { float4 positionCS : SV_POSITION; };
            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST; float4 _BaseColor; float4 _ShadowColor; float _ShadowBorder; float _ShadowBlur;
                float4 _RimColor; float _RimThreshold; float _RimIntensity; float4 _SpecColor; float _SpecPower;
                float _SpecIntensity; float4 _OutlineColor; float _OutlineWidth; float _AlphaClip;
            CBUFFER_END
            Varyings vertO(Attributes IN)
            {
                Varyings OUT;
                float3 p = IN.positionOS.xyz + normalize(IN.normalOS) * (_OutlineWidth * 0.01);
                OUT.positionCS = TransformObjectToHClip(p);
                return OUT;
            }
            half4 fragO(Varyings IN) : SV_Target { if (_OutlineWidth <= 0.0001) discard; return half4(_OutlineColor.rgb, 1.0); }
            ENDHLSL
        }
    }
}
