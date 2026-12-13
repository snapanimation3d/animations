"""Studio Local Text-to-3D-Motion Generator (Tencent HY-Motion-1.0-Lite on 12 GB RTX 4080!).

Uses sequential GPU/CPU encoder offloading + 4-bit NF4 Qwen3-8B so the full SOTA Flow-Matching DiT
runs cleanly in ~5.8 GB peak VRAM on Windows (RTX 4080 Laptop 12 GB) and outputs SMPL `.npz` files
directly consumable by `blender_studio.mocap_retarget.load_retargeted_clip()` with ZERO FBX SDK!

Usage:
  python blender_studio/generate_motion.py ^
    --prompt "A person stubs their right toe, hops twice on their left foot holding their right foot, then sits down on the floor rubbing their sore right foot." ^
    --duration 5.0 --seeds 42,101,202 --out assets/animations/generated/b7a_toe_hop_sit
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import sys
from pathlib import Path

import numpy as np
import torch
import yaml

STUDIO_ROOT = Path(__file__).resolve().parent.parent
HY_ROOT = STUDIO_ROOT / "tools" / "HY-Motion-1.0"
CKPTS_ROOT = HY_ROOT / "ckpts"


def _find_subseq(seq: list[int], sub: list[int]) -> int:
    for i in range(0, len(seq) - len(sub) + 1):
        if seq[i : i + len(sub)] == sub:
            return i
    return -1


@torch.no_grad()
def encode_prompts_low_vram(
    prompts: list[str],
    *,
    qwen_dir: Path,
    clip_dir: Path,
    max_length_llm: int = 512,
    device: str = "cuda:0",
) -> list[dict[str, torch.Tensor]]:
    """Sequentially load 4-bit Qwen3-8B -> encode -> free VRAM -> load CLIP -> encode -> free VRAM.

    Peak VRAM stays ~5.8 GB (comfortably fits on 12 GB RTX 4080 Laptop GPU!).
    """
    sys.path.insert(0, str(HY_ROOT))
    from transformers import AutoModelForCausalLM, AutoTokenizer, CLIPTextModel, CLIPTokenizer
    from hymotion.network.text_encoders.model_constants import PROMPT_TEMPLATE_ENCODE_HUMAN_MOTION

    template = [
        {"role": "system", "content": f"{PROMPT_TEMPLATE_ENCODE_HUMAN_MOTION}"},
        {"role": "user", "content": "{}"},
    ]

    # ---- Stage 1: Qwen3-8B (4-bit NF4 -> ~5.8 GB VRAM!) ----
    print(f"[generate_motion] Stage 1/3: Encoding {len(prompts)} prompt(s) with Qwen3-8B ({qwen_dir.name})...", flush=True)
    tok = AutoTokenizer.from_pretrained(str(qwen_dir), padding_side="right", local_files_only=True)
    llm = AutoModelForCausalLM.from_pretrained(
        str(qwen_dir),
        device_map="auto",
        low_cpu_mem_usage=True,
        local_files_only=True,
    )
    llm.eval().requires_grad_(False)
    llm_dev = next(llm.parameters()).device

    # Compute exact HY-Motion crop_start using <BOC> marker
    marker = "<BOC>"
    m_msgs = [
        {"role": "system", "content": template[0]["content"]},
        {"role": "user", "content": marker},
    ]
    m_str = tok.apply_chat_template(m_msgs, tokenize=False, add_generation_prompt=False, enable_thinking=False)
    full_ids = tok(m_str, return_tensors="pt", add_special_tokens=True)["input_ids"][0].tolist()
    marker_ids = tok(marker, return_tensors="pt", add_special_tokens=False)["input_ids"][0].tolist()
    pos = _find_subseq(full_ids, marker_ids)
    crop_start = pos if pos >= 0 else max(0, len(full_ids) - 1)
    max_len_full = max_length_llm + crop_start

    ctxt_list: list[tuple[torch.Tensor, torch.Tensor]] = []
    for p in prompts:
        msgs = [
            {"role": "system", "content": template[0]["content"]},
            {"role": "user", "content": p},
        ]
        s = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=False, enable_thinking=False)
        enc = tok(
            [s],
            truncation=True,
            max_length=max_len_full,
            padding="max_length",
            return_attention_mask=True,
            return_tensors="pt",
        )
        out = llm(
            input_ids=enc["input_ids"].to(llm_dev),
            attention_mask=enc["attention_mask"].to(llm_dev),
            output_hidden_states=True,
        )
        ctxt_raw = out.hidden_states[-1][:, crop_start : crop_start + max_length_llm].contiguous().float().cpu()
        ctxt_len = (enc["attention_mask"].sum(dim=-1) - crop_start).clamp(min=0, max=max_length_llm).long().cpu()
        ctxt_list.append((ctxt_raw, ctxt_len))

    del llm, tok
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    # ---- Stage 2: CLIP ViT-L/14 (~0.8 GB VRAM!) ----
    print(f"[generate_motion] Stage 2/3: Encoding CLIP sentence embeddings ({clip_dir.name})...", flush=True)
    ctok = CLIPTokenizer.from_pretrained(str(clip_dir), max_length=77, local_files_only=True)
    clip = CLIPTextModel.from_pretrained(str(clip_dir), local_files_only=True).eval().requires_grad_(False).to(device)
    vtxt_list: list[torch.Tensor] = []
    for p in prompts:
        enc = ctok([p], truncation=True, max_length=77, padding=True, return_tensors="pt")
        out = clip(input_ids=enc["input_ids"].to(device), attention_mask=enc["attention_mask"].to(device))
        vtxt_list.append(out.pooler_output.unsqueeze(1).float().cpu())

    del clip, ctok
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    return [
        {
            "text_vec_raw": vtxt_list[i],
            "text_ctxt_raw": ctxt_list[i][0],
            "text_ctxt_raw_length": ctxt_list[i][1],
        }
        for i in range(len(prompts))
    ]


@torch.no_grad()
def generate_motions(
    tasks: list[dict],
    *,
    model_dir: Path,
    qwen_dir: Path,
    clip_dir: Path,
    cfg_scale: float = 5.0,
    validation_steps: int | None = None,
    device: str = "cuda:0",
) -> list[Path]:
    """Run HY-Motion-1.0-Lite sequentially on 12 GB GPU and save clean SMPL `.npz` files."""
    if not HY_ROOT.exists():
        raise FileNotFoundError(f"HY-Motion-1.0 repo missing at {HY_ROOT}")
    cfg_path = model_dir / "config.yml"
    ckpt_path = model_dir / "latest.ckpt"
    if not cfg_path.exists() or not ckpt_path.exists():
        raise FileNotFoundError(f"HY-Motion weights missing in {model_dir} (expected config.yml & latest.ckpt)")

    prompts = [t["prompt"] for t in tasks]
    encoded = encode_prompts_low_vram(prompts, qwen_dir=qwen_dir, clip_dir=clip_dir, device=device)

    # ---- Stage 3: HY-Motion DiT (~1.8 GB VRAM for Lite!) ----
    print(f"[generate_motion] Stage 3/3: Loading HY-Motion DiT ({model_dir.name}) on {device}...", flush=True)
    orig_cwd = os.getcwd()
    os.chdir(str(HY_ROOT))
    sys.path.insert(0, str(HY_ROOT))
    try:
        from hymotion.utils.loaders import load_object
        from hymotion.utils.geometry import rot6d_to_rotation_matrix, rotation_matrix_to_angle_axis

        with open(cfg_path, "r", encoding="utf-8") as f:
            cfg = yaml.load(f, Loader=yaml.FullLoader)

        pipeline = load_object(
            cfg["train_pipeline"],
            cfg["train_pipeline_args"],
            network_module=cfg["network_module"],
            network_module_args=cfg["network_module_args"],
        )
        pipeline.load_in_demo(str(ckpt_path), build_text_encoder=False, allow_empty_ckpt=False)
        pipeline.to(torch.device(device))
        pipeline.eval()
        if validation_steps is not None:
            pipeline.validation_steps = int(validation_steps)

        saved_paths: list[Path] = []
        for idx, task in enumerate(tasks):
            prompt = task["prompt"]
            duration = float(task.get("duration", 5.0))
            seeds = [int(s) for s in task.get("seeds", [42])]
            out_prefix = Path(task["out"])
            if not out_prefix.is_absolute():
                out_prefix = STUDIO_ROOT / out_prefix
            out_prefix.parent.mkdir(parents=True, exist_ok=True)

            hd_cpu = encoded[idx]
            for seed in seeds:
                print(
                    f"[generate_motion] Generating seed={seed}, dur={duration:.2f}s -> {out_prefix.name}_s{seed}.npz ...",
                    flush=True,
                )
                hd = {k: v.to(device) for k, v in hd_cpu.items()}
                out = pipeline.generate(
                    prompt,
                    [seed],
                    duration,
                    cfg_scale=cfg_scale,
                    use_special_game_feat=False,
                    hidden_state_dict=hd,
                )
                rot6d = out["rot6d"][0]  # (L, J, 6)
                transl = out["transl"][0]  # (L, 3)
                rotmat = rot6d_to_rotation_matrix(rot6d[:, :22, :])  # (L, 22, 3, 3)
                poses_aa = rotation_matrix_to_angle_axis(rotmat.reshape(-1, 3, 3)).reshape(-1, 22, 3)

                out_npz = out_prefix.parent / f"{out_prefix.stem}_s{seed}.npz"
                np.savez_compressed(
                    str(out_npz),
                    poses=poses_aa.cpu().numpy().astype(np.float32),
                    rot6d=rot6d[:, :22, :].cpu().numpy().astype(np.float32),
                    transl=transl.cpu().numpy().astype(np.float32),
                    fps=np.array(float(getattr(pipeline, "output_mesh_fps", 30.0)), dtype=np.float32),
                    coord_sys=np.array("y_up"),
                    prompt=np.array(prompt),
                    seed=np.array(seed, dtype=np.int32),
                )
                saved_paths.append(out_npz)
                print(
                    f"[generate_motion] Saved {out_npz} (frames={poses_aa.shape[0]}, fps={getattr(pipeline, 'output_mesh_fps', 30)})",
                    flush=True,
                )
        return saved_paths
    finally:
        os.chdir(orig_cwd)
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def main() -> None:
    p = argparse.ArgumentParser(description="Generate local 3D SMPL motions via HY-Motion-1.0-Lite (12GB VRAM)")
    p.add_argument("--prompt", default="", help="Single English motion prompt (<60 words)")
    p.add_argument("--prompts-json", default="", help="Optional JSON list of {prompt, duration, seeds, out} dicts")
    p.add_argument("--duration", type=float, default=5.0, help="Duration in seconds (1.0..12.0)")
    p.add_argument("--seeds", default="42,101", help="Comma-separated random seeds")
    p.add_argument("--out", default="assets/animations/generated/motion", help="Output path prefix (without .npz)")
    p.add_argument("--cfg-scale", type=float, default=5.0, help="Classifier-free guidance scale")
    p.add_argument("--steps", type=int, default=None, help="Override ODE validation steps")
    p.add_argument("--model-dir", default=str(CKPTS_ROOT / "tencent" / "HY-Motion-1.0"))
    p.add_argument("--qwen-dir", default=str(CKPTS_ROOT / "Qwen3-8B-bnb-4bit"))
    p.add_argument("--clip-dir", default=str(CKPTS_ROOT / "clip-vit-large-patch14"))
    args = p.parse_args()

    if args.prompts_json:
        tasks = json.loads(Path(args.prompts_json).read_text(encoding="utf-8"))
    elif args.prompt:
        tasks = [{
            "prompt": args.prompt,
            "duration": args.duration,
            "seeds": [int(x.strip()) for x in args.seeds.split(",") if x.strip()],
            "out": args.out,
        }]
    else:
        raise SystemExit("Provide --prompt or --prompts-json")

    saved = generate_motions(
        tasks,
        model_dir=Path(args.model_dir),
        qwen_dir=Path(args.qwen_dir),
        clip_dir=Path(args.clip_dir),
        cfg_scale=args.cfg_scale,
        validation_steps=args.steps,
    )
    print(f"[generate_motion] DONE: {len(saved)} motion file(s) ready.")


if __name__ == "__main__":
    main()
