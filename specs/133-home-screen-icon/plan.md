# Plan: spec 133

1. `frontend/public/`: manifest, one original icon (a bow tie) as SVG and as opaque PNG in the sizes phones ask for (R1, R2).
2. `index.html` names them. The Dockerfile copies the folder; nginx gives the manifest its media type (R1, R2).
3. `page()` in `oidc_routes.py` adds the link back; `OidcSignIn.tsx` adds "Check again" while approval is pending (R3).

The page does not ask to draw under the phone's status bar, so no layout change is needed. Rollback: revert the commit; an icon
already added keeps working as a bookmark.
