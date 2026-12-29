# Butler on the iPhone's Home Screen (spec 133)

Status: engineering only. Not yet checked on a real phone.

Butler must already open on the phone ([access from outside](EXTERNAL_ACCESS.md)).

## Add it

1. Open Butler's address in Safari.
2. Tap Share, then **Add to Home Screen**, then **Add**.
3. Open Butler from the new icon, not from Safari.
4. Approve it and link the account as for any browser ([steps](OIDC_ACCOUNT_LINKING.md#operator-procedure)). The icon needs its own approval, even if Safari on the same phone is approved. Give it a clear label, for example "Phone A, icon".
5. After the approval, tap **Check again**, then sign in.

## First check, with a test account

| Do | Must happen |
|---|---|
| Sign in from the icon | You end inside Butler, signed in, not in Safari |
| Close Butler fully, open it again | You are still signed in |
| Restart the phone, open it again | Same |
| Request approval, then tap **Back to Butler** | The sign-in page returns |
| Revoke the icon's browser with `revoke-browser` | The next action in Butler asks for a sign-in; Safari's own approval is not affected |
| Download a document | Note what happens: full-screen apps may handle files differently |

If the first line fails, use Safari and report it: phone notifications depend on it.

## Remove it

Delete the icon, then revoke its browser. Deleting the icon alone does not end the approval.
