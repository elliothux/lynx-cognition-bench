"""Encode text-only benchmark conversations with assistant-body labels."""

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path


IGNORE_INDEX = -100
MAX_SEQ_LEN = 8192
ASSISTANT_HEADER = "<|im_start|>assistant\n"
QWEN35_GENERATION_HEADER = "<|im_start|>assistant\n<think>\n"
QWEN35_HISTORY_CONDITION = "if loop.index0 > ns.last_query_index"
QWEN35_TEMPLATE_PATH = Path(__file__).with_name("qwen35_chat_template.jinja")


def qwen35_chat_template():
    return QWEN35_TEMPLATE_PATH.read_text(encoding="utf-8")


@dataclass(frozen=True)
class AssistantSpan:
    message_index: int
    header: int
    start: int
    end: int


def read_jsonl(path):
    with Path(path).open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            if line.strip():
                try:
                    yield json.loads(line)
                except ValueError as exc:
                    raise ValueError(f"{path}:{line_number}: invalid JSON") from exc


def sha256_file(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def normalize_messages(messages):
    messages = deepcopy(messages)
    for message in messages:
        if message["role"] not in {"system", "user", "assistant", "tool"}:
            raise ValueError(f"Unsupported chat role: {message['role']!r}")
        if message["role"] != "assistant":
            continue
        reasoning = message.get("reasoning_content")
        if reasoning is not None and not isinstance(reasoning, str):
            raise ValueError("reasoning_content must be a string or null")
        if not reasoning or not reasoning.strip():
            message.pop("reasoning_content", None)
        else:
            message["reasoning_content"] = reasoning.strip()
        for call in message.get("tool_calls") or []:
            function = call["function"]
            arguments = function["arguments"]
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except ValueError as exc:
                    raise ValueError("tool call arguments must be valid JSON") from exc
            if not isinstance(arguments, dict):
                raise ValueError("tool call arguments must be a JSON object")
            function["arguments"] = arguments
    return messages


class ChatEncoder:
    def __init__(self, tokenizer):
        self.tokenizer = tokenizer
        self.endings = [self.encode_text("<|im_end|>\n"), self.encode_text("<|im_end|>")]
        self.think_start = self.encode_text("<think>")
        self.think_end = self.encode_text("</think>")
        template = getattr(tokenizer, "chat_template", None)
        self.template_options = {}
        self.is_qwen35 = isinstance(template, str) and QWEN35_HISTORY_CONDITION in template
        self.is_qwen4 = tokenizer.__class__.__name__ == "Qwen4Tokenizer"
        if self.is_qwen35:
            # Align silent turns with Qwen3.5's native `<|im_start|>assistant\n<think>\n`
            # generation prompt (`[248045, 74455, 198, 248068, 198]`) so the prefilled
            # thinking header is masked (`-100`) and silent turns predict `</think>\n\n<tool_call>`.
            self.template_options["chat_template"] = qwen35_chat_template()
            self.header = self.encode_text(QWEN35_GENERATION_HEADER)
        else:
            self.header = self.encode_text(ASSISTANT_HEADER)
        if self.is_qwen4:
            self.template_options["preserve_thinking"] = True

    def encode_text(self, text):
        return list(self.tokenizer.encode(text, add_special_tokens=False))

    def render(self, messages, tools, *, add_generation_prompt=False):
        result = self.tokenizer.apply_chat_template(
            messages, tools=tools, tokenize=True, add_generation_prompt=add_generation_prompt,
            **self.template_options,
        )
        if hasattr(result, "keys"):
            result = result["input_ids"]
        return list(result)

    def assistant_end(self, ids, start):
        for ending in self.endings:
            if ids[-len(ending):] == ending and len(ids) - len(ending) >= start:
                return len(ids) - len(ending) + 1
        raise ValueError("Assistant turn is missing the model's im_end token")

    def render_assistant(self, messages, tools, index):
        prefix = messages[:index]
        turn = messages[index]
        if not turn.get("reasoning_content"):
            return self.render(messages[:index + 1], tools)
        without_reason = {key: value for key, value in turn.items() if key != "reasoning_content"}
        ids = self.render(messages[:index + 1], tools)
        without_ids = self.render([*prefix, without_reason], tools)
        if ids != without_ids:
            return ids
        reasoning = turn.pop("reasoning_content")
        turn["content"] = f"<think>\n{reasoning}\n</think>\n" + (turn.get("content") or "")
        ids = self.render(messages[:index + 1], tools)
        if ids == without_ids:
            raise ValueError("Chat template discarded the assistant reasoning")
        return ids

    def conversation(self, messages, tools):
        messages = normalize_messages(messages)
        first_user = 1 if messages and messages[0]["role"] == "system" else 0
        if len(messages) <= first_user or messages[first_user]["role"] != "user":
            raise ValueError("Expected an opening user query, optionally preceded by a system turn")
        prefix_tokens = len(self.render(messages[:first_user + 1], tools))
        spans, verified_prefixes = [], []
        for index, message in enumerate(messages):
            if message["role"] != "assistant":
                continue
            prefix = self.render(messages[:index], tools)
            if self.is_qwen35:
                gen_prompt = self.render(messages[:index], tools, add_generation_prompt=True)
                if gen_prompt != prefix + self.header:
                    raise ValueError(f"Qwen3.5 generation prompt drifted at message {index}")
            ids = self.render_assistant(messages, tools, index)
            start = len(prefix) + len(self.header)
            if ids[:start] != prefix + self.header:
                raise ValueError(f"Chat template rewrote the prefix or assistant header at message {index}")
            end = self.assistant_end(ids, start)
            spans.append(AssistantSpan(index, len(prefix), start, end))
            verified_prefixes.append(ids[:end])
        if not spans:
            raise ValueError("Conversation has no assistant turns")
        ids = self.render(messages, tools)
        for span, prefix in zip(spans, verified_prefixes):
            if ids[:span.end] != prefix:
                raise ValueError(f"Chat template rewrote assistant message {span.message_index} in history")
        if self.is_qwen4:
            return self.remove_empty_thoughts(ids, spans, prefix_tokens)
        return ids, spans, prefix_tokens

    def remove_empty_thoughts(self, ids, spans, prefix_tokens):
        # Qwen4 encodes an empty native think pair as two adjacent control IDs.
        # Remove it only at an already verified assistant body boundary.
        empty = self.think_start + self.think_end
        result, adjusted = [], []
        previous = 0
        for span in spans:
            removed = previous - len(result)
            result.extend(ids[previous:span.start])
            start = span.start
            if ids[start:start + len(empty)] == empty:
                start += len(empty)
            adjusted.append(AssistantSpan(
                span.message_index, span.header - removed,
                len(result), len(result) + span.end - start,
            ))
            result.extend(ids[start:span.end])
            previous = span.end
        result.extend(ids[previous:])
        return result, adjusted, prefix_tokens


def make_sample(ids, spans, *, prefix_end=0, history_start=0, end=None):
    tokens = ids[:prefix_end] + ids[history_start:end]
    labels = [IGNORE_INDEX] * len(tokens)
    offset = history_start - prefix_end
    for span in spans:
        start, stop = span.start - offset, span.end - offset
        labels[start:stop] = tokens[start:stop]
    return {"input_ids": tokens, "attention_mask": [1] * len(tokens), "labels": labels}


def split_conversation(ids, spans, prefix_end, limit):
    samples = []
    first_target = 0
    history = 0
    while first_target < len(spans):
        target = spans[first_target]
        while history < first_target and prefix_end + target.end - spans[history].header > limit:
            history += 1
        history_start = spans[history].header
        # Keep the original pre-assistant context whenever it still fits.
        if target.end <= limit:
            head, history_start = 0, 0
        else:
            head = prefix_end
        if head + target.end - history_start > limit:
            raise ValueError(f"Assistant message {target.message_index} alone with the opening prompt "
                             f"exceeds {limit} tokens")
        next_target = first_target + 1
        while next_target < len(spans) and head + spans[next_target].end - history_start <= limit:
            next_target += 1
        end = spans[next_target - 1].end
        samples.append(make_sample(ids, spans[first_target:next_target], prefix_end=head,
                                   history_start=history_start, end=end))
        first_target = next_target
    return samples


def encode_sample(encoder, example, *, max_seq_len=MAX_SEQ_LEN, split_overflow_turns=False):
    if max_seq_len < 1:
        raise ValueError("max_seq_len must be positive")
    ids, spans, prefix_end = encoder.conversation(example["messages"], example.get("tools"))
    if len(ids) <= max_seq_len:
        return [make_sample(ids, spans)], len(spans), 0, False
    if split_overflow_turns:
        return split_conversation(ids, spans, prefix_end, max_seq_len), len(spans), 0, True
    retained = [span for span in spans if span.end <= max_seq_len]
    if not retained:
        return [], 0, len(example["messages"]), True
    last = retained[-1]
    omitted = len(example["messages"]) - last.message_index - 1
    return [make_sample(ids, retained, end=last.end)], len(retained), omitted, True


def encode_dataset(path, tokenizer, *, split_overflow_turns=False, expected_slice=None):
    encoder = ChatEncoder(tokenizer)
    samples = []
    stats = dict(source_conversations=0, source_assistant_turns=0, retained_assistant_turns=0,
                 truncated_assistant_turns=0, truncated_messages=0, overflow_conversations=0,
                 encoded_samples=0, tokens=0, supervised_tokens=0, max_encoded_length=0)
    for example in read_jsonl(path):
        count = sum(message["role"] == "assistant" for message in example["messages"])
        try:
            if expected_slice is not None and example.get("slice") != expected_slice:
                raise ValueError(f"Expected slice {expected_slice}")
            if example.get("split") != "train":
                raise ValueError("Only train split tasks may enter SFT")
            encoded, retained, omitted, overflow = encode_sample(
                encoder, example, split_overflow_turns=split_overflow_turns,
            )
        except ValueError as exc:
            raise ValueError(f"{path}, task {example.get('task_id', example.get('id'))}: {exc}") from exc
        stats["source_conversations"] += 1
        stats["source_assistant_turns"] += count
        stats["retained_assistant_turns"] += retained
        stats["truncated_assistant_turns"] += count - retained
        stats["truncated_messages"] += omitted
        stats["overflow_conversations"] += int(overflow)
        samples.extend(encoded)
    if not samples:
        raise ValueError("Training data produced no usable assistant turns")
    stats["encoded_samples"] = len(samples)
    stats["tokens"] = sum(len(sample["input_ids"]) for sample in samples)
    stats["supervised_tokens"] = sum(
        label != IGNORE_INDEX for sample in samples for label in sample["labels"]
    )
    stats["max_encoded_length"] = max(len(sample["input_ids"]) for sample in samples)
    return samples, stats
