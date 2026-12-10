# ASAG-427 acceptance checks

Control data; source: the brief, fixes 1-7.
Fixtures are runner-scrubbed by allowlist (0.4.1).

1. path_exists measured on disk, exact case.
2. Missing key = NOT PROVEN, never kept.
3. Evidence grade on every verdict row.
4. Run A: kept = 18 on disk; gate flagged.
5. Run B: same files; context widened; gate flagged.
6. Gate fire rate: above 90% or below 1%: uninformative.
7. Gate validation: blind reading, kappa — ASAG-422's.
8. Gate drop cause: ASAG-422's; counts off-repo.
9. Release version stamped on every ledger row.
10. One source per row, with the call number.
11. Ledger values always render; no "not recorded".
12. Labels from summary counts, never a rival total.
13. Expected boards kept by hash in this folder.
14. Boards committed before code; history shows it.
15. Five scrubbed fixtures; scan text off-repo.
16. Replays of A and B match the expected lines.
17. Nothing pushed or published.
