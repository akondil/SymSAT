#!/usr/bin/env python3
"""Generate code-generation microbenchmark data for the revision corpus.

Runs RevisionWorker to obtain SymSAT's simplified expression for each case, then feeds the
original/simplified pairs to lang.CodegenBenchmark. Requires compiled classes in ../bin.
"""
import argparse
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JAVA = os.environ.get("JAVA", "java")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "experiments/runs/codegen.jsonl"))
    ap.add_argument("--iterations", type=int, default=10)
    ap.add_argument("--node-limit", type=int, default=5000)
    args = ap.parse_args()
    corpus = json.load(open(ROOT / "experiments/cases_revision.json"))["cases"]
    worker_lines = "".join(
        f"{c['id']}\tegraph\t{args.iterations}\t{args.node_limit}\t10000000\t1000000\tast_size\t{c['expression']}\n"
        for c in corpus)
    p = subprocess.run([JAVA, "-cp", "bin", "lang.RevisionWorker"], input=worker_lines,
                       capture_output=True, text=True, check=True)
    simplified = {}
    for line in p.stdout.splitlines():
        d = json.loads(line)
        if d.get("status") == "OK":
            simplified[d["id"]] = d["expression"]
    tsv = "".join(f"{c['id']}\t{c['expression']}\t{simplified[c['id']]}\n"
                  for c in corpus if c["id"] in simplified)
    run = subprocess.run([JAVA, "-cp", "bin", "lang.CodegenBenchmark"], input=tsv,
                         capture_output=True, text=True, check=True)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(run.stdout)
    rows = [json.loads(line) for line in run.stdout.splitlines()]
    print("wrote", out, "cases", len(rows),
          "ok", sum(1 for r in rows if r.get("status") == "OK"),
          "errors", sum(1 for r in rows if r.get("status") != "OK"))


if __name__ == "__main__":
    main()
