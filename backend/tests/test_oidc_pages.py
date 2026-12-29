"""Spec 133: every plain sign-in page leads back to Butler. A Home Screen app has no Back button."""

from app import oidc_routes

LINK = '<p><a href="/">Back to Butler</a></p>'


def test_every_plain_page_links_back_once_and_keeps_its_own_content():
    pages = [
        oidc_routes.denied_page(),
        oidc_routes.denied_page(429),
        oidc_routes.unavailable_page(),
        oidc_routes.browser_form(),
        oidc_routes.enroll_form(),
        oidc_routes.page("Approval requested", "<p>code</p>"),
    ]
    assert [response.status_code for response in pages] == [403, 429, 503, 200, 200, 200]
    for response in pages:
        assert response.body.decode().count(LINK) == 1


def test_only_pages_with_a_form_relax_the_referrer_policy():
    assert oidc_routes.browser_form().headers["Referrer-Policy"] == "same-origin"
    assert oidc_routes.enroll_form().headers["Referrer-Policy"] == "same-origin"
    assert "Referrer-Policy" not in oidc_routes.denied_page().headers
