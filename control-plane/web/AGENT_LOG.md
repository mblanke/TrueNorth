
## 2026-12-12 (Mac) — ADR 0022 generic Student login implemented

- rc26 staged for the work host (checkout `~/.truenorth-work/checkouts/work-rc26`, verified
  release files, `~/.truenorth-work/NEXT-VISIT-rc26.md`); not installed: needs the office network.
- Owner: Students sign in to TrueNorth with their Student ID and high-side key (ADR 0015);
  exercise ranges keep the template's Student account names with one site-wide password.
- Branch `feat/adr0022-generic-student-login`: `vault_range_student_password` →
  `RANGE_STUDENT_PASSWORD` (API only), Students record a changed password, reset/rebuild puts
  it back, wiki shows only the generic login. Adversarial review: 1 blocker + 5 should-fix,
  all fixed. Gate: all green except the 3 Mac-only ARC² seatbelt tests; web checks run by hand.
- Next: owner sets the vault value at the office install (must not contain student/analyst).
