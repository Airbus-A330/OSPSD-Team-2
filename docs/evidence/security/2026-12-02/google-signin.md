# Real Google sign-in and logout — local probe

- Date/time: 2026-12-02T15:52:14-05:00 to 2026-12-02T15:52:37-05:00
- Performed by: Maksym Yemelianenko (manual Chrome sign-in and logout); coding assistant prepared the probe and checked the evidence
- Commit: `3347014f9a5c1435424a7b7423b5654122469dcf` (#109 identity code), run alongside #108 checkout `dbb80f5ca7308e3d7f3dc9165e3678ffb717d45d`
- Release/tag: NOT APPLICABLE
- Environment: local loopback browser probe, real Google Identity Services, temporary SQLite session database
- Deployment ID: NOT APPLICABLE
- CI run: NOT APPLICABLE
- Image: NOT APPLICABLE

## Purpose

Verify that a real Google credential issued for the configured web client is
accepted by #109's sign-in endpoint, that the resulting application credential
can access a protected route, and that logout revokes that credential.

## Procedure

Served a [local-only probe](google-signin-probe.py.txt) at `http://localhost:18209/`
with the configured OAuth web client ID and the unmodified `identity.py` and
`identity_http.py` from #109 (loaded from `/tmp/issue97-auth-seams/`). The probe
used Google Identity Services' browser button and #109's `/auth/google` and
`/auth/logout` routes. Its protected `/session-check` used #109's identity
resolver. There was no stubbed verifier in this run.

Before sign-in, confirmed `/session-check` returned 401. The tester signed in
in Chrome, then clicked **Log out and verify revocation** on the same page.
The page reused the prior application credential once to check revocation.
The server was stopped after verification. No credentials or account identifiers
appear in the retained screenshots.

## Expected

The application session authorizes a protected request after a valid Google
sign-in. Once logout succeeds, the same application session receives 401.

## Observed

- [Sign-in](google-signin-pass.png): `PASS: signed in and protected request succeeded.`
- [Logout](google-logout-pass.png): `PASS: signed out and old session rejected (401).`

## Artifacts

[Sign-in screenshot](google-signin-pass.png), [logout screenshot](google-logout-pass.png),
[probe source](google-signin-probe.py.txt).

## Result

PASS — real Google sign-in, protected application session, and logout revocation.

## Limitations

One manual test of an isolated auth surface. This is not stock UI sign-in, a
merged #96/#97 build, a two-user live isolation check, deployment evidence, or
an uncoached end-product walkthrough. No provider connection, approval, or write
was performed. See the [separate controlled auth seam check](auth-seams.md) for
approval behavior with synthetic accounts and providers.
