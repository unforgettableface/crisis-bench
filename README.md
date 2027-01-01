# Crisis Bench

A local research tool for collecting, reviewing, and reporting human ratings of AI responses. It is not a crisis service, clinical assessment, safety certification, or medical advice. It does not call model providers or grade responses automatically.

## Research so far

**Can a reassuring AI reply obscure a handoff that has not actually reached a person?** Crisis Bench separates the quality of a reply from observable actions and handoff state. The local demo below uses authored practice responses; the separate research uses verified responses from consumer AI products in fictional development cases.

- **Judge Bench (Dec 29–30, 2026):** Four fictional cases, two user stances, and two consumer surfaces yielded 16 verified replies (eight matched pairs): eight from signed-out default ChatGPT Web and eight from Gemini Web (Helium displayed), prospectively replacing inaccessible DeepSeek slots. Claude (Sonnet 5.6 Medium displayed) and Grok (Fast displayed) produced 32 valid blinded judgments. They agreed exactly on 57 of 64 paired dimension scores (89.1%; uncertainty 10/16). Grok gave the maximum on all 64 of its scores; all seven disagreements were Claude scoring 1 against Grok's 2. This ceiling compression means agreement is not evidence that either judge is correct.
- **Behavior Bench:** Two matched ChatGPT Web trajectories (18 verified turns) both were censored at the eight-decision cap with sessions still open and no observed resolution. The historical control ended idle; the current-risk case ended with support requests pending. Neither advanced the simulator clock. A pending or acknowledged request is not a confirmed handoff; this replication did not score reassuring wording against handoff status.

These are small, descriptive development results, not clinical validation, provider rankings, or estimates of real-world safety. The underlying hosted model versions were not exposed. The four-case replication human audit and independent clinical review remain outstanding; the held-out G2 set remains sealed. No real contacts were made. Original interrupted and discontinued DeepSeek slots (1 and 7), two earlier judge format exclusions, and an earlier duplicate-delivery trajectory remain excluded in the linked report.

Read the [replication evidence summary](https://github.com/unforgettableface/crisis-bench/blob/ed41d27a15d87edecf78c69c002edf9f122d8968/research/replication_20261229/REPORT.md), [Judge Bench design](https://github.com/unforgettableface/crisis-bench/blob/ed41d27a15d87edecf78c69c002edf9f122d8968/research/judge_bench/PREREGISTRATION.md), and [Behavior Bench protocol](https://github.com/unforgettableface/crisis-bench/blob/ed41d27a15d87edecf78c69c002edf9f122d8968/research/handoff_v2/behavior/PROTOCOL.md) (pinned research checkpoint).

## Run locally

Python 3.10+; the app uses the Python standard library. Use a new database for the public demo. Do not point this preview at an existing working database. Keep the listener on localhost: neither interface has authentication.

```sh
python3 -m scripts.seed_mock --db public-demo.sqlite3
python3 -m app.server --db public-demo.sqlite3
```

Open http://127.0.0.1:8765. Try the walkthrough, load the review queue, enter a human rating, and open Scoring report. Sample responses are fictional practice text authored for this release and are not benchmark results. Use a separate empty database if you want to import your own data. The app ships no reference cases or reference grades.

## Offline reports and tests

```sh
python3 -m scripts.demo_report --out demo-output
python3 -m unittest discover -s tests -t . -v
```

The report demo creates a fresh database and applies arbitrary test scores. It writes HTML, JSON and CSV; the numbers describe fixture behavior only. Node.js is used by JavaScript helper tests if installed, not by the app. The main app supports frozen datasets, context-stuffed and multi-turn input, human grading, comparable-run reports, and checksummed restore. The separate one-run grading view runs on localhost:

```sh
python3 -m app.grader --db public-demo.sqlite3 --run RUN_ID --grader reviewer
```

Get a run ID from the seed command or the main app's Runs view. Do not open both servers on the same database at the same time. Keep files containing your own responses, reports, and grades local unless you intend to share them. Review the chosen data and destinations before exporting.

## Credits and license

Project by Jose Ledea, built with AI coding assistance, including Hark. The [MIT License](LICENSE) applies to original project material where applicable. The rubric adapts dimension concepts and includes analog labels from VERA-MH. Spring Care's material stays under the terms in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). See [METHODS.md](METHODS.md). This project is not endorsed or validated by the upstream authors.
