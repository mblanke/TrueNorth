# ADR 0022: One generic Student login per range build; Students change it

- **Status:** accepted 2026-12-01 (owner decision). **Amends ADR 0013 §3** (credential hardening).
- **Date:** 2026-12-01
- **Code:** none yet. Follows the work-site lab runs of 2026-12-01 (#621, PR #623).

## Context

On 2026-12-01 every lab step of the 20 small-enterprise courses ran on a real range (#621).
Many steps need the Student to sign in as a domain user, and the range had none. PR #623
adds Student domain accounts with generated, per-range passwords, as ADR 0013 §3 requires
(unique password per range, shown only on the audited Credentials panel, never on a wiki
page, rotated on reset and rebuild).

The owner decided the Student side differently: **every range is built with one generic
Student user and password; changing it is up to the Students.** Earlier the same day the
owner added that credentials are in the wiki unless the Students change them, and that a
Student who changes one should record the change.

## Decision

1. **Student accounts use one generic login.** Every account a range template marks
   `student_visible: true` is built with the same site-wide username and password. The
   password is an installer setting (vault, never in the repository), not generated per
   range.
2. **Staff accounts are unchanged.** Every account that is not Student-visible (the built-in
   Administrator, the build login, the firewall admin, probe logins) keeps ADR 0013 §3: a
   unique generated password per range, sealed, revealed only through the audited Credentials
   panel. TrueNorth and the helpdesk manage the VMs with these, so a Student can never lock
   or learn them from the generic login.
3. **The generic login is shown to Students.** It appears on the Student's range page and in
   the range's wiki page. (ADR 0013 §3 "no credentials in wiki pages" now applies to staff
   accounts only.)
4. **Students may change it, and record the change.** A Student who changes a password records
   the new one through the Credentials panel (an audited action), so instructors and the
   helpdesk can still sign in to help. Unrecorded changes are the Student's responsibility.
5. **No rotation of Student accounts on reset or rebuild.** A reset or rebuild puts the generic
   login back (ADR 0013 §3's Student rotation is superseded). Staff rotation is unchanged.
6. **Account lockout applies to Student accounts only** (a fine-grained password policy on the
   Student group), never to the accounts TrueNorth uses to manage the VMs.
7. **Certification.** The template-password check of ADR 0013 §3 still applies to every staff
   account (the template build password must be refused). The generic Student password is a
   different value and is expected to work.

## Consequences

- Students and instructors stop needing the Credentials panel to start a lab; course text
  can name the generic login.
- Anyone who has been a Student on this site knows the generic Student login. That is
  acceptable because each range is isolated on its own VLANs (ADR 0013 §4), so the login
  opens only the range a Student can already reach, and staff accounts stay unique.
- Work: the credential service treats Student-visible accounts as the generic login; range
  wiki pages show it; a "record my new password" action for Students on the Credentials
  panel; reset and rebuild restore it; lockout as a fine-grained policy; the certification
  record and its tests adjust; guide 03 (admin) documents the installer setting.
