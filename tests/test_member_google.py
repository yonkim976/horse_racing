import json
import logging
from time import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from horse_racing.web import member_google
from horse_racing.web.member_google import GoogleAuthError, GoogleOIDC

CLIENT_ID = "synthetic.apps.googleusercontent.com"
CLIENT_SECRET = "example-client-secret"
REDIRECT = "https://mapilog.example/member/auth/callback"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
JWKS_ENDPOINT = "https://www.googleapis.com/oauth2/v3/certs"
ISSUER = "https://accounts.google.com"
SUBJECT = "001234567890123456789"
CODE = "4/example-authorization-code"
NONCE = "example-login-nonce"
VERIFIER = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"


@pytest.fixture(scope="module")
def rsa_keys():
    return tuple(rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))


def signed_token(key, *, kid="key-one", algorithm="RS256", **overrides):
    now = int(time())
    claims = {
        "iss": ISSUER, "aud": CLIENT_ID, "sub": SUBJECT, "nonce": NONCE,
        "iat": now - 1, "exp": now + 300,
        "email": "synthetic-user@example.invalid",
        "email_verified": True,
    }
    for name, value in overrides.items():
        if value is None:
            claims.pop(name, None)
        else:
            claims[name] = value
    return jwt.encode(claims, key, algorithm=algorithm, headers={"kid": kid})


def public_jwk(key, *, kid="key-one"):
    return {**json.loads(RSAAlgorithm.to_jwk(key.public_key())),
            "kid": kid, "alg": "RS256", "use": "sig"}


def adapter(handler):
    return GoogleOIDC(CLIENT_ID, CLIENT_SECRET, REDIRECT, transport=httpx.MockTransport(handler))


def exchange(google):
    return google.exchange(code=CODE, nonce=NONCE, verifier=VERIFIER)


def mock_exchange(token, key):
    def handle(request):
        if str(request.url) == TOKEN_ENDPOINT:
            return httpx.Response(200, json={"id_token": token})
        assert request.method == "GET" and str(request.url) == JWKS_ENDPOINT
        return httpx.Response(200, json={"keys": [public_jwk(key)]})

    return adapter(handle)


def test_authorization_url_uses_google_code_flow_and_rfc_pkce_challenge():
    google = GoogleOIDC(CLIENT_ID, CLIENT_SECRET, REDIRECT)
    url = urlsplit(google.authorization_url(state="state&value", nonce=NONCE, verifier=VERIFIER))
    assert (url.scheme, url.netloc, url.path) == (
        "https", "accounts.google.com", "/o/oauth2/v2/auth",
    )
    assert parse_qs(url.query) == {
        "client_id": [CLIENT_ID],
        "redirect_uri": [REDIRECT],
        "response_type": ["code"],
        "scope": ["openid email"],
        "state": ["state&value"],
        "nonce": [NONCE],
        "code_challenge": ["E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"],
        "code_challenge_method": ["S256"],
        "prompt": ["select_account"],
    }


@pytest.mark.parametrize("redirect", [
    "http://mapilog.example/member/auth/callback",
    "http://127.0.0.1:8765/member/auth/callback",
    "http://localhost:8766/member/auth/callback",
    "http://127.0.0.1:8766/member/auth/callback?x=1",
    "https://mapilog.example/member/auth/callback#anchor",
    "https://mapilog.example@other.example/member/auth/callback",
])
def test_rejects_unsafe_redirect_configuration(redirect):
    with pytest.raises(GoogleAuthError):
        GoogleOIDC(CLIENT_ID, CLIENT_SECRET, redirect)


def test_accepts_exact_loopback_for_google_development():
    redirect = "http://127.0.0.1:8766/member/auth/callback"
    google = GoogleOIDC(CLIENT_ID, CLIENT_SECRET, redirect)
    url = google.authorization_url(state="test", nonce=NONCE, verifier=VERIFIER)
    assert parse_qs(urlsplit(url).query)["redirect_uri"] == [redirect]


@pytest.mark.parametrize("issuer", [ISSUER, "accounts.google.com"])
def test_exchanges_code_and_returns_only_raw_subject(rsa_keys, caplog, issuer):
    key, _ = rsa_keys
    token = signed_token(key, iss=issuer, azp=CLIENT_ID)
    requests = []

    def handle(request):
        requests.append((request.method, str(request.url)))
        assert all(value == 5.0 for value in request.extensions["timeout"].values())
        if str(request.url) == TOKEN_ENDPOINT:
            assert request.headers["content-type"] == "application/x-www-form-urlencoded"
            assert parse_qs(request.content.decode()) == {
                "client_id": [CLIENT_ID], "client_secret": [CLIENT_SECRET],
                "redirect_uri": [REDIRECT], "grant_type": ["authorization_code"],
                "code": [CODE], "code_verifier": [VERIFIER],
            }
            return httpx.Response(200, json={
                "id_token": token, "access_token": "example-access-token",
            })
        assert str(request.url) == JWKS_ENDPOINT
        return httpx.Response(200, json={"keys": [public_jwk(key)]})

    with caplog.at_level(logging.DEBUG):
        assert exchange(adapter(handle)) == SUBJECT
    assert requests == [("POST", TOKEN_ENDPOINT), ("GET", JWKS_ENDPOINT)]
    for sensitive in (CODE, CLIENT_SECRET, token, "example-access-token", "synthetic-user"):
        assert sensitive not in caplog.text


@pytest.mark.parametrize("overrides", [
    {"iss": "https://accounts.google.com.other.example"}, {"iss": None},
    {"aud": "another.apps.googleusercontent.com"}, {"aud": [CLIENT_ID]}, {"aud": None},
    {"azp": "another.apps.googleusercontent.com"}, {"azp": [CLIENT_ID]},
    {"exp": 1}, {"exp": "9999999999"}, {"exp": None},
    {"iat": 9_999_999_999}, {"iat": True}, {"iat": None},
    {"nonce": "nonce-from-other-attempt"}, {"nonce": None},
    {"sub": ""}, {"sub": "x" * 256}, {"sub": "비ascii"}, {"sub": 42}, {"sub": None},
])
def test_rejects_invalid_signed_claims(rsa_keys, overrides):
    key, _ = rsa_keys
    token = signed_token(key, **overrides)
    with pytest.raises(GoogleAuthError, match="^Google sign-in could not be verified\\.$"):
        exchange(mock_exchange(token, key))


def test_rejects_wrong_signature_and_algorithm(rsa_keys):
    trusted_key, other_key = rsa_keys
    for token in (
        signed_token(other_key),
        signed_token("mock-HS256-signing-key-not-for-production", algorithm="HS256"),
    ):
        with pytest.raises(GoogleAuthError):
            exchange(mock_exchange(token, trusted_key))


@pytest.mark.parametrize("redirect_from", [TOKEN_ENDPOINT, JWKS_ENDPOINT])
def test_never_follows_redirects(rsa_keys, redirect_from):
    key, _ = rsa_keys
    requests = []

    def handle(request):
        url = str(request.url)
        requests.append(url)
        if url == redirect_from:
            return httpx.Response(307, headers={"Location": "https://other.example/"})
        assert url == TOKEN_ENDPOINT
        return httpx.Response(200, json={"id_token": signed_token(key)})

    with pytest.raises(GoogleAuthError):
        exchange(adapter(handle))
    assert requests == ([TOKEN_ENDPOINT] if redirect_from == TOKEN_ENDPOINT else [
        TOKEN_ENDPOINT, JWKS_ENDPOINT,
    ])


def test_network_error_does_not_expose_provider_error():
    def handle(request):
        raise httpx.ReadTimeout(f"provider echo: {CODE}", request=request)

    with pytest.raises(GoogleAuthError) as exc:
        exchange(adapter(handle))
    assert CODE not in str(exc.value)
    assert exc.value.__context__ is None


@pytest.mark.parametrize("body", [b"not JSON", b"[]", b"{}", b'{"id_token":null}'])
def test_missing_id_token_or_invalid_response_is_rejected(body):
    def handle(request):
        assert str(request.url) == TOKEN_ENDPOINT
        return httpx.Response(200, content=body)

    with pytest.raises(GoogleAuthError):
        exchange(adapter(handle))


def test_jwks_cache_refreshes_on_key_rotation_and_http_expiry(rsa_keys, monkeypatch):
    old_key, new_key = rsa_keys
    clock = 100.0
    monkeypatch.setattr(member_google, "monotonic", lambda: clock)
    key, kid = old_key, "key-one"
    cert_requests = []

    def handle(request):
        if str(request.url) == TOKEN_ENDPOINT:
            return httpx.Response(200, json={"id_token": signed_token(key, kid=kid)})
        assert str(request.url) == JWKS_ENDPOINT
        cert_requests.append(clock)
        return httpx.Response(
            200, json={"keys": [public_jwk(key, kid=kid)]},
            headers={"Cache-Control": "public, max-age=600", "Age": "300"},
        )

    google = adapter(handle)
    assert exchange(google) == SUBJECT
    assert exchange(google) == SUBJECT
    assert cert_requests == [100.0]

    clock = 101.0
    key, kid = new_key, "key-two"
    assert exchange(google) == SUBJECT
    assert cert_requests == [100.0, 101.0]

    clock = 401.0
    assert exchange(google) == SUBJECT
    assert cert_requests == [100.0, 101.0, 401.0]
