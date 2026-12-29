# Plan: spec 127

1. Caddy: `external-access.caddy` holds the external site and is mounted by the override. The base file imports it when it is
   present and sets `default_sni`, because the reverse proxy may connect without naming a host (R1–R4). The visitor address
   becomes a site variable, so both sites share the same routes and size limits.
2. API: `external_origin` in `config.py`; `origin_of` and `is_external` in `auth_routes.py`; the check in `oidc_routes.py` (R5, R6).
3. `provider_relay.py`, standard library only, on an internal network under the provider's own host name and on one
   host-facing network (R7).
4. `external-access-config.py` and rules in `check_repository.py` (R8, R9).
5. Container phase: `external-access-stack.py` plays the reverse proxy and a phone against the fake provider of spec 122, with
   the provider placed beyond the relay.

Rollback: start without the override file.
