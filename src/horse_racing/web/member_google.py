"""Exchange a member's Google authorization code for a verified account identifier."""

import base64
import hashlib
import hmac
import re
from threading import Lock
from time import monotonic
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from jwt.algorithms import RSAAlgorithm

_AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
_JWKS_ENDPOINT = "https://www.googleapis.com/oauth2/v3/certs"
_ISSUERS = ("https://accounts.google.com", "accounts.google.com")
_VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")
_TIMEOUT = 5.0
_LOCAL_REDIRECT_URI = "http://127.0.0.1:8766/member/auth/callback"


class GoogleAuthError(Exception):
    """The Google sign-in attempt could not be completed."""

    def __init__(self) -> None:
        super().__init__("Google sign-in could not be verified.")


class GoogleOIDC:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not (client_id and client_secret and _valid_redirect_uri(redirect_uri)):
            raise GoogleAuthError()
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri
        self._transport = transport
        self._keys: dict[str, RSAPublicKey] = {}
        self._keys_expire_at = 0.0
        self._key_lock = Lock()

    def authorization_url(self, *, state: str, nonce: str, verifier: str) -> str:
        if not (state and nonce and _VERIFIER.fullmatch(verifier)):
            raise GoogleAuthError()
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        query = urlencode({
            "client_id": self._client_id,
            "redirect_uri": self._redirect_uri,
            "response_type": "code",
            "scope": "openid email",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        })
        return f"{_AUTHORIZATION_ENDPOINT}?{query}"

    def exchange(self, *, code: str, nonce: str, verifier: str) -> str:
        if not (code and len(code) <= 4096 and nonce and _VERIFIER.fullmatch(verifier)):
            raise GoogleAuthError()
        try:
            with httpx.Client(
                timeout=_TIMEOUT,
                follow_redirects=False,
                trust_env=False,
                transport=self._transport,
            ) as client:
                response = client.post(_TOKEN_ENDPOINT, data={
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                    "redirect_uri": self._redirect_uri,
                    "grant_type": "authorization_code",
                    "code": code,
                    "code_verifier": verifier,
                })
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict) or not isinstance(payload.get("id_token"), str):
                    raise GoogleAuthError()
                return self._verified_subject(client, payload["id_token"], nonce)
        except (
            httpx.HTTPError, jwt.PyJWTError, ValueError, TypeError, OverflowError, RecursionError,
        ):
            pass
        raise GoogleAuthError()

    def _verified_subject(self, client: httpx.Client, token: str, nonce: str) -> str:
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid:
            raise GoogleAuthError()
        claims = jwt.decode(
            token,
            key=self._signing_key(client, kid),
            algorithms=["RS256"],
            audience=self._client_id,
            issuer=_ISSUERS,
            options={
                "require": ["iss", "aud", "exp", "iat", "nonce", "sub"],
                "strict_aud": True,
            },
        )
        subject = claims["sub"]
        token_nonce = claims["nonce"]
        if (
            ("azp" in claims and claims["azp"] != self._client_id)
            or type(claims["iat"]) is not int
            or type(claims["exp"]) is not int
            or claims["iat"] >= claims["exp"]
            or not isinstance(token_nonce, str)
            or not hmac.compare_digest(token_nonce.encode(), nonce.encode())
            or not isinstance(subject, str)
            or not 1 <= len(subject) <= 255
            or not subject.isascii()
            or not subject.isprintable()
            or not subject.strip()
        ):
            raise GoogleAuthError()
        return subject

    def _signing_key(self, client: httpx.Client, kid: str) -> RSAPublicKey:
        with self._key_lock:
            if monotonic() < self._keys_expire_at and kid in self._keys:
                return self._keys[kid]

            # Re-read the key set on a fresh but unknown kid so rotation can take effect.
            response = client.get(_JWKS_ENDPOINT)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("keys"), list):
                raise GoogleAuthError()
            keys = {}
            for jwk in payload["keys"]:
                if (
                    not isinstance(jwk, dict)
                    or jwk.get("kty") != "RSA"
                    or jwk.get("alg", "RS256") != "RS256"
                    or jwk.get("use", "sig") != "sig"
                    or not isinstance(jwk.get("kid"), str)
                    or not jwk["kid"]
                ):
                    continue
                key = RSAAlgorithm.from_jwk(jwk)
                if not isinstance(key, RSAPublicKey) or key.key_size < 2048 or jwk["kid"] in keys:
                    raise GoogleAuthError()
                keys[jwk["kid"]] = key
            lifetime = _cache_lifetime(response.headers)
            self._keys = keys if lifetime else {}
            self._keys_expire_at = monotonic() + lifetime
            if kid not in keys:
                raise GoogleAuthError()
            return keys[kid]


def _cache_lifetime(headers: httpx.Headers) -> int:
    directives = {}
    for directive in headers.get("cache-control", "").split(","):
        name, _, value = directive.strip().lower().partition("=")
        directives[name.strip()] = value.strip().strip('"')
    if "no-cache" in directives or "no-store" in directives:
        return 0
    max_age = directives.get("max-age", "0")
    age = headers.get("age", "0").strip()
    if not (re.fullmatch(r"[0-9]{1,10}", max_age) and re.fullmatch(r"[0-9]{1,10}", age)):
        return 0
    return max(0, min(int(max_age) - int(age), 86_400))


def _valid_redirect_uri(value: str) -> bool:
    if value == _LOCAL_REDIRECT_URI:
        return True
    if any(ord(character) <= 32 or character in "\\?#" for character in value):
        return False
    try:
        url = urlsplit(value)
        return (
            url.scheme == "https"
            and bool(url.hostname)
            and url.username is None
            and url.port != 0
        )
    except ValueError:
        return False
