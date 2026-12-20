import json
import time
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from app.core.config import Settings
from app.core.crypto import AesGcmTokenEncryptor
from app.core.security import SupabaseJWTVerifier
from app.main import create_app
from app.schemas.security import WhatsAppLinkContract


def _generate_ec_keypair() -> tuple[ec.EllipticCurvePrivateKey, dict[str, Any]]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    jwk_str = jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key())
    jwk_dict: dict[str, Any] = json.loads(jwk_str)
    jwk_dict["kid"] = "test-kid-1"
    jwk_dict["use"] = "sig"
    jwk_dict["alg"] = "ES256"
    return private_key, jwk_dict


def _make_settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        supabase_url="https://test.supabase.co",
        supabase_anon_key=SecretStr("sb_publishable_test"),
        supabase_jwt_secret=SecretStr("super-secret-hs256-key-with-32-bytes!"),
        kipps_webhook_secret=SecretStr("kipps-secret-123"),
        n8n_webhook_secret=SecretStr("n8n-secret-456"),
        rate_limit_requests_per_minute=5,
    )


def _sign_es256(
    private_key: ec.EllipticCurvePrivateKey,
    *,
    sub: str = "11111111-1111-1111-1111-111111111111",
    iss: str = "https://test.supabase.co/auth/v1",
    aud: str = "authenticated",
    exp_offset: int = 600,
    role: str = "authenticated",
    app_metadata: dict[str, Any] | None = None,
    kid: str = "test-kid-1",
) -> str:
    now = int(time.time())
    payload: dict[str, Any] = {
        "sub": sub,
        "email": "user@example.com",
        "role": role,
        "iss": iss,
        "aud": aud,
        "iat": now,
        "exp": now + exp_offset,
        "app_metadata": app_metadata or {},
    }
    return jwt.encode(payload, private_key, algorithm="ES256", headers={"kid": kid})


def _mock_jwks_transport(jwk_dict: dict[str, Any]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/.well-known/jwks.json"):
            return httpx.Response(200, json={"keys": [jwk_dict]})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


async def test_jwt_es256_valid_and_invalid_cases() -> None:
    priv, jwk_dict = _generate_ec_keypair()
    other_priv, _ = _generate_ec_keypair()
    settings = _make_settings()
    verifier = SupabaseJWTVerifier(
        settings,
        http_client=httpx.AsyncClient(transport=_mock_jwks_transport(jwk_dict)),
    )

    valid_token = _sign_es256(priv, app_metadata={"roles": ["admin"]})
    user = await verifier.verify_token(valid_token)
    assert str(user.user_id) == "11111111-1111-1111-1111-111111111111"
    assert user.app_metadata["roles"] == ["admin"]

    app = create_app(settings)
    async with app.router.lifespan_context(app):
        app.state.jwt_verifier = verifier
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Valid token -> 200
            r_ok = await client.get(
                "/api/v1/me", headers={"Authorization": f"Bearer {valid_token}"}
            )
            assert r_ok.status_code == 200
            assert "admin" in r_ok.json()["roles"]

            # Missing token -> 401
            assert (await client.get("/api/v1/me")).status_code == 401

            # Expired token -> 401
            expired = _sign_es256(priv, exp_offset=-60)
            assert (
                await client.get("/api/v1/me", headers={"Authorization": f"Bearer {expired}"})
            ).status_code == 401

            # Invalid signature -> 401
            bad_sig = _sign_es256(other_priv)
            assert (
                await client.get("/api/v1/me", headers={"Authorization": f"Bearer {bad_sig}"})
            ).status_code == 401

            # Invalid issuer -> 401
            bad_iss = _sign_es256(priv, iss="https://evil.example.com/auth/v1")
            assert (
                await client.get("/api/v1/me", headers={"Authorization": f"Bearer {bad_iss}"})
            ).status_code == 401

            # Invalid audience -> 401
            bad_aud = _sign_es256(priv, aud="wrong-aud")
            assert (
                await client.get("/api/v1/me", headers={"Authorization": f"Bearer {bad_aud}"})
            ).status_code == 401

            # Unsupported algorithm ("none" and "HS384") -> 401
            none_tok = jwt.encode(
                {"sub": "11111111-1111-1111-1111-111111111111", "exp": int(time.time()) + 600},
                key=None,
                algorithm="none",
            )
            assert (
                await client.get("/api/v1/me", headers={"Authorization": f"Bearer {none_tok}"})
            ).status_code == 401

            hs384_tok = jwt.encode(
                {"sub": "11111111-1111-1111-1111-111111111111", "exp": int(time.time()) + 600},
                key="secret",
                algorithm="HS384",
            )
            assert (
                await client.get("/api/v1/me", headers={"Authorization": f"Bearer {hs384_tok}"})
            ).status_code == 401


async def test_rbac_and_cross_user_ownership_enforcement() -> None:
    priv, jwk_dict = _generate_ec_keypair()
    settings = _make_settings()
    verifier = SupabaseJWTVerifier(
        settings,
        http_client=httpx.AsyncClient(transport=_mock_jwks_transport(jwk_dict)),
    )

    user_a_token = _sign_es256(priv, sub="11111111-1111-1111-1111-111111111111")
    admin_token = _sign_es256(
        priv,
        sub="22222222-2222-2222-2222-222222222222",
        app_metadata={"role": "admin"},
    )

    # Simulate Supabase returning a row owned by a DIFFERENT user (e.g. if RLS were bypassed)
    def postgrest_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/rest/v1/personal_commitments":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                        "owner_id": "99999999-9999-9999-9999-999999999999",
                        "title": "Other user secret",
                        "details": None,
                        "status": "planned",
                        "priority": "normal",
                        "due_at": None,
                        "source": "manual",
                    }
                ],
            )
        return httpx.Response(200, json={})

    app = create_app(settings)
    async with app.router.lifespan_context(app):
        app.state.jwt_verifier = verifier
        app.state.supabase_client._client = httpx.AsyncClient(
            transport=httpx.MockTransport(postgrest_handler)
        )
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Cross-user data access -> 403 Forbidden
            r_cross = await client.get(
                "/api/v1/me/commitments/aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                headers={"Authorization": f"Bearer {user_a_token}"},
            )
            assert r_cross.status_code == 403

            # Listing commitments when Supabase returns another user's row -> 403 Forbidden
            r_list_cross = await client.get(
                "/api/v1/me/commitments",
                headers={"Authorization": f"Bearer {user_a_token}"},
            )
            assert r_list_cross.status_code == 403

            # RBAC: non-admin denied -> 403
            r_denied = await client.get(
                "/api/v1/admin/status",
                headers={"Authorization": f"Bearer {user_a_token}"},
            )
            assert r_denied.status_code == 403

            # RBAC: admin allowed -> 200
            r_admin = await client.get(
                "/api/v1/admin/status",
                headers={"Authorization": f"Bearer {admin_token}"},
            )
            assert r_admin.status_code == 200


def test_webhook_auth_replay_and_rate_limit() -> None:
    settings = _make_settings()
    app = create_app(settings)

    with TestClient(app) as client:
        # Invalid secret -> 401
        r_bad = client.post("/api/v1/webhooks/kipps/verify", headers={"x-kipps-secret": "wrong"})
        assert r_bad.status_code == 401

        # Valid Kipps secret + idempotency key -> 200
        now_ts = str(int(time.time()))
        r_ok = client.post(
            "/api/v1/webhooks/kipps/verify",
            headers={
                "x-kipps-secret": "kipps-secret-123",
                "X-Webhook-Timestamp": now_ts,
                "X-Idempotency-Key": "evt-001",
            },
        )
        assert r_ok.status_code == 200

        # Replay same idempotency key -> 409
        r_dup = client.post(
            "/api/v1/webhooks/kipps/verify",
            headers={
                "x-kipps-secret": "kipps-secret-123",
                "X-Webhook-Timestamp": now_ts,
                "X-Idempotency-Key": "evt-001",
            },
        )
        assert r_dup.status_code == 409

        # Expired timestamp -> 401
        r_old = client.post(
            "/api/v1/webhooks/n8n/verify",
            headers={
                "x-n8n-secret": "n8n-secret-456",
                "X-Webhook-Timestamp": str(int(time.time()) - 9999),
            },
        )
        assert r_old.status_code == 401

        # Rate limit exceeded (configured to 5 req/min in _make_settings)
        for idx in range(5):
            resp = client.post(
                "/api/v1/webhooks/n8n/verify",
                headers={
                    "x-n8n-secret": "n8n-secret-456",
                    "X-Idempotency-Key": f"n8n-{idx}",
                },
            )
            if resp.status_code == 429:
                break
        else:
            resp = client.post(
                "/api/v1/webhooks/n8n/verify",
                headers={"x-n8n-secret": "n8n-secret-456", "X-Idempotency-Key": "n8n-over"},
            )
        assert resp.status_code == 429


def test_aes_gcm_token_encryptor_roundtrip() -> None:
    enc = AesGcmTokenEncryptor("test-encryption-key")
    cipher = enc.encrypt("ya29.secret_google_access_token")
    assert "ya29.secret_google_access_token" not in cipher
    assert enc.decrypt(cipher) == "ya29.secret_google_access_token"

    contract = WhatsAppLinkContract(

        owner_id="11111111-1111-1111-1111-111111111111",
        phone_e164="919876543210",
        status="verified",
    )
    assert contract.status == "verified"
