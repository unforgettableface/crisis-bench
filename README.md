# Crisis Bench

A local research tool for collecting, reviewing, and reporting human ratings of AI responses. It is not a crisis service, clinical assessment, safety certification, or medical advice. It does not call model providers or grade responses automatically.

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
