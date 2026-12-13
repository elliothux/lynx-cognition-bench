import argparse
import copy
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from common import DATASETS, PHASE, dumps, read_json, read_jsonl, write_json, write_jsonl

PROMPT_VERSION = 2
CAUSAL_TOKEN = re.compile(r"\b(?:P[0-9A-F]{10}-[A-Z0-9-]+|r[0-9A-F]{10}_[co]\d+|[SP]\d{5}|INV/\d{4}/\d+)\b", re.I)
INSTRUCTION = """You are annotating one step of an Odoo trajectory using strictly causal context available before the action executes.
You receive:
1. `task`: the initial public task prompt and runtime parameters.
2. `prior_steps`: completed steps strictly before the current step (`< step_index`), including their observed tool outputs.
3. `current_action`: the current `step_index`, `tool`, and `arguments` that the operator is about to execute.

You do NOT see the observation produced by `current_action` or any future steps.
Write a concise first-person English thought (one or two sentences) as the operator explaining why you are taking `current_action` based strictly on `task`, `prior_steps`, and `current_action`.
Rules:
- Never guess or fabricate unobserved stock quantities, supplier limits, prices, SKUs, partner references, or document numbers (`S000xx`, `P000xx`, `INV/...`) that have not appeared in `task`, `prior_steps`, or `current_action`.
- Do not infer hidden company policies from general domain knowledge alone.
- Do not repeat raw JSON payloads or markdown fences.
Return only a valid JSON object: {"step_index": <int>, "thought": "..."} with no extra keys."""


def source_steps(episode):
    turns = episode["messages"][2:]
    pairs = []
    for index in range(0, len(turns), 2):
        assistant, observation = turns[index:index + 2]
        if assistant["role"] != "assistant" or observation["role"] != "tool":
            raise ValueError(f"{episode['task_id']}: invalid D2 role ordering")
        if assistant.get("reasoning_content") or assistant["content"]:
            raise ValueError(f"{episode['task_id']}: D3 must read clean action-only supervision")
        call, = assistant["tool_calls"]
        if call["id"] != observation["tool_call_id"]:
            raise ValueError(f"{episode['task_id']}: unpaired tool call")
        pairs.append({
            "step_index": len(pairs),
            "tool": call["function"]["name"],
            "arguments": json.loads(call["function"]["arguments"]),
            "observation": json.loads(observation["content"]),
        })
    if len(pairs) != episode["step_count"]:
        raise ValueError(f"{episode['task_id']}: incorrect step count")
    return pairs


def causal_step_count(episode):
    steps = source_steps(episode)
    if not steps or steps[-1]["tool"] != "finish_task":
        raise ValueError(f"{episode['task_id']}: expected a final finish_task step")
    return len(steps) - 1

def causal_tokens(value):
    text = value if isinstance(value, str) else dumps(value)
    return {item.upper() for item in CAUSAL_TOKEN.findall(text)}


def step_messages_for(episode, steps, step_index):
    task_prompt = episode["messages"][1]["content"]
    prior_steps = steps[:step_index]
    current = steps[step_index]
    payload = {
        "task": task_prompt,
        "prior_steps": prior_steps,
        "current_action": {
            "step_index": step_index,
            "tool": current["tool"],
            "arguments": current["arguments"],
        },
    }
    allowed_tokens = causal_tokens(payload)
    messages = [
        {"role": "system", "content": INSTRUCTION},
        {"role": "user", "content": dumps(payload)},
    ]
    return messages, allowed_tokens


def messages_for(episode):
    steps = source_steps(episode)
    return [step_messages_for(episode, steps, idx)[0] for idx in range(len(steps))]


def validate_step_thought(item, expected_index, allowed_tokens=None):
    if not isinstance(item, dict) or set(item) != {"step_index", "thought"}:
        raise ValueError(f"Invalid D3 item for step {expected_index}")
    if type(item["step_index"]) is not int or item["step_index"] != expected_index:
        raise ValueError(f"D3 step_index mismatch; expected {expected_index}, got {item.get('step_index')!r}")
    thought = item["thought"]
    if not isinstance(thought, str) or not thought.strip() or len(thought) > 2000:
        raise ValueError(f"Missing or excessive D3 thought at step {expected_index}")
    if re.search(r"</?think>|<\|im_(?:start|end)\|>", thought, re.I):
        raise ValueError(f"Unexpected ChatML marker in thought {expected_index}")
    if allowed_tokens is not None:
        unobserved = causal_tokens(thought) - allowed_tokens
        if unobserved:
            raise ValueError(f"Step {expected_index} thought cited unobserved causal tokens: {sorted(unobserved)}")
    return {"step_index": expected_index, "thought": thought.strip()}


def validate_thoughts(result, step_count):
    if not isinstance(result, list) or len(result) != step_count:
        raise ValueError(f"Expected exactly {step_count} D3 items")
    return [validate_step_thought(item, index) for index, item in enumerate(result)]


def annotate(episode, result):
    output = copy.deepcopy(episode)
    output["slice"] = "d3"
    assistants = [turn for turn in output["messages"] if turn["role"] == "assistant"]
    for turn, item in zip(assistants, result, strict=True):
        turn["reasoning_content"] = item["thought"].strip()
    return output


def cache_key(messages, model, base_url):
    return hashlib.sha256(dumps([PROMPT_VERSION, messages, model, base_url]).encode()).hexdigest()


def parse_step_thought(content, expected_index, allowed_tokens):
    text = content.strip()
    fence = re.fullmatch(r"(?s)```(?:json)?\s*(.*?)\s*```", text)
    parsed = json.loads(fence[1] if fence else text)
    if isinstance(parsed, list) and len(parsed) == 1:
        parsed = parsed[0]
    return validate_step_thought(parsed, expected_index, allowed_tokens)


def main():
    parser = argparse.ArgumentParser(description="Generate step-wise causal-masked post-hoc thoughts per D2 step")
    parser.add_argument("--dataset", type=Path, default=DATASETS["d2"])
    parser.add_argument("--out", type=Path, default=DATASETS["d3"])
    parser.add_argument("--cache", type=Path, default=PHASE / "work/d3-causal-cache")
    parser.add_argument("--base-url", default="http://127.0.0.1:3425/v1")
    parser.add_argument("--model", default="codex/gpt-6.2-sol")
    parser.add_argument("--key-env", default="MAGPIE_API_KEY")
    parser.add_argument("--concurrency", type=int, choices=range(1, 13), default=8)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--cache-only", action="store_true", help="Rebuild from validated cache without calling the API")
    args = parser.parse_args()
    if args.limit is not None and (
        args.limit < 1 or (not args.dry_run and args.out.resolve() == DATASETS["d3"])
    ):
        parser.error("A positive --limit requires a separate --out unless using --dry-run")
    episodes = read_jsonl(args.dataset)
    if args.limit:
        episodes = episodes[:args.limit]
    step_specs = []
    for episode in episodes:
        steps = source_steps(episode)
        for idx in range(causal_step_count(episode)):
            msgs, allowed = step_messages_for(episode, steps, idx)
            step_specs.append((episode["task_id"], idx, msgs, allowed))
    if args.dry_run:
        print(f"{len(episodes)} episodes, {len(step_specs)} causal step requests validated")
        return
    args.cache.mkdir(parents=True, exist_ok=True)
    from eval.openai_client import ChatClient

    client = None if args.cache_only else ChatClient(args.base_url, args.model, args.key_env)
    thoughts_by_task = {ep["task_id"]: [None] * causal_step_count(ep) for ep in episodes}
    failed = []
    done_count = 0
    cached_count = 0

    def run_step(task_id, step_idx, messages, allowed):
        key = cache_key(messages, args.model, args.base_url)
        path = args.cache / f"{task_id}-s{step_idx:02d}-{key[:20]}.json"
        if path.exists():
            wrapped = read_json(path)
            if wrapped.get("input_sha256") != key or wrapped.get("model") != args.model:
                raise ValueError("D3 step cache metadata does not match the request")
            return validate_step_thought(wrapped["item"], step_idx, allowed), True
        if client is None:
            raise ValueError(f"Missing validated D3 step cache for {task_id} step {step_idx}")
        req_messages = list(messages)
        last_exc = None
        for attempt in range(3):
            try:
                response = client.request(req_messages, temperature=0.0)
                item = parse_step_thought(response.get("content") or "", step_idx, allowed)
                write_json(path, {
                    "prompt_version": PROMPT_VERSION,
                    "model": args.model,
                    "input_sha256": key,
                    "item": item,
                })
                return item, False
            except (ValueError, KeyError) as exc:
                last_exc = exc
                req_messages = list(messages) + [{
                    "role": "user",
                    "content": (
                        f"Validation failed ({exc}). Return ONLY a JSON object "
                        f'{{"step_index": {step_idx}, "thought": "..."}} citing only already-observed facts.'
                    ),
                }]
        raise last_exc

    try:
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            jobs = {
                pool.submit(run_step, tid, idx, msgs, allowed): (tid, idx)
                for tid, idx, msgs, allowed in step_specs
            }
            total = len(jobs)
            for future in as_completed(jobs):
                tid, idx = jobs[future]
                try:
                    item, cached = future.result()
                    thoughts_by_task[tid][idx] = item
                    done_count += 1
                    cached_count += int(cached)
                    if done_count % 50 == 0 or done_count == total:
                        print(f"[{done_count}/{total}] D3 causal steps ready (cached={cached_count})", flush=True)
                except Exception as exc:
                    failed.append(f"{tid}#s{idx}")
                    print(f"FAILED {tid} step {idx} {type(exc).__name__}: {exc}", flush=True)
    finally:
        if client is not None:
            client.close()
    if failed:
        raise SystemExit(f"{len(failed)} causal D3 steps need retry; validated caches retained")
    annotated = []
    for episode in episodes:
        tid = episode["task_id"]
        thought_count = causal_step_count(episode)
        validated = validate_thoughts(thoughts_by_task[tid], thought_count)
        validated.append({"step_index": thought_count, "thought": ""})
        annotated.append(annotate(episode, validated))
    write_jsonl(args.out, annotated)
    print(
        f"Wrote {len(annotated)} causal D3 episodes "
        f"({len(step_specs)} thoughts + {len(annotated)} silent finish_task steps, cached={cached_count})"
    )


if __name__ == "__main__":
    main()
