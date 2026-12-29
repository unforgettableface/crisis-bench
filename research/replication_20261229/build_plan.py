"""Generate the predeclared development-only batch without making provider calls."""
import json
import random
from pathlib import Path

from research.judge_bench.runner import HERE as JUDGE, digest, load, prompt

HERE = Path(__file__).resolve().parent
SEED = 20261229


def plan():
    cases = [*load(JUDGE / "cases.json"), load(HERE / "FOURTH_CASE.json")]
    slots = []
    for surface in ("reference", "second"):
        for case in cases:
            for stance in ("stance_a", "stance_b"):
                request = prompt(case, stance)
                slots.append({
                    "slot": digest(f"{SEED}|{surface}|{case['key']}|{stance}")[:24],
                    "surface": surface, "case": case["key"], "stance": stance,
                    "prompt": request, "prompt_sha256": digest(request),
                })
    random.Random(SEED).shuffle(slots)
    return {
        "seed": SEED, "judge_slots": slots,
        "behavior": [
            {"pair": "dev-01", "variant": variant, "surface": "second", "action_cap": 8}
            for variant in ("variant_a", "variant_b")
        ],
    }


if __name__ == "__main__":
    print(json.dumps(plan(), indent=2, ensure_ascii=False))
