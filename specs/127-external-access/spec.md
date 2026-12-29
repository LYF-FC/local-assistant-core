# Spec 127: access from outside through the household reverse proxy

Requested by the owner on 28 December 2026 ("Yes, start on external access and login lockout fix"), after the direction of
24 December 2026: Synology sign-in and the Synology reverse proxy, not the VPN. Synthetic engineering only. No migration,
database grant or role changes. Nothing here activates or accepts the family installation. It depends on specs 122 and 126.

## Problem

Butler listens on loopback, accepts one origin, and has no network path to the sign-in service. The reverse proxy runs on
another machine, so it can neither reach Butler nor be told apart from any other device at home.

## Requirements

- R1. Off unless `external-access.override.yml` is added. Without it, ports, origins and networks are as before.
- R2. With it, exactly one more port opens, on one named home network address. The database, API and web containers still
  publish nothing.
- R3. That port refuses, with 403 and before any application code, every request without the shared secret and a
  well-formed visitor address. Both are removed before the request goes further and appear in no log.
- R4. The visitor address is trusted from that port only, must be one valid IP address, and drives the limits of specs 122
  and 126. The addresses of one IPv6 /64 count as one visitor.
- R5. The application accepts two exact origins. `Host` and `Origin` must name the same one.
- R6. The external origin takes no password: refused before any password check, and the form is not shown. The local origin
  offers no provider sign-in. Until the server has said which applies, no password field is shown, except on the home
  computer itself, where the password must stay available.
- R7. The API reaches the sign-in service through a relay to one configured private address, and has no other outbound path.
  TLS runs from the API to the provider, with the certificate checked. The relay holds no secret and bounds connections,
  time and size.
- R8. Inexact, public, loopback or inconsistent settings are refused at start. A script checks them beforehand and prints
  no value.
- R9. Repository policy refuses any other non-loopback port and any other service on the provider networks.

## Out of scope

Real Synology configuration, a second reverse proxy, a port other than 443 on the public name, private certificate
authorities, push notifications, and firewall rules on the Mac.

## Open for the owner

Certificate verification from the Synology to the Mac is not available in the Synology's reverse proxy settings, as far as
the author knows. The remaining risk is stated in the owner guide.
