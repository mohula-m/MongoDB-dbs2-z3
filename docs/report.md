# Z3 – final report

## 1. Environment
Versions (MongoDB, PostgreSQL, Python, drivers), CPU, RAM, disk, OS, Docker limits, snapshot, schema version.

## 2. Final model and changes since the checkpoint

## 3. Import and preparation costs
Build time per step, data and index sizes per collection, cost of derived copies.

## 4. Completeness and correctness
Source rows vs stored data for all 14 layers, known source problems, reference checks,
SQL checks of D1–F2, test cases (incl. synthetic ones, kept apart).

## 5. MongoDB vs PostgreSQL
Hypothesis (written before measuring), queries side by side, results, plans, answers to the five questions,
scenario change F2 25 % / D2 7 %.

## 6. Recovery after a source correction
Document metadata fix; one transaction amount fix: source of truth, affected copies, indexes, summaries, procedure.
