# Changelog

## 1.1.0 - 2026-12-17

- C emitter now performs the same structural common-subexpression elimination as the
  Java emitter and emits exact binary64 constants as C99 hexadecimal float literals.
- Added 11 C code-generation checks that compile and execute emitted C; the full test
  suite now has 840 checks.
- Added the 57-expression revision corpus, repeated timing/memory study, budget and
  scalability sweeps, the Java code-generation microbenchmark, and the egg comparison
  harness under experiments/.
- Added RevisionWorker, CodegenBenchmark, CEmissionRegressionTest, and the Rust
  experiments/egg-compare harness.
- Updated test counts, C compiler requirement, and software citation metadata.

## 1.0.0 - 2026-10-21

- Initial release.
