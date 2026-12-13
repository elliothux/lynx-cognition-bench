"""Aggregate the 13-run ERP-Bench matrix using the verifier check results."""

import argparse
from dataclasses import dataclass
import json
from math import comb
from pathlib import Path
import random
from statistics import fmean, stdev


SEEDS = (42, 43, 44)
RUNS = {
    "G0": ("G0",), "G1": ("G1",),
    **{group: tuple(f"{group}_s{seed}" for seed in SEEDS) for group in ("G2", "G3", "G4")},
    "G0_Q4": ("G0_Q4",), "G4_Q4": ("G4_Q4",),
}
COMPARISONS = (("G4", "G3"), ("G4", "G2"), ("G4_Q4", "G0_Q4"))
DIFFICULTIES = ("easy", "medium", "hard")
BOOTSTRAP_REPLICATES = 10_000
BOOTSTRAP_SEED = 42


@dataclass(frozen=True)
class TaskScore:
    difficulty: str
    tacit_passed: int
    tacit_applicable: int
    rubric: float
    strict: bool


def score_task(row):
    task_id = row["task_id"]
    if not isinstance(task_id, str) or not task_id:
        raise ValueError("task_id must be a nonempty string")
    difficulty = row.get("difficulty")
    if difficulty is None:
        parts = task_id.split("_", 2)
        difficulty = parts[1] if len(parts) > 1 else ""
    if not isinstance(difficulty, str) or difficulty.lower() not in DIFFICULTIES:
        raise ValueError(f"Unknown difficulty for {task_id}: {difficulty!r}")
    if not isinstance(row["checks"], list):
        raise ValueError(f"checks must be an array for {task_id}")
    applicable = []
    tacit = []
    for check in row["checks"]:
        status = check["status"]
        if status == "NA":
            continue
        if status not in ("PASS", "FAIL"):
            raise ValueError(f"Unknown verifier status for {task_id}: {status!r}")
        passed = status == "PASS"
        applicable.append(passed)
        if check.get("tacit_policy") is True:
            tacit.append(passed)
    return TaskScore(
        difficulty.lower(), sum(tacit), len(tacit), fmean(applicable) if applicable else 0.0,
        bool(applicable) and all(applicable),
    )


def mean_std(values):
    values = list(values)
    return {
        "mean": fmean(values) if values else None,
        "std": stdev(values) if len(values) > 1 else None,
        "n_runs": len(values),
    }


def exact_mcnemar_p(b, c):
    if b < 0 or c < 0:
        raise ValueError("Discordant counts must be nonnegative")
    n = b + c
    return min(1.0, 2 * sum(comb(n, k) for k in range(min(b, c) + 1)) / 2**n)


def mcnemar(first, second):
    pairs = list(zip(first, second, strict=True))
    if not pairs:
        raise ValueError("McNemar requires at least one pair")
    b = sum(a and not b for a, b in pairs)
    c = sum(b and not a for a, b in pairs)
    both_pass = sum(a and b for a, b in pairs)
    return {
        "both_pass": both_pass,
        "first_only_pass": b,
        "second_only_pass": c,
        "neither_pass": len(pairs) - b - c - both_pass,
        "p_value": exact_mcnemar_p(b, c),
    }


def percentile(sorted_values, probability):
    position = probability * (len(sorted_values) - 1)
    lower = int(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    return sorted_values[lower] + (position - lower) * (sorted_values[upper] - sorted_values[lower])


def paired_bootstrap(first, second):
    differences = [a - b for a, b in zip(first, second, strict=True)]
    if not differences:
        raise ValueError("Bootstrap requires at least one pair")
    randomizer = random.Random(BOOTSTRAP_SEED)
    distribution = sorted(
        fmean(randomizer.choices(differences, k=len(differences)))
        for _ in range(BOOTSTRAP_REPLICATES)
    )
    return {
        "difference": fmean(differences),
        "ci_95": [percentile(distribution, 0.025), percentile(distribution, 0.975)],
    }


def read_run(directory, run):
    paths = [path for suffix in (".jsonl", ".json") if (path := directory / (run + suffix)).is_file()]
    if len(paths) != 1:
        raise ValueError(f"Expected one result file for {run} (.jsonl or .json)")
    path = paths[0]
    with path.open(encoding="utf-8") as source:
        if path.suffix == ".jsonl":
            rows = [json.loads(line) for line in source if line.strip()]
        else:
            rows = json.load(source)
            if isinstance(rows, dict):
                rows = rows.get("results", [rows])
    if not isinstance(rows, list):
        raise ValueError(f"Expected a list of task results in {path}")
    results = {}
    for row in rows:
        task_id = row["task_id"]
        if task_id in results:
            raise ValueError(f"Duplicate task {task_id} in {path}")
        results[task_id] = score_task(row)
    return results


def summarize_run(scores):
    tacit_checks = sum(score.tacit_applicable for score in scores)
    tacit_passes = sum(score.tacit_passed for score in scores)
    rubric = {"overall": fmean(score.rubric for score in scores)}
    for difficulty in DIFFICULTIES:
        subset = [score.rubric for score in scores if score.difficulty == difficulty]
        rubric[difficulty] = fmean(subset) if subset else None
    return {
        "tasks": len(scores), "tacit_policy_pass_rate": tacit_passes / tacit_checks if tacit_checks else None,
        "tacit_checks": tacit_checks, "tacit_passes": tacit_passes, "rubric_score": rubric,
        "strict_pass_at_1": fmean(score.strict for score in scores),
    }


def summarize_group(runs, run_summaries):
    summaries = [run_summaries[run] for run in runs]
    tacit = [row["tacit_policy_pass_rate"] for row in summaries if row["tacit_policy_pass_rate"] is not None]
    return {
        "runs": list(runs),
        "tacit_policy_pass_rate": mean_std(tacit),
        "rubric_score": {
            name: mean_std(row["rubric_score"][name] for row in summaries if row["rubric_score"][name] is not None)
            for name in ("overall", *DIFFICULTIES)
        },
        "strict_pass_at_1": mean_std(row["strict_pass_at_1"] for row in summaries),
    }


def compare_groups(matrix, task_ids, first, second):
    def task_series(group):
        runs = RUNS[group]
        strict = [[matrix[run][task_id].strict for run in runs] for task_id in task_ids]
        votes = [sum(values) > len(values) // 2 for values in strict]
        rubric = [fmean(matrix[run][task_id].rubric for run in runs) for task_id in task_ids]
        return votes, rubric, [fmean(values) for values in strict]

    first_votes, first_rubric, first_strict = task_series(first)
    second_votes, second_rubric, second_strict = task_series(second)
    return {
        "first": first, "second": second, "task_pairs": len(task_ids),
        "mcnemar_strict_majority_vote": mcnemar(first_votes, second_votes),
        "rubric_score_delta": paired_bootstrap(first_rubric, second_rubric),
        "strict_pass_at_1_delta": paired_bootstrap(first_strict, second_strict),
    }


def compute_report(directory, expected_tasks=80):
    matrix = {run: read_run(directory, run) for runs in RUNS.values() for run in runs}
    reference = matrix["G0"]
    if expected_tasks < 1 or len(reference) != expected_tasks:
        raise ValueError(f"Expected {expected_tasks} G0 tasks, found {len(reference)}")
    task_ids = sorted(reference)
    for run, tasks in matrix.items():
        if tasks.keys() != reference.keys():
            missing = sorted(reference.keys() - tasks.keys())
            extra = sorted(tasks.keys() - reference.keys())
            raise ValueError(f"{run} task IDs differ from G0 (missing={missing}, extra={extra})")
        if any(tasks[task_id].difficulty != reference[task_id].difficulty for task_id in task_ids):
            raise ValueError(f"{run} task difficulty differs from G0")
    run_summaries = {run: summarize_run(list(results.values())) for run, results in matrix.items()}
    return {
        "tasks": len(task_ids),
        "bootstrap": {"replicates": BOOTSTRAP_REPLICATES, "seed": BOOTSTRAP_SEED, "confidence_level": 0.95},
        "runs": run_summaries,
        "groups": {group: summarize_group(runs, run_summaries) for group, runs in RUNS.items()},
        "comparisons": [compare_groups(matrix, task_ids, first, second) for first, second in COMPARISONS],
    }


def compute_run_report(directory, run, expected_tasks):
    scores = list(read_run(directory, run).values())
    if expected_tasks < 1 or len(scores) != expected_tasks:
        raise ValueError(f"Expected {expected_tasks} {run} tasks, found {len(scores)}")
    summary = summarize_run(scores)
    summaries = {run: summary}
    return {
        "tasks": len(scores), "runs": summaries,
        "groups": {run: summarize_group((run,), summaries)}, "comparisons": [],
    }


def markdown(report):
    def metric(summary):
        if summary["mean"] is None:
            return "NA"
        mean = f"{summary['mean']:.2%}"
        return mean if summary["std"] is None else f"{mean} ± {summary['std']:.2%}"

    def delta(interval):
        low, high = interval["ci_95"]
        return f"{interval['difference'] * 100:+.2f} [{low * 100:+.2f}, {high * 100:+.2f}]"

    difficulties = [name for name in DIFFICULTIES if any(
        group["rubric_score"][name]["n_runs"] for group in report["groups"].values()
    )]
    rubric_columns = ["overall", *difficulties]
    columns = ["Group", "Tacit policy pass rate", *(f"Rubric ({name})" for name in rubric_columns), "Strict Pass@1"]
    lines = [
        f"## ERP-Bench results ({report['tasks']} paired tasks)", "",
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join(["---"] * len(columns)) + " |",
    ]
    for group, values in report["groups"].items():
        cells = [group.replace("_Q4", "-Q4"), metric(values["tacit_policy_pass_rate"]),
                 *(metric(values["rubric_score"][name]) for name in rubric_columns),
                 metric(values["strict_pass_at_1"])]
        lines.append("| " + " | ".join(cells) + " |")
    if not report["comparisons"]:
        lines.extend(["", "Tacit policy rates pool applicable policy checks.", "Rubric and Strict Pass@1 weight tasks equally.", ""])
        return "\n".join(lines)
    lines.extend([
        "", "Three-seed rows show mean ± sample standard deviation.",
        "Tacit policy rates pool applicable policy checks within each run.",
        "Rubric and Strict Pass@1 weight tasks equally.", "",
        "## Paired comparisons", "",
        "| Comparison | First only pass | Second only pass | Exact McNemar p | Rubric Δ, pp (95% CI) | Strict Pass@1 Δ, pp (95% CI) |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ])
    for comparison in report["comparisons"]:
        test = comparison["mcnemar_strict_majority_vote"]
        label = f"{comparison['first']} vs {comparison['second']}".replace("_Q4", "-Q4")
        lines.append(
            f"| {label} | {test['first_only_pass']} | {test['second_only_pass']} | {test['p_value']:.6g} "
            f"| {delta(comparison['rubric_score_delta'])} | {delta(comparison['strict_pass_at_1_delta'])} |"
        )
    lines.extend([
        "", "McNemar uses the task-level majority vote for the three-seed groups.",
        "Bootstrap resamples paired tasks and uses task-level seed means for both deltas.", "",
    ])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, required=True)
    parser.add_argument("--expected-tasks", type=int, default=80)
    parser.add_argument("--run", choices=tuple(run for runs in RUNS.values() for run in runs))
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--output-markdown", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output_json.resolve() == args.output_markdown.resolve():
        parser.error("JSON and Markdown output paths must be distinct")
    try:
        report = (
            compute_run_report(args.results_dir, args.run, args.expected_tasks)
            if args.run else compute_report(args.results_dir, args.expected_tasks)
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    for path in (args.output_json, args.output_markdown):
        path.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    args.output_markdown.write_text(markdown(report), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
