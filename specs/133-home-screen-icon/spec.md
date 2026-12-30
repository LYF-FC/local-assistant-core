# Spec 133: Butler on the phone's Home Screen

Requested by the owner on 29 December 2026. Synthetic engineering only. No migration, grant, role, dependency or outbound
access. Nothing here activates or accepts the family installation. It is separate from phone notifications (spec 132, design
only), which would need it.

## Problem

Added to a phone's Home Screen today, Butler has no icon of its own and opens as an ordinary browser page. Opened full screen,
it would trap people: iOS shows no Back or Reload button there, and the server's sign-in pages have no link.

## Requirements

- R1. "Add to Home Screen" gives a Butler icon and name, and opens Butler full screen at its start page.
- R2. The icon files and the manifest hold nothing private and are served without sign-in, from Butler itself.
- R3. Every plain sign-in page links back to Butler. A person who waits for approval can check again without a reload button.
- R4. Sign-in, sessions, browser approval and revocation are unchanged. The Home Screen app gets no access of its own.
- R5. No service worker, offline copy, push registration or permission request.

## Expected on iPhone, to be checked on a real phone

- iOS keeps the Home Screen app's cookies apart from Safari's. It counts as another browser: it needs its own approval, even on
  a phone already approved in Safari, and each can be revoked alone.
- The provider's page is on another address. iOS may show it in a sheet over Butler. The sign-in must end inside Butler, with
  the transaction cookie still present. This has failed in some iOS versions.

## Out of scope

Notifications (spec 132), offline use, an App Store app, and a new layout for small screens.
