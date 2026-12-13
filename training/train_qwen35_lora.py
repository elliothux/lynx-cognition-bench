"""Run G2, G3 or G4 on a single CUDA GPU, using precomputed token labels."""

import argparse
import json
from math import ceil, isfinite
import os
from pathlib import Path
import re
import tempfile

from masking import (
    IGNORE_INDEX, MAX_SEQ_LEN, QWEN35_HISTORY_CONDITION, encode_dataset,
    qwen35_chat_template, sha256_file, write_json,
)


MODEL_ID = "Qwen/Qwen3.5-9B"
MODEL_REVISION = "c202236235762e1c871ad0ccb60c8ee5ba337b9a"
SLICES = {"G2": "d2", "G3": "d3", "G4": "d1"}
BASE_SETTINGS = dict(
    load_in_4bit=False, bf16=True, optim="adamw_torch", learning_rate=1e-4,
    lr_scheduler_type="cosine", warmup_ratio=0.05, batch_size=16,
    num_train_epochs=5, max_seq_len=MAX_SEQ_LEN, packing=False,
)
REQUIRED_PROJECTIONS = {"q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"}
LANGUAGE_BLOCK = re.compile(r"(?:^|\.)language_model\.layers\.\d+\.(?:self_attn|linear_attn|mlp)\.")
EXPECTED_TURNS = 1162
QWEN35_LINEAR_COUNT = 248


def resolve_revision(model_id, revision):
    if revision and re.fullmatch(r"[0-9a-f]{40}", revision):
        return revision
    if Path(model_id).is_dir():
        raise ValueError("Local weights require --model-revision with the pinned 40-character commit")
    from huggingface_hub import HfApi

    commit = HfApi().model_info(model_id, revision=revision).sha
    if not commit or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError(f"Could not resolve an immutable commit for {model_id}")
    return commit


def load_tokenizer(model_id, **kwargs):
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(model_id, **kwargs)


def training_settings(batch_size, seed):
    if batch_size <= 0 or 16 % batch_size:
        raise ValueError("--per-device-batch-size must be a positive divisor of 16")
    return dict(
        BASE_SETTINGS, lora_rank=32, lora_alpha=64, lora_dropout=0.05,
        target_modules="all-linear", per_device_train_batch_size=batch_size,
        gradient_accumulation_steps=16 // batch_size, seed=seed,
    )


def require_single_gpu():
    if int(os.environ.get("WORLD_SIZE", "1")) != 1:
        raise ValueError("Use a single training process for the locked effective batch size of 16")


def save_manifest(output_dir, manifest):
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output_dir, delete=False) as handle:
        pending = Path(handle.name)
    try:
        write_json(pending, manifest)
        pending.replace(output_dir / "run_manifest.json")
    finally:
        pending.unlink(missing_ok=True)
    print(json.dumps(manifest, indent=2))


def padding_collator(pad_token_id):
    import torch

    def collate(examples):
        length = max(len(example["input_ids"]) for example in examples)
        padding_values = {"input_ids": pad_token_id, "attention_mask": 0, "labels": IGNORE_INDEX}
        return {
            key: torch.tensor([
                example[key] + [padding] * (length - len(example[key])) for example in examples
            ], dtype=torch.long)
            for key, padding in padding_values.items()
        }

    return collate


def training_schedule(sample_count, settings, max_steps):
    if max_steps == 1:
        return {"micro_steps": 1, "optimizer_steps": 1}
    batches = ceil(sample_count / settings["per_device_train_batch_size"])
    epochs = settings["num_train_epochs"]
    return {
        "micro_steps": batches * epochs,
        "optimizer_steps": ceil(batches / settings["gradient_accumulation_steps"]) * epochs,
    }


def adapter_exists(directory):
    return all((directory / name).is_file() and (directory / name).stat().st_size > 0
               for name in ("adapter_config.json", "adapter_model.safetensors"))


def last_resumable_checkpoint(directory):
    checkpoints = [p for p in directory.glob("checkpoint-*") if p.is_dir() and p.name[11:].isdigit()]
    for checkpoint in sorted(checkpoints, key=lambda p: int(p.name[11:]), reverse=True):
        if adapter_exists(checkpoint) and all(
            (checkpoint / name).is_file() and (checkpoint / name).stat().st_size > 0
            for name in ("optimizer.pt", "scheduler.pt", "rng_state.pth", "trainer_state.json")
        ):
            return str(checkpoint)
    if checkpoints:
        raise ValueError(f"No complete optimizer checkpoint in {directory}")
    return None


def read_manifest(path):
    return json.loads(path.read_text(encoding="utf-8"))


def existing_run(output_dir, manifest):
    path = output_dir / "run_manifest.json"
    if not path.exists():
        if any(output_dir.iterdir()):
            raise ValueError(f"Training output has no matching run manifest: {output_dir}")
        return False, None
    previous = read_manifest(path)
    if any(previous.get(key) != value for key, value in manifest.items() if key != "status"):
        raise ValueError(f"Existing training output uses different inputs or settings: {output_dir}")
    if previous["status"] == "complete":
        if not adapter_exists(output_dir):
            raise ValueError(f"Completed run is missing adapter files: {output_dir}")
        return True, None
    return False, last_resumable_checkpoint(output_dir)


def run_trainer(model, samples, output_dir, pad_token_id, settings, *, smoke, resume_from):
    from datasets import Dataset
    from transformers import Trainer, TrainingArguments

    trainer = Trainer(
        model=model,
        args=TrainingArguments(
            output_dir=str(output_dir),
            bf16=settings["bf16"],
            optim=settings["optim"],
            learning_rate=settings["learning_rate"],
            lr_scheduler_type=settings["lr_scheduler_type"],
            warmup_steps=settings["warmup_ratio"],
            per_device_train_batch_size=1 if smoke else settings["per_device_train_batch_size"],
            gradient_accumulation_steps=1 if smoke else settings["gradient_accumulation_steps"],
            num_train_epochs=settings["num_train_epochs"],
            max_steps=1 if smoke else -1,
            seed=settings["seed"],
            data_seed=settings["seed"],
            full_determinism=True,
            gradient_checkpointing=True,
            gradient_checkpointing_kwargs={"use_reentrant": False},
            remove_unused_columns=False,
            label_names=["labels"],
            save_strategy="no" if smoke else "steps",
            save_steps=5,
            save_total_limit=2,
            report_to="none",
        ),
        train_dataset=Dataset.from_list(samples),
        data_collator=padding_collator(pad_token_id),
    )
    result = trainer.train(resume_from_checkpoint=resume_from)
    if not isfinite(result.training_loss):
        raise RuntimeError("Training returned a non-finite loss")
    trainer.save_model(str(output_dir))
    trainer.save_metrics("train", result.metrics)
    return int(result.global_step), result.training_loss


def train(samples, args, tokenizer, manifest, resume_from, *, initial_adapter=None):
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForImageTextToText, enable_full_determinism

    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise RuntimeError("Training requires a CUDA GPU with native bf16 support")
    settings = manifest["hyperparameters"]
    enable_full_determinism(args.seed)
    if args.use_liger:
        import fla  # noqa: F401
        from liger_kernel.transformers import apply_liger_kernel_to_qwen3_5

        apply_liger_kernel_to_qwen3_5(
            rope=False, rms_norm=False, swiglu=False, fused_linear_cross_entropy=True,
        )
    torch.cuda.reset_peak_memory_stats()
    model = AutoModelForImageTextToText.from_pretrained(
        args.base_model, revision=manifest["model_revision"], dtype=torch.bfloat16,
        use_kernels=False,
    )
    targets = [
        name for name, module in model.named_modules()
        if isinstance(module, torch.nn.Linear) and LANGUAGE_BLOCK.search(name)
    ]
    missing = REQUIRED_PROJECTIONS - {name.rsplit(".", 1)[-1] for name in targets}
    if missing:
        raise RuntimeError(f"LoRA projection coverage incomplete: {sorted(missing)}")
    if args.base_model == MODEL_ID or manifest["model_revision"] == MODEL_REVISION:
        if len(targets) != QWEN35_LINEAR_COUNT:
            raise RuntimeError(f"Expected {QWEN35_LINEAR_COUNT} language linear layers, found {len(targets)}")
    model.config.use_cache = False
    if initial_adapter is None:
        model = get_peft_model(model, LoraConfig(
            task_type="CAUSAL_LM", target_modules=targets, r=settings["lora_rank"],
            lora_alpha=settings["lora_alpha"], lora_dropout=settings["lora_dropout"],
            bias="none",
        ))
    else:
        from peft import PeftModel, get_peft_model_state_dict
        from safetensors.torch import load_file
        config = LoraConfig.from_pretrained(str(initial_adapter))
        # PEFT saves a compressed suffix set, which is not a list of full layer paths.
        config.target_modules = set(targets)
        model = PeftModel.from_pretrained(model, str(initial_adapter), config=config, is_trainable=True)
        saved = load_file(str(initial_adapter/"adapter_model.safetensors"))
        loaded = get_peft_model_state_dict(model, save_embedding_layers=False)
        if saved.keys()!=loaded.keys() or any(not torch.equal(saved[k],loaded[k].cpu()) for k in saved):
            raise ValueError("Parent adapter tensors did not load exactly")
        tunable = {name.replace(".default.weight",".weight") for name,p in model.named_parameters() if p.requires_grad}
        if len(tunable) != 2*len(targets) or tunable!=saved.keys():
            raise ValueError("Unexpected trainable weights")
        del saved,loaded
    smoke = args.max_steps == 1
    if smoke:
        samples = [max(samples, key=lambda sample: len(sample["input_ids"]))]
        if not (1 <= len(samples[0]["input_ids"]) <= MAX_SEQ_LEN) or not any(
            label != IGNORE_INDEX for label in samples[0]["labels"]
        ):
            raise ValueError(f"CUDA smoke requires a non-empty supervised sample <= {MAX_SEQ_LEN} tokens")
    global_step, loss = run_trainer(model, samples, args.output_dir, tokenizer.pad_token_id, settings,
                                    smoke=smoke, resume_from=resume_from)
    if global_step != manifest["schedule"]["optimizer_steps"]:
        raise RuntimeError(f"Trainer stopped at step {global_step} before the expected completion")
    if isinstance(getattr(tokenizer, "chat_template", None), str) and QWEN35_HISTORY_CONDITION in tokenizer.chat_template:
        tokenizer.chat_template = qwen35_chat_template()
    tokenizer.save_pretrained(args.output_dir)
    torch.cuda.synchronize()
    manifest.update(
        status="complete", resolved_target_modules=targets,
        result={
            "optimizer_steps": global_step, "training_loss": loss,
            "peak_allocated_bytes": torch.cuda.max_memory_allocated(),
            "peak_reserved_bytes": torch.cuda.max_memory_reserved(),
            "gpu": torch.cuda.get_device_name(),
        },
    )
    save_manifest(args.output_dir, manifest)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=SLICES, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--base-model", default=MODEL_ID)
    parser.add_argument("--model-revision", help="Hugging Face revision, resolved to a commit")
    parser.add_argument("--seed", type=int, choices=(42, 43, 44), default=42)
    parser.add_argument("--per-device-batch-size", type=int, default=1)
    parser.add_argument("--split-overflow-turns", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Validate data without loading weights")
    parser.add_argument("--max-steps", type=int, choices=(1,),
                        help="One optimizer step on the longest sample, with one microbatch")
    parser.add_argument("--use-liger", action="store_true",
                        help="Use Liger fused loss and require flash-linear-attention")
    parser.add_argument("--expected-turns", type=int, choices=(EXPECTED_TURNS,),
                        help="Require all frozen assistant turns to be present before training")
    args = parser.parse_args(argv)
    try:
        require_single_gpu()
        settings = training_settings(args.per_device_batch_size, args.seed)
        revision = resolve_revision(
            args.base_model, args.model_revision or (MODEL_REVISION if args.base_model == MODEL_ID else None),
        )
        tokenizer = load_tokenizer(args.base_model, revision=revision)
        samples, stats = encode_dataset(args.dataset, tokenizer,
                                       split_overflow_turns=args.split_overflow_turns,
                                       expected_slice=SLICES[args.group])
        if tokenizer.pad_token_id is None:
            raise ValueError("Tokenizer has no pad token ID")
        if args.expected_turns and (
            stats["source_assistant_turns"] != args.expected_turns
            or stats["retained_assistant_turns"] != args.expected_turns
        ):
            raise ValueError(f"Expected {args.expected_turns} source and retained assistant turns")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    manifest = {
        "group": args.group, "dry_run": args.dry_run, "base_model": args.base_model,
        "model_revision": revision, "dataset": str(args.dataset),
        "dataset_sha256": sha256_file(args.dataset), "dataset_slice": SLICES[args.group],
        "split_overflow_turns": args.split_overflow_turns,
        "hyperparameters": settings, "tokenization": stats,
        "schedule": training_schedule(len(samples), settings, args.max_steps),
        "max_steps_override": args.max_steps, "use_liger": args.use_liger, "use_kernels": False,
        "status": "validated" if args.dry_run else "running",
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if args.dry_run:
        if adapter_exists(args.output_dir) or any(args.output_dir.glob("checkpoint-*")):
            parser.error("Use a separate dry-run output directory")
        path = args.output_dir / "run_manifest.json"
        if path.exists() and not read_manifest(path)["dry_run"]:
            parser.error("Use a separate dry-run output directory")
        save_manifest(args.output_dir, manifest)
    else:
        already_complete, checkpoint = existing_run(args.output_dir, manifest)
        if already_complete:
            print(f"{args.group} seed {args.seed} already completed")
            return 0
        save_manifest(args.output_dir, manifest)
        train(samples, args, tokenizer, manifest, checkpoint)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
