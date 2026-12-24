# DBS2 Assignment 3: MongoDB

The Epstein files data from assignment 1 (PostgreSQL) are moved to MongoDB.
Ten operations (D1 to F2) read them, and two of them are compared with SQL.

This is the second version. The first one was too complicated, so I started again
with one goal: the code must be short and easy to read.

## Plan

- [x] shared rules: IDs, normalization, dates, money, pages
- [x] collections: rules and indexes
- [x] step 1: prepare PostgreSQL
- [x] step 2: import into MongoDB
- [x] operations D1 to F2
- [x] step 3: check that the import is complete
- [x] step 4: choose the test IDs
- [ ] step 5: compare all operations with SQL
- [x] step 6: tests with invented data and recovery after a fix
- [ ] step 7: benchmark D2 and V2 (hypothesis is written)
- [ ] documentation
