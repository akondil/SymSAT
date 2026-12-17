# egg comparison harness

This Rust program is used only for the revision study's egg baseline. It defines an
e-graph language with rational constants, a rational constant-folding analysis, and a
rewrite set comparable to SymSAT's defaults, then reports timing, e-graph size, and the
extracted AST.

## Build

    cargo build --release

## Input format

Each line has five tab-separated fields:

    id<TAB>egg<TAB>iterations<TAB>node_limit<TAB>s-expression

The study script feeds this program automatically; run the study from the repository root
with python3 experiments/revision_study.py --egg --out experiments/runs/reproduction.
