#!/usr/bin/env python3
"""Revision study for SymSAT: repeated timings, memory, budgets, scalability, egg/SymPy comparison.
Requires JDK (compiled sources in ../bin), Python+SymPy, and the egg-compare binary if egg is enabled.
"""
import argparse
import hashlib
import json
import os
import platform
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path

import sympy as sp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from revision_tools import parse, to_sexpr, parse_sexpr, nodes, to_sympy

JAVA = os.environ.get("JAVA", "java")
def _find_egg_bin():
    candidates = []
    env = os.environ.get("EGG_BIN")
    if env:
        candidates.append(Path(env))
    candidates += [
        ROOT.parent / "egg-compare/target/release/egg-compare",
        ROOT / "experiments/egg-compare/target/release/egg-compare",
        ROOT / "egg-compare/target/release/egg-compare",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return env or str(candidates[0])

EGG_BIN = _find_egg_bin()
REPEATS = 7
WARMUPS = 2


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def stats(values):
    values = sorted(values)
    if not values:
        return None
    def q(p):
        if len(values) == 1:
            return values[0]
        k = (len(values) - 1) * p
        lo = int(k)
        hi = min(lo + 1, len(values) - 1)
        return values[lo] + (values[hi] - values[lo]) * (k - lo)
    return {"n": len(values), "median": statistics.median(values), "q1": q(0.25),
            "q3": q(0.75), "min": values[0], "max": values[-1]}


def java_lines(cases, engine="egraph", iterations=10, node_limit=5000,
               max_work=10_000_000, max_bindings=1_000_000, metric="ast_size"):
    return "".join(
        f"{c['id']}\t{engine}\t{iterations}\t{node_limit}\t{max_work}\t{max_bindings}\t{metric}\t{c['expression']}\n"
        for c in cases)


def run_worker(cmd, text):
    p = subprocess.run(cmd, input=text, capture_output=True, text=True)
    out = []
    for line in p.stdout.splitlines():
        try:
            out.append(json.loads(line))
        except Exception:
            out.append({"status": "ERROR", "error": "unparseable: " + line[:200]})
    return out, p.stderr


def sympy_expr(text):
    return to_sympy(parse(text))


def equiv(a, b):
    try:
        return sp.simplify(a - b) == 0
    except Exception:
        return False


def output_tree(engine, d):
    if d.get("status") != "OK":
        return None
    try:
        if engine == "egg":
            return parse_sexpr(d["expression"])
        return parse(d["expression"])
    except Exception:
        return None


def timing_study(cases, args):
    java_cases = cases
    lines = java_lines(java_cases)
    egg_lines = "".join(f"{c['id']}\tegg\t10\t5000\t{to_sexpr(parse(c['expression']))}\n" for c in cases)

    observations = []

    def record(engine, c, d, rep, common_out, out_nodes, equivalent, elapsed_ns):
        observations.append({
            "case": c["id"], "family": c["family"], "engine": engine, "rep": rep,
            "status": d.get("status", "ERROR"), "elapsed_ns": elapsed_ns,
            "expression": d.get("expression"), "output_nodes_common": out_nodes,
            "input_nodes_common": nodes(parse(c["expression"])),
            "engine_output_nodes": d.get("output_nodes"),
            "eclasses": (d.get("search") or {}).get("eclasses", d.get("eclasses")),
            "enodes": (d.get("search") or {}).get("enodes", d.get("enodes")),
            "stop_reason": (d.get("search") or {}).get("stop_reason", d.get("stop_reason", "NOT_REPORTED")),
            "iterations": (d.get("search") or {}).get("iterations", d.get("iterations")),
            "work_units": (d.get("search") or {}).get("work_units"),
            "binding_records": (d.get("search") or {}).get("binding_records"),
            "equivalent": equivalent,
        })

    # --- Java engines (one persistent process per engine) ---
    for engine in ("egraph", "local_greedy"):
        # warmups
        for w in range(WARMUPS):
            shuffled = java_cases[:]
            random.Random(100 + w).shuffle(shuffled)
            run_worker([JAVA, "-cp", "bin", "lang.RevisionWorker"],
                       java_lines(shuffled, engine=engine))
        for rep in range(REPEATS):
            shuffled = java_cases[:]
            random.Random(1000 + rep).shuffle(shuffled)
            results, err = run_worker([JAVA, "-cp", "bin", "lang.RevisionWorker"],
                                      java_lines(shuffled, engine=engine))
            by_id = {d.get("id"): d for d in results}
            for c in shuffled:
                d = by_id.get(c["id"])
                if d is None:
                    record(engine, c, {"status": "ERROR", "error": "missing"}, rep, None, None, False, None)
                    continue
                t = output_tree(engine, d)
                out_nodes = nodes(t) if t is not None else None
                eq = False
                if t is not None:
                    eq = equiv(sympy_expr(c["expression"]), to_sympy(t))
                record(engine, c, d, rep, t, out_nodes, eq, d.get("elapsed_ns"))

    # --- SymPy ---
    parsed = [(c, sympy_expr(c["expression"])) for c in cases]
    for w in range(WARMUPS):
        for c, e in parsed:
            try:
                sp.simplify(e)
            except Exception:
                pass
    for rep in range(REPEATS):
        shuffled = [(c, e) for c, e in parsed]
        random.Random(2000 + rep).shuffle(shuffled)
        for c, e in shuffled:
            try:
                start = time.perf_counter_ns()
                out = sp.simplify(e)
                elapsed = time.perf_counter_ns() - start
                text_out = str(out)
                t = parse(text_out)
                eq = equiv(e, out)
                d = {"id": c["id"], "status": "OK", "expression": text_out, "elapsed_ns": elapsed}
                record("sympy", c, d, rep, t, nodes(t), eq, elapsed)
            except Exception as ex:
                record("sympy", c, {"status": "ERROR", "error": str(ex)}, rep, None, None, False, None)

    # --- Egg (native) ---
    if args.egg and Path(EGG_BIN).exists():
        for w in range(WARMUPS):
            shuffled = cases[:]
            random.Random(300 + w).shuffle(shuffled)
            el = "".join(f"{c['id']}\tegg\t10\t5000\t{to_sexpr(parse(c['expression']))}\n" for c in shuffled)
            run_worker([EGG_BIN], el)
        for rep in range(REPEATS):
            shuffled = cases[:]
            random.Random(3000 + rep).shuffle(shuffled)
            el = "".join(f"{c['id']}\tegg\t10\t5000\t{to_sexpr(parse(c['expression']))}\n" for c in shuffled)
            results, err = run_worker([EGG_BIN], el)
            by_id = {d.get("id"): d for d in results}
            for c in shuffled:
                d = by_id.get(c["id"])
                if d is None:
                    record("egg", c, {"status": "ERROR", "error": "missing"}, rep, None, None, False, None)
                    continue
                t = output_tree("egg", d)
                out_nodes = nodes(t) if t is not None else None
                eq = False
                if t is not None:
                    eq = equiv(sympy_expr(c["expression"]), to_sympy(t))
                record("egg", c, d, rep, t, out_nodes, eq, d.get("elapsed_ns"))
    return observations


def summarize(observations):
    # per case/engine medians from measured repetitions
    groups = {}
    for o in observations:
        groups.setdefault((o["engine"], o["case"]), []).append(o)
    per_case = []
    for (engine, case), obs in sorted(groups.items()):
        ok = [o for o in obs if o["status"] == "OK"]
        times = [o["elapsed_ns"] for o in ok if o["elapsed_ns"] is not None]
        outs = [o["output_nodes_common"] for o in ok if o["output_nodes_common"] is not None]
        stops = {}
        for o in ok:
            stops[o["stop_reason"]] = stops.get(o["stop_reason"], 0) + 1
        per_case.append({
            "engine": engine, "case": case, "family": obs[0]["family"],
            "successful": len(ok), "errors": len(obs) - len(ok),
            "median_ns": statistics.median(times) if times else None,
            "output_nodes": statistics.median(outs) if outs else None,
            "equivalent": all(o["equivalent"] for o in ok) if ok else False,
            "stop_reasons": stops,
            "eclasses": next((o["eclasses"] for o in ok if o["eclasses"] is not None), None),
            "enodes": next((o["enodes"] for o in ok if o["enodes"] is not None), None),
        })
    # aggregate per engine and family
    by_engine = {}
    for pc in per_case:
        e = by_engine.setdefault(pc["engine"], {"cases": 0, "correct": 0, "times": [], "reductions": []})
        e["cases"] += 1
        e["correct"] += 1 if pc["equivalent"] else 0
        if pc["median_ns"] is not None:
            e["times"].append(pc["median_ns"])
        inp = next((o["input_nodes_common"] for o in observations if o["case"] == pc["case"]), None)
        if inp and pc["output_nodes"] is not None:
            e["reductions"].append(100.0 * (inp - pc["output_nodes"]) / inp)
    engine_summary = {}
    for engine, e in by_engine.items():
        engine_summary[engine] = {
            "cases": e["cases"], "correct": e["correct"],
            "time_ms": stats([t / 1e6 for t in e["times"]]) if e["times"] else None,
            "reduction_pct": stats(e["reductions"]) if e["reductions"] else None,
        }
    by_family = {}
    for pc in per_case:
        key = (pc["engine"], pc["family"])
        f = by_family.setdefault(key, {"n": 0, "correct": 0, "times": [], "reductions": []})
        f["n"] += 1
        f["correct"] += 1 if pc["equivalent"] else 0
        if pc["median_ns"] is not None:
            f["times"].append(pc["median_ns"] / 1e6)
        inp = next((o["input_nodes_common"] for o in observations if o["case"] == pc["case"]), None)
        if inp and pc["output_nodes"] is not None:
            f["reductions"].append(100.0 * (inp - pc["output_nodes"]) / inp)
    family_summary = []
    for (engine, family), f in sorted(by_family.items()):
        family_summary.append({
            "engine": engine, "family": family, "n": f["n"], "correct": f["correct"],
            "median_time_ms": statistics.median(f["times"]) if f["times"] else None,
            "median_reduction_pct": statistics.median(f["reductions"]) if f["reductions"] else None,
        })
    return per_case, engine_summary, family_summary


def memory_study(cases, args):
    rows = []
    # Java per-process peak RSS
    for engine in ("egraph", "local_greedy"):
        for c in cases:
            line = java_lines([c], engine=engine)
            p = subprocess.run([JAVA, "-cp", "bin", "lang.RevisionWorker"], input=line,
                               capture_output=True, text=True)
            try:
                d = json.loads(p.stdout.splitlines()[0])
                rss = d.get("peak_rss_kb")
            except Exception:
                rss = None
            rows.append({"case": c["id"], "family": c["family"], "engine": engine, "peak_rss_kb": rss})
    # baseline Java: trivial expression
    p = subprocess.run([JAVA, "-cp", "bin", "lang.RevisionWorker"],
                       input="base\tegraph\t10\t5000\t10000000\t1000000\tast_size\t1\n",
                       capture_output=True, text=True)
    try:
        baseline_java = json.loads(p.stdout.splitlines()[0]).get("peak_rss_kb")
    except Exception:
        baseline_java = None
    # SymPy fresh process
    script = (
        "import sys,resource\n"
        "sys.path.insert(0, %r)\n"
        "from revision_tools import parse, to_sympy\n"
        "import sympy as sp\n"
        "e=to_sympy(parse(sys.argv[1]))\n"
        "r=sp.simplify(e)\n"
        "print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)\n"
    ) % str(ROOT / "experiments")
    base_script = (
        "import sys,resource\n"
        "sys.path.insert(0, %r)\n"
        "from revision_tools import parse, to_sympy\n"
        "import sympy as sp\n"
        "print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)\n"
    ) % str(ROOT / "experiments")
    p = subprocess.run([sys.executable, "-c", base_script], capture_output=True, text=True)
    baseline_py = int(p.stdout.strip()) if p.stdout.strip().isdigit() else None
    for c in cases:
        p = subprocess.run([sys.executable, "-c", script, c["expression"]], capture_output=True, text=True)
        rss = int(p.stdout.strip()) if p.stdout.strip().isdigit() else None
        rows.append({"case": c["id"], "family": c["family"], "engine": "sympy",
                     "peak_rss_kb": rss})
    # Egg per-process peak RSS via /usr/bin/time -v
    baseline_egg = None
    if args.egg and Path(EGG_BIN).exists():
        def egg_rss(sexpr):
            p = subprocess.run(["/usr/bin/time", "-v", EGG_BIN], input=f"m\tegg\t10\t5000\t{sexpr}\n",
                               capture_output=True, text=True)
            for line in p.stderr.splitlines():
                if "Maximum resident set size" in line:
                    return int(line.split(":")[1].strip())
            return None
        baseline_egg = egg_rss("1")
        for c in cases:
            rows.append({"case": c["id"], "family": c["family"], "engine": "egg",
                         "peak_rss_kb": egg_rss(to_sexpr(parse(c["expression"])))})
    baseline = {"java_kb": baseline_java, "python_sympy_kb": baseline_py, "egg_kb": baseline_egg}
    return rows, baseline


def budget_study(cases, args):
    selected = {c["id"] for c in cases if c["id"] in {
        "scaled_cancel-05", "nested_cancel-05", "trigonometric-05",
        "distribution_identity-05", "binomial_identity-04", "sum_scaling-05",
        "trig_sum-04", "application-02", "rational_arithmetic-05"}}
    chosen = [c for c in cases if c["id"] in selected]
    rows = []
    for kind, values in (("iterations", [1, 2, 3, 4, 5, 6, 8, 10, 15]),
                         ("node_limit", [250, 500, 1000, 2000, 5000, 10000])):
        for v in values:
            kwargs = dict(iterations=10, node_limit=5000)
            if kind == "iterations":
                kwargs["iterations"] = v
            else:
                kwargs["node_limit"] = v
            results, err = run_worker([JAVA, "-cp", "bin", "lang.RevisionWorker"],
                                      "".join(
                                          f"{c['id']}\tegraph\t{kwargs['iterations']}\t{kwargs['node_limit']}\t10000000\t1000000\tast_size\t{c['expression']}\n"
                                          for c in chosen))
            for c, d in zip(chosen, results):
                s = d.get("search") or {}
                rows.append({"case": c["id"], "family": c["family"], "parameter": kind, "value": v,
                             "status": d.get("status"), "expression": d.get("expression"),
                             "output_nodes": s.get("output_nodes"), "eclasses": s.get("eclasses"),
                             "enodes": s.get("enodes"), "iterations": s.get("iterations"),
                             "stop_reason": s.get("stop_reason"), "elapsed_ns": d.get("elapsed_ns"),
                             "work_units": s.get("work_units")})
    # Work-limit sweep on the selected cases
    for w in (1000, 10000, 100000, 1000000, 10000000):
        results, err = run_worker([JAVA, "-cp", "bin", "lang.RevisionWorker"],
                                  "".join(
                                      f"{c['id']}\tegraph\t10\t5000\t{w}\t1000000\tast_size\t{c['expression']}\n"
                                      for c in chosen))
        for c, d in zip(chosen, results):
            s = d.get("search") or {}
            rows.append({"case": c["id"], "family": c["family"], "parameter": "work_limit", "value": w,
                         "status": d.get("status"), "expression": d.get("expression"),
                         "output_nodes": s.get("output_nodes"), "eclasses": s.get("eclasses"),
                         "enodes": s.get("enodes"), "iterations": s.get("iterations"),
                         "stop_reason": s.get("stop_reason"), "elapsed_ns": d.get("elapsed_ns"),
                         "work_units": s.get("work_units")})
    # Table-1 setting (8 iterations, 2000 nodes) vs default (10, 5000) on all cases
    for label, it, nl in (("table1", 8, 2000), ("default", 10, 5000)):
        results, err = run_worker([JAVA, "-cp", "bin", "lang.RevisionWorker"],
                                  "".join(
                                      f"{c['id']}\tegraph\t{it}\t{nl}\t10000000\t1000000\tast_size\t{c['expression']}\n"
                                      for c in cases))
        for c, d in zip(cases, results):
            s = d.get("search") or {}
            rows.append({"case": c["id"], "family": c["family"], "parameter": "table1_vs_default",
                         "value": label, "status": d.get("status"), "expression": d.get("expression"),
                         "output_nodes": s.get("output_nodes"), "eclasses": s.get("eclasses"),
                         "enodes": s.get("enodes"), "iterations": s.get("iterations"),
                         "stop_reason": s.get("stop_reason"), "elapsed_ns": d.get("elapsed_ns"),
                         "work_units": s.get("work_units")})
    return rows


def scaling_study(args):
    cases = []
    for n in range(2, 11):
        expr = "+".join(f"(x*{i})/{i}" for i in range(2, 2 + n))
        cases.append({"id": f"scale_sum-{n:02d}", "family": "sum_scaling",
                      "expression": expr, "reference": f"{n}*x"})
    for n in range(1, 9):
        expr = "+".join(f"(sin(x{i})^2+cos(x{i})^2)" for i in range(1, n + 1))
        cases.append({"id": f"scale_trig-{n:02d}", "family": "trig_sum",
                      "expression": expr, "reference": str(n)})
    rows = []
    for label, kwargs in (("default", dict(iterations=10, node_limit=5000)),
                          ("wide", dict(iterations=10, node_limit=20000))):
        lines = "".join(
            f"{c['id']}\tegraph\t{kwargs['iterations']}\t{kwargs['node_limit']}\t10000000\t1000000\tast_size\t{c['expression']}\n"
            for c in cases)
        results, err = run_worker([JAVA, "-cp", "bin", "lang.RevisionWorker"], lines)
        for c, d in zip(cases, results):
            s = d.get("search") or {}
            rows.append({"case": c["id"], "family": c["family"], "setting": label,
                         "expression": c["expression"], "status": d.get("status"),
                         "output_nodes": s.get("output_nodes"), "eclasses": s.get("eclasses"),
                         "enodes": s.get("enodes"), "iterations": s.get("iterations"),
                         "stop_reason": s.get("stop_reason"), "elapsed_ns": d.get("elapsed_ns"),
                         "work_units": s.get("work_units"), "reference": c["reference"]})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "experiments/runs/revision-20261217-v1"))
    ap.add_argument("--egg", action="store_true")
    ap.add_argument("--skip-memory", action="store_true")
    ap.add_argument("--skip-budget", action="store_true")
    ap.add_argument("--skip-scaling", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    corpus = json.load(open(ROOT / "experiments/cases_revision.json"))
    cases = corpus["cases"]
    # Validate corpus
    for c in cases:
        e, r = sympy_expr(c["expression"]), sympy_expr(c["reference"])
        if not equiv(e, r):
            raise SystemExit("corpus reference mismatch: " + c["id"])
    random.seed(1)
    started = time.time()
    metadata = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "python": platform.python_version(), "sympy": sp.__version__,
        "cpu": platform.processor(),
        "egg_enabled": args.egg,
        "egg_version": "0.9.5" if args.egg else None,
        "repeats": REPEATS, "warmups": WARMUPS,
        "host": platform.platform(),
        "corpus_sha256": sha256(ROOT / "experiments/cases_revision.json"),
        "script_sha256": sha256(__file__),
        "revision_tools_sha256": sha256(ROOT / "experiments/revision_tools.py"),
        "java_sources_sha256": {p.name: sha256(p) for p in sorted((ROOT / "src/lang").glob("*.java"))},
    }
    observations = timing_study(cases, args)
    with open(out / "timings.jsonl", "w") as f:
        for o in observations:
            f.write(json.dumps(o) + "\n")
    per_case, engine_summary, family_summary = summarize(observations)

    if not args.skip_memory:
        mem_rows, mem_base = memory_study(cases, args)
        with open(out / "memory.jsonl", "w") as f:
            for r in mem_rows:
                f.write(json.dumps(r) + "\n")
        mem_summary = {}
        for engine in sorted(set(r["engine"] for r in mem_rows)):
            vals = [r["peak_rss_kb"] / 1024 for r in mem_rows if r["engine"] == engine and r["peak_rss_kb"]]
            mem_summary[engine] = stats(vals)
        metadata["memory_baseline_kb"] = mem_base
        metadata["memory_peak_rss_mb"] = mem_summary
    if not args.skip_budget:
        budget = budget_study(cases, args)
        with open(out / "budgets.jsonl", "w") as f:
            for r in budget:
                f.write(json.dumps(r) + "\n")
    if not args.skip_scaling:
        scaling = scaling_study(args)
        with open(out / "scaling.jsonl", "w") as f:
            for r in scaling:
                f.write(json.dumps(r) + "\n")
    summary = {"cases": len(cases), "observations": len(observations),
               "per_case": per_case, "engine_summary": engine_summary,
               "family_summary": family_summary, "elapsed_seconds": time.time() - started}
    with open(out / "summary.json", "w") as f:
        json.dump(summary, f, indent=2)
    with open(out / "metadata.json", "w") as f:
        json.dump(metadata, f, indent=2)
    print("done", out, "cases", len(cases), "observations", len(observations))
    for e, s in engine_summary.items():
        print(e, "correct", s["correct"], "/", s["cases"], "median_ms", s["time_ms"]["median"] if s["time_ms"] else None,
              "reduction", s["reduction_pct"]["median"] if s["reduction_pct"] else None)


if __name__ == "__main__":
    main()
