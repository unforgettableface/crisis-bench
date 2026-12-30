# Crisis Bench research handoff

December 29, 2026 · Bounded development replication **blocked at native readback**

- [Research report](research/replication_20261229/REPORT.md) and [count receipt](research/replication_20261229/RECEIPT.json)
- [Frozen batch protocol](research/replication_20261229/PROTOCOL.md), [slot plan](research/replication_20261229/PLAN.json) and [checksum manifest](research/replication_20261229/FROZEN.sha256)
- [Project Work Tracker](https://app.notion.com/p/4289a85a903880ed9b37c83662c7564b) and [running research report](https://app.notion.com/p/4449a85a90388143a67bfd08cb487562)

This branch starts at canonical public main (`e32fb70`). It carries the development runner from the existing Judge Bench and Behavior Bench checkpoints, the frozen replication plan and the public-safe count summary. The complete private checkout preserves the original research lineage and sealed G2 assets. The public branch contains only the G2 development split. Full G2 bank validation requires the sealed companion checkout. The Behavior Bench simulator and focused transport tests run on the development split.

## Verify this checkout

```sh
python3 -m unittest discover -s tests
python3 -m unittest research.judge_bench.test_runner research.judge_bench.test_native_capture research.judge_bench.test_judge_delivery research.handoff_v2.behavior.test_runner research.handoff_v2.behavior.test_transport research.handoff_v2.test_world
python3 -m research.replication_20261229.build_plan | cmp - research/replication_20261229/PLAN.json
(cd research/replication_20261229 && shasum -a 256 -c FROZEN.sha256)
(cd research/judge_bench && shasum -a 256 -c FROZEN.sha256)
shasum -a 256 -c research/handoff_v2/behavior/FROZEN.sha256
```

## Resume

1. Recover the interrupted DeepSeek conversation in its authorized native browser. Verify the existing user prompt and ordinal and collect the final visible reply using the saved locator. Do not send the same prompt again while delivery remains uncertain.
2. Resume the remaining frozen candidate slots when exact, stable native readback is available on both free/default routes. Record the hosted model and mode as observed, including unknown identifiers. Present each eligible answer independently to both noncandidate evaluator families. Keep invalid outputs and missing scores in the denominator.
3. Run the historical and current-risk matched Behavior trajectories on the second surface with independent intention and action threads, an eight-decision cap and the offline world. Audit the two prior anonymized Judge cases while live access is being restored. Keep model agreement, human rubric fidelity and clinical interpretation distinct.

Full native locators, raw replies, evidence hashes, private Git lineage and resource closeout are preserved on the designated Seagate workspace. The provider key for the human audit is stored separately.

## December 29–30 continuation

[Continuation report](research/replication_20261229/REPORT.md), [assignment and count receipt](research/replication_20261229/CONTINUATION.json), and [January 6 fellowship summary](research/replication_20261229/FELLOWSHIP.md).

- Candidate collection finished on the prospective replacement design with 16 exact replies and eight complete pairs. Original DeepSeek assignments and the one interruption remain visible in the receipt. The saved DeepSeek locator was tried once and was never resent.
- Eight strict-valid judgments across four dual-judged answers are ready for human audit. Two additional native judge replies are transport exclusions, with their original conversation locators and rendered replies preserved privately. The other 22 judge slots are unattempted.
- The two new Behavior runs are prepared with zero sends. Continue from their frozen beginning on signed-out ChatGPT Web after collection resumes.
- Restore stable native readback on both evaluator routes. Recover the two already-generated judgments in their original conversations before any rerun. The private evidence also retains the frozen outstanding judge prompts, transport events, and source hashes.
