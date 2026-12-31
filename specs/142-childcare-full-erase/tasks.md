# Tasks: spec 142

- [x] T1 Command and record, with SQLite and PostgreSQL tests.
- [x] T2 Start guard.
- [x] T3 Restore of a real older dump, in the database restore test and in the container test.
- [x] T3b First review: the retry and `reconcile` wait for the disk, repeated erases count in the freshness check, and the guard runs at every start of the API's container.
- [x] T3c Second review: the start check uses the API's own role, and the restore steps keep everything stopped until all recovery checks are done.
- [x] T3d Third review: the refusal is described as what it is, with the stop before any repair, and the API's role refuses an old record on a restored later backup.
- [ ] T4 Hosted checks on the exact head.
- [ ] T5 Independent review by a different model family.
- [ ] T6 Owner approval of the design and of the merge.
- [ ] T7 Owner: choose the folder of the record and its second place.
