"""Read the explicit check invocations emitted by upstream's Harbor renderer."""

from dataclasses import dataclass
import re
import shlex


@dataclass(frozen=True)
class Rule:
    dimension: str
    expression: str

    @property
    def name(self):
        return self.expression.split()[0]


def read_rules(source):
    start, separator, body = source.partition('\nbegin_dimension "constraint"\n')
    if not separator or "score_dimension()" not in start:
        raise ValueError("Cannot find the start of the Harbor rubric")
    body, separator, _ = body.partition("\n#  FINAL SCORE")
    if not separator:
        raise ValueError("Cannot find the end of the Harbor rubric")
    dimension = "constraint"
    rules = []
    lines = iter(body.replace("\\\n", " ").splitlines())
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if re.fullmatch(r'read [CH]_EARNED [CH]_TOTAL <<< "\$\(score_dimension\)"', line):
            continue
        if line.startswith("begin_dimension "):
            _, dimension = shlex.split(line)
            if dimension != "hygiene":
                raise ValueError(f"Unknown rubric dimension: {dimension}")
            continue
        if line == '[ "$PARTIAL_ACCEPTANCE_ACTIVITY_OK" -eq 1 ] || HARD_SCORE_GATE_OK=0':
            continue
        if line.endswith("<<'EOF'"):
            command = shlex.split(line.removesuffix("<<'EOF'"))
            if command not in (
                ["and_aspect_lines"],
                ["sum_aspect_lines"],
                ["tracked_and_aspect_lines", "PARTIAL_ACCEPTANCE_ACTIVITY_OK"],
            ):
                raise ValueError(f"Unrecognized rule block: {line}")
            for expression in lines:
                if expression == "EOF":
                    break
                if expression.strip():
                    rules.append(Rule(dimension, " ".join(expression.split())))
            else:
                raise ValueError(f"Unterminated rule block: {line}")
            continue
        command, *expressions = shlex.split(line)
        if command not in {"and_aspect", "sum_aspect"} or not expressions:
            raise ValueError(f"Unrecognized rubric command: {line}")
        rules.extend(Rule(dimension, " ".join(expr.split())) for expr in expressions)
    if {rule.dimension for rule in rules} != {"constraint", "hygiene"}:
        raise ValueError("Incomplete Harbor rubric")
    return rules
