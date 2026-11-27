# Benchmark MongoDB vs PostgreSQL

- `hypothesis.md` – written before measuring
- `run_bench.py` – first run separately, then ≥ 10 measured runs per case, alternating systems (saved seed), same timeout
- `plans/` – `EXPLAIN (ANALYZE, BUFFERS)` and `explain("executionStats")`, taken outside the timing
- `results/` – single times, median, max, number of DB commands, answer bytes (`raw/` is not in Git)
