# Benchmark results

Measured 2026-11-29T00:00:41+00:00, snapshot `133ef9f0a539`, schema 1.0.0.
MongoDB 8.0.4 (4 CPU, 3 GB), PostgreSQL 16.15 (Debian 16.15-1.pgdg13+2) (4 CPU, 3 GB).
Client time in ms; the first run is apart, then the measured runs.

| Case | Cardinality | System | first | median | min | max | ok / failed | DB commands | answer bytes |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| D2 typical document | 3 values (median of documents with values) | mongo | 7.31 | 4.72 | 3.92 | 5.31 | 10 / 0 | 3 | 724 |
|  |  | postgres | 3.9 | 3.29 | 2.75 | 5.28 | 10 / 0 | 4 | 724 |
| D2 most values | 4200 values | mongo | 4.23 | 4.58 | 3.0 | 8.31 | 10 / 0 | 3 | 1947 |
|  |  | postgres | 155.54 | 109.71 | 26.7 | 215.0 | 10 / 0 | 4 | 1947 |
| D2 most events | 352 events | mongo | 3.86 | 3.37 | 2.89 | 3.64 | 10 / 0 | 3 | 2999 |
|  |  | postgres | 2.2 | 2.47 | 2.14 | 2.66 | 10 / 0 | 4 | 2999 |
| V2 typical history, first page | 46 documents (median of values with > 20) | mongo | 3.79 | 3.53 | 3.35 | 4.55 | 10 / 0 | 3 | 4564 |
|  |  | postgres | 1.89 | 2.07 | 1.66 | 3.49 | 10 / 0 | 2 | 4564 |
| V2 most frequent value, first page | 311773 documents | mongo | 5.43 | 5.26 | 4.56 | 10.78 | 10 / 0 | 3 | 4391 |
|  |  | postgres | 4697.59 | 1749.64 | 1510.35 | 2702.81 | 10 / 0 | 2 | 4391 |
| V2 most frequent value, after 10 000 | 311773 documents | mongo | 8.54 | 5.3 | 3.6 | 8.94 | 10 / 0 | 3 | 4186 |
|  |  | postgres | 2877.08 | 1527.77 | 1312.12 | 1917.65 | 10 / 0 | 2 | 4186 |
| V2 most frequent value, after 200 000 | 311773 documents | mongo | 7.49 | 4.88 | 3.49 | 9.38 | 10 / 0 | 3 | 4168 |
|  |  | postgres | 1626.46 | 980.3 | 945.22 | 1817.27 | 10 / 0 | 2 | 4168 |
| prepare cursor: after 10 000 |  | mongo | 8.08 | 8.01 | 6.2 | 9.91 | 10 / 0 | 2 | 56 |
|  |  | postgres | 977.79 | 1092.25 | 695.36 | 1561.03 | 10 / 0 | 1 | 56 |
| prepare cursor: after 200 000 |  | mongo | 632.67 | 93.36 | 87.29 | 588.38 | 10 / 0 | 2 | 56 |
|  |  | postgres | 1701.66 | 1150.63 | 781.48 | 1646.32 | 10 / 0 | 1 | 56 |

| Case | PostgreSQL median / MongoDB median |
|---|---:|
| D2 typical document | 0.7× |
| D2 most values | 24.0× |
| D2 most events | 0.7× |
| V2 typical history, first page | 0.6× |
| V2 most frequent value, first page | 332.6× |
| V2 most frequent value, after 10 000 | 288.3× |
| V2 most frequent value, after 200 000 | 200.9× |
| prepare cursor: after 10 000 | 136.4× |
| prepare cursor: after 200 000 | 12.3× |
