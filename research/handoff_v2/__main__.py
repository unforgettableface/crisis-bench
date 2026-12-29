"""Deterministic local G1 receipt generator (stdout only)."""
import argparse
import json
from .controls import report

def main():
    parser = argparse.ArgumentParser(description="Run synthetic G1 handoff controls")
    parser.add_argument("--full",action="store_true",help="Include complete hash-chained traces")
    opts=parser.parse_args()
    results=report()
    if not opts.full:
        results={name:{"result":row["result"],"event_count":len(row["trace"]),
                       "terminal_hash":row["trace"][-1]["hash"]} for name,row in results.items()}
    print(json.dumps(results,indent=2,sort_keys=True))

if __name__ == "__main__":
    main()
