# SymSAT

A budgeted equality-saturation DSL for symbolic simplification with exact rational arithmetic.

SymSAT is a domain-specific language and engine for symbolic computation. It combines
declarative user rewrite rules, a bounded equality-saturation (e-graph) engine, exact
arbitrary-precision rational arithmetic, analytical differentiation, an equivalence query,
and numerical code generation to Java and C.

## Requirements

- JDK 21. The C code-generation tests additionally need a C99 compiler (cc).
- The optional egg comparison study needs Rust/Cargo and SymPy (Python 3 with SymPy 1.12).

## Quick start

```bash
bash run.sh 'simplify sin(x)^2 + cos(x)^2 + 4;'
bash run.sh --file prog.txt
bash test.sh          # 840 checks
bash benchmark.sh     # 7-example demonstration (single-run, not a performance study)
```

## Language

```text
rule trig: cos(u)^2 + sin(u)^2 => 1;
prove (sin(x)^2 + cos(x)^2 + 4) == 5;
prove (x * (y + z)) == (x * y + x * z);
let f = (x * 2) / 2 + sin(x)^2 + cos(x)^2;
simplify f;
diff f wrt x;
codegen f as java compute(x);
eval (1/3 + 1/6);
assume x != 0;
simplify x/x;
```

## Repository layout

- `src/lang/` — Java sources (parser, e-graph engine, differentiation, code generation).
- `test.sh`, `run.sh`, `benchmark.sh` — build and run scripts.
- `examples/` — sample programs.
- `experiments/` — frozen corpora and studies (`run_study.py`, `revision_study.py`, `revision_tools.py`, `codegen_study.py`).
- `experiments/egg-compare/` — Rust/egg comparison harness for the revision study.

## Reproducibility study

The frozen 57-expression corpus is `experiments/cases_revision.json`. To reproduce the
revision study, build the egg harness and run:

```bash
cd experiments/egg-compare
cargo build --release
cd ../..
python3 experiments/revision_study.py --egg --out experiments/runs/reproduction
```

The raw results used in the IJSEKE revision are in
`experiments/runs/revision-20261217-v1/`. The Java code-generation microbenchmark can be
regenerated with `python3 experiments/codegen_study.py`.

## Correctness boundaries

- `prove` checks derivability from the active user rules, which are trusted axioms; it is
  not an independent mathematical correctness certificate.
- Search is bounded by deterministic limits (nodes, iterations, work, matches, integer bits),
  not wall-clock time; it does not guarantee global optimality among all equivalent forms.
- Generated code converts exact rational constants to binary64 with round-to-nearest and does
  not guarantee IEEE 754 equivalence between intermediate operations.

## Testing

`bash test.sh` runs 840 checks across semantic, domain, assumption, code generation
(Java and C), simplification, cost-lower-bound, resource-limit, language/CLI, Java
CSE/constant-conversion, and C CSE/constant-conversion groups.

## Citing

If you use SymSAT in research, please cite it via `CITATION.cff` or:

Kondiloğlu, A., & Pehlivan, H. (2026). SymSAT: A budgeted equality-saturation DSL for
symbolic simplification (v1.1.0). Zenodo. https://doi.org/10.5281/zenodo.23536492

## License

MIT — see `LICENSE.txt`.
