Shader "AnimeStudio/WitnessPlanarFloor"
{
    Properties
    {
        [MainTexture] _BaseMap ("Base Map", 2D) = "white" {}
        [MainColor] _BaseColor ("Base Color", Color) = (0.34, 0.37, 0.48, 1)
        _BumpMap ("Normal Map", 2D) = "bump" {}
        _BumpScale ("Normal Strength", Range(0, 2)) = 0.60
        _OcclusionMap ("Occlusion Map", 2D) = "white" {}
        _OcclusionStrength ("Occlusion Strength", Range(0, 1)) = 0.45
        _SmoothnessMap ("Roughness/Smoothness Map (A=Smooth)", 2D) = "white" {}
        _Smoothness ("Glossiness", Range(0, 1)) = 0.88
        _ReflectionStrength ("Planar Reflection Strength", Range(0, 1.5)) = 0.82
        _ReflectionBlurLod ("Planar Reflection Mip Blur", Range(0, 5)) = 1.65
        _NormalDistort ("Reflection Normal Distortion", Range(0, 0.08)) = 0.016
        _FresnelPower ("Fresnel Power", Range(0.5, 6)) = 2.6
        _FresnelMin ("Fresnel Base Mirror", Range(0, 0.8)) = 0.24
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
            Cull Back
            ZWrite On

            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE
            #pragma multi_compile _ _ADDITIONAL_LIGHTS_VERTEX _ADDITIONAL_LIGHTS
            #pragma multi_compile _ _FORWARD_PLUS
            #pragma multi_compile _ _SHADOWS_SOFT
            #pragma multi_compile_fragment _ _SCREEN_SPACE_OCCLUSION
            #pragma multi_compile_fog

            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"

            struct Attributes
            {
                float4 positionOS : POSITION;
                float3 normalOS   : NORMAL;
                float4 tangentOS  : TANGENT;
                float2 uv         : TEXCOORD0;
            };

            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float3 positionWS : TEXCOORD0;
                float3 normalWS   : TEXCOORD1;
                float4 tangentWS  : TEXCOORD2;
                float2 uv         : TEXCOORD3;
                float4 screenPos  : TEXCOORD4;
                float  fogFactor  : TEXCOORD5;
            };

            TEXTURE2D(_BaseMap);             SAMPLER(sampler_BaseMap);
            TEXTURE2D(_BumpMap);             SAMPLER(sampler_BumpMap);
            TEXTURE2D(_OcclusionMap);        SAMPLER(sampler_OcclusionMap);
            TEXTURE2D(_SmoothnessMap);       SAMPLER(sampler_SmoothnessMap);
            TEXTURE2D(_PlanarReflectionTex); SAMPLER(sampler_PlanarReflectionTex);
            float _PlanarReflectionEnabled;
            float _PlanarFloorY;

            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST;
                float4 _BaseColor;
                float  _BumpScale;
                float  _OcclusionStrength;
                float  _Smoothness;
                float  _ReflectionStrength;
                float  _ReflectionBlurLod;
                float  _NormalDistort;
                float  _FresnelPower;
                float  _FresnelMin;
            CBUFFER_END

            Varyings vert(Attributes IN)
            {
                Varyings OUT;
                VertexPositionInputs pi = GetVertexPositionInputs(IN.positionOS.xyz);
                VertexNormalInputs ni = GetVertexNormalInputs(IN.normalOS, IN.tangentOS);
                OUT.positionCS = pi.positionCS;
                OUT.positionWS = pi.positionWS;
                OUT.normalWS = ni.normalWS;
                OUT.tangentWS = float4(ni.tangentWS, IN.tangentOS.w);
                OUT.uv = TRANSFORM_TEX(IN.uv, _BaseMap);
                OUT.screenPos = ComputeScreenPos(pi.positionCS);
                OUT.fogFactor = ComputeFogFactor(pi.positionCS.z);
                return OUT;
            }

            half4 frag(Varyings IN) : SV_Target
            {
                float4 baseSample = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, IN.uv);
                float3 albedo = baseSample.rgb * _BaseColor.rgb;

                // Tile normal map (micro-bevels & stone grain)
                float3 normalTS = UnpackNormalScale(SAMPLE_TEXTURE2D(_BumpMap, sampler_BumpMap, IN.uv), _BumpScale);
                float3 nW = normalize(IN.normalWS);
                float3 tW = normalize(IN.tangentWS.xyz);
                float3 bW = cross(nW, tW) * IN.tangentWS.w;
                float3 N = normalize(tW * normalTS.x + bW * normalTS.y + nW * normalTS.z);

                float aoRaw = SAMPLE_TEXTURE2D(_OcclusionMap, sampler_OcclusionMap, IN.uv).r;
                float ao = lerp(1.0, aoRaw, _OcclusionStrength);
                float smoothSample = SAMPLE_TEXTURE2D(_SmoothnessMap, sampler_SmoothnessMap, IN.uv).a;
                float smoothness = saturate(smoothSample * _Smoothness);

                float3 V = normalize(GetWorldSpaceViewDir(IN.positionWS));
                float ndv = saturate(dot(N, V));

                float2 scrUV = IN.screenPos.xy / max(1e-5, IN.screenPos.w);
                float ssaoDirect = 1.0;
                float ssaoIndirect = 1.0;
                #if defined(_SCREEN_SPACE_OCCLUSION)
                    AmbientOcclusionFactor aoFactor = GetScreenSpaceAmbientOcclusion(scrUV);
                    ssaoDirect = aoFactor.directAmbientOcclusion;
                    ssaoIndirect = aoFactor.indirectAmbientOcclusion;
                #endif

                // Direct lighting (Main directional + ALL Forward+ neon bounce & pendant lights!)
                float4 shadowCoord = TransformWorldToShadowCoord(IN.positionWS);
                Light mainLight = GetMainLight(shadowCoord);
                float3 diffuseLight = SampleSH(N) * ao * ssaoIndirect;
                float3 specLight = float3(0, 0, 0);

                // Main light contribution
                {
                    float ndl = saturate(dot(N, mainLight.direction));
                    float atten = mainLight.distanceAttenuation * mainLight.shadowAttenuation * ssaoDirect;
                    diffuseLight += mainLight.color * (ndl * atten);
                    float3 H = normalize(mainLight.direction + V);
                    float specPow = exp2(4.0 + smoothness * 7.0);
                    specLight += mainLight.color * (pow(saturate(dot(N, H)), specPow) * atten * 0.25 * smoothness);
                }

                // Additional lights (Forward+ / Forward loop)
                InputData inputData = (InputData)0;
                inputData.positionWS = IN.positionWS;
                inputData.normalizedScreenSpaceUV = GetNormalizedScreenSpaceUV(IN.positionCS);
                uint pixelLightCount = GetAdditionalLightsCount();
                LIGHT_LOOP_BEGIN(pixelLightCount)
                    Light light = GetAdditionalLight(lightIndex, IN.positionWS, half4(1,1,1,1));
                    float ndl = saturate(dot(N, light.direction));
                    float atten = light.distanceAttenuation * light.shadowAttenuation * lerp(0.55, 1.0, ssaoDirect);
                    diffuseLight += light.color * (ndl * atten);
                    float3 H = normalize(light.direction + V);
                    float specPow = exp2(3.5 + smoothness * 6.5);
                    specLight += light.color * (pow(saturate(dot(N, H)), specPow) * atten * 0.16 * smoothness);
                LIGHT_LOOP_END

                float3 litBase = albedo * diffuseLight * ao + specLight;

                // Real-time Diffused Wet Granite Planar Floor Reflection (grounded with SSAO contact occlusion!)
                float3 finalCol = litBase;
                if (_PlanarReflectionEnabled > 0.5 && abs(IN.positionWS.y - _PlanarFloorY) < 0.35 && nW.y > 0.7)
                {
                    float2 distUV = saturate(scrUV + float2(normalTS.x, normalTS.y) * _NormalDistort);
                    float coatGloss = lerp(0.50, 0.94, smoothstep(0.05, 0.45, smoothSample));
                    float mipLod = _ReflectionBlurLod + (1.0 - coatGloss) * 2.2;
                    float3 refl = SAMPLE_TEXTURE2D_LOD(_PlanarReflectionTex, sampler_PlanarReflectionTex, distUV, mipLod).rgb;
                    float fresnel = lerp(_FresnelMin, 1.0, pow(1.0 - ndv, _FresnelPower));
                    float reflWeight = saturate(fresnel * _ReflectionStrength * coatGloss * lerp(0.45, 1.0, ao) * ssaoIndirect);
                    finalCol = litBase * (1.0 - reflWeight * 0.35) + refl * (reflWeight * 0.90);
                }
                // Extra crisp grounded contact darkening under shoes/legs/props (eliminates any floating look!)
                finalCol *= lerp(0.48, 1.0, ssaoIndirect);

                finalCol = MixFog(finalCol, IN.fogFactor);
                return half4(finalCol, 1.0);
            }
            ENDHLSL
        }

        Pass
        {
            Name "DepthOnly"
            Tags { "LightMode" = "DepthOnly" }
            ZWrite On
            ColorMask R
            Cull Back

            HLSLPROGRAM
            #pragma vertex vertD
            #pragma fragment fragD
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            struct Attributes { float4 positionOS : POSITION; };
            struct Varyings { float4 positionCS : SV_POSITION; };
            Varyings vertD(Attributes IN) { Varyings OUT; OUT.positionCS = TransformObjectToHClip(IN.positionOS.xyz); return OUT; }
            half fragD(Varyings IN) : SV_TARGET { return 0; }
            ENDHLSL
        }

        Pass
        {
            Name "DepthNormals"
            Tags { "LightMode" = "DepthNormals" }
            ZWrite On
            Cull Back

            HLSLPROGRAM
            #pragma vertex vertDN
            #pragma fragment fragDN
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            struct Attributes { float4 positionOS : POSITION; float3 normalOS : NORMAL; };
            struct Varyings { float4 positionCS : SV_POSITION; float3 normalWS : TEXCOORD0; };
            Varyings vertDN(Attributes IN)
            {
                Varyings OUT;
                OUT.positionCS = TransformObjectToHClip(IN.positionOS.xyz);
                OUT.normalWS = TransformObjectToWorldNormal(IN.normalOS);
                return OUT;
            }
            half4 fragDN(Varyings IN) : SV_TARGET { return half4(normalize(IN.normalWS), 0.0); }
            ENDHLSL
        }
    }
}
