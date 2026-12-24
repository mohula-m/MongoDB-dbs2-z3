# Use of AI

I used the tool Claude Code (models Claude Opus) for the whole project: for the design, the code, the SQL checks,
the benchmark and the texts.

| Date | What the AI helped with | How it was verified |
|---|---|---|
| 27–29 November 2026 | first version: design, import, operations, SQL checks, benchmark, report | 85 comparisons with SQL, check of all 14 layers, plans of the queries. The detailed record is in the Git history: `git show 67255bf:docs/ai-usage.md` |
| 24 December 2026 | second version: I decided to throw away the first code, because it was too complicated, and to write everything again in a short and simple way. New code, new documentation | the steps below |

How the second version was verified:

- **Import:** `step3_check_import.py` compares the number of rows in all 14 layers with the assignment and with
  PostgreSQL, checks all links to documents and counts the known problems of the source.
- **Operations:** `step5_compare_with_sql.py` compares whole answers with SQL queries over the tables of
  assignment 1. The most frequent value (311 773 documents) is read completely, page after page.
- **Rare cases:** `step6_synthetic_tests.py` has expected answers written by hand.
- **Benchmark:** both systems must return the same answer before anything is measured. The plans of all commands
  are saved in `results/plans`.

Mistakes that were found by these checks and by reading the plans:

- The first version said that MongoDB is 333 times faster in V2. The comparison was not fair: PostgreSQL had no
  index on the date of documents. The second version has this index and a better query, and the result is very different.
- The first SQL query for the values in D2 read the texts of all 4 200 values of the largest document
  (about 120 ms). Now it first chooses the 10 values and only then reads their texts (4 ms).
- The tests of the validators only checked that a wrong document is refused. It could be refused for another reason,
  for example by a unique index. Now they also check the number of the error.
- Two test cases with filters had only one row, so they did not test pages. Now the script chooses cases with
  hundreds of rows.

The documents contain names and personal data. The scripts print only IDs, numbers and OK or ERROR, never
texts or names. The examples in the documentation are invented.
