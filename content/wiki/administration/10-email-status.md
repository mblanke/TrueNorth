---
title: Email status
parent: first-day
tags: administration,first-day,email
---

# Email status

Email is **optional**. Without it TrueNorth still works, but sends nothing:

- no roll-call onboarding emails;
- no day-before reminders;
- no seat-forfeit notices;
- no calendar invites.

## How it is configured

The relay is set by installer variables: `tn_smtp_host`, `tn_smtp_port` (587), `tn_smtp_security` (`starttls`, `tls` or `none`), `tn_smtp_username`, `tn_smtp_from_address`, and the relay password (held by the site's custodians). An empty host means email is off. On a site installed from the install guide, SMTP is parked: `tn_smtp_host` is deliberately left unset.

To turn it on, the platform operator sets the `tn_smtp_*` variables in the site's installer settings and re-runs the installer (see [Changing installer settings](wiki:administration/first-day)). It re-renders the API's environment and brings the API back up with the relay configured, and the banner goes away.

## The banner

While email is off, every admin sees a red banner on every page:

> Email is not configured: onboarding emails, reminders and calendar invites are not being sent.

It cannot be dismissed. Its **Set up email** link opens a help page bundled in the app, so an air-gapped site can read it. Instructors see a matching warning on the roll call.

## While email is off, tell instructors

- Students must be told by other means to sign in.
- A roll-call Student who nobody could notify (email off, a refused send, the daily limit) **keeps their seat** even if they have not signed in 2 hours after the first session starts. The roll call shows "not notified — seat kept". Instructors must get them signed in, or remove them.

## Check it

**Admin → Admin → System Health → Email** shows **Configured** or **Not configured: nothing is emailed**. The platform administrator also sees the relay and **Send test email** (to your own address; once a minute; audited).

## Alert email is separate

Email for monitoring alerts is a different setting from this one (see [Health and status](wiki:administration/health-and-status)). Out of the box, alerts are not delivered anywhere; read them on the server.
