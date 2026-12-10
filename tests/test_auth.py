import auth


def test_password_hashing_and_verification():
    hashed = auth.hash_password("SuperSecret123!")
    assert hashed.startswith("scrypt$")
    assert auth.verify_password("SuperSecret123!", hashed) is True
    assert auth.verify_password("WrongPassword", hashed) is False
    assert auth.verify_password("SuperSecret123!", "invalid-format") is False


def test_jwt_create_decode_and_tamper_rejection():
    token = auth.create_access_token(
        user_id="usr_123",
        email="alex@example.com",
        name="Alex",
        ttl_seconds=3600,
    )
    payload = auth.decode_access_token(token)
    assert payload is not None
    assert payload["sub"] == "usr_123"
    assert payload["email"] == "alex@example.com"
    assert payload["name"] == "Alex"

    # Tampered signature must be rejected
    tampered = token[:-4] + ("AAAA" if token[-4:] != "AAAA" else "BBBB")
    assert auth.decode_access_token(tampered) is None

    # Expired token must be rejected
    expired = auth.create_access_token("usr_123", "a@b.com", "A", ttl_seconds=-10)
    assert auth.decode_access_token(expired) is None


def test_signed_guest_cookie_and_owner_resolution():
    gid, signed = auth.create_guest_cookie_value()
    assert gid.startswith("guest_")
    assert auth.verify_guest_cookie_value(signed) == gid
    assert auth.verify_guest_cookie_value(f"{gid}.forgedsig") is None

    # First-time visitor gets a new signed guest cookie
    fresh = auth.resolve_owner_from_cookies({})
    assert fresh.is_authenticated is False
    assert fresh.owner_id.startswith("guest_")
    assert fresh.new_guest_cookie is not None

    # Returning guest reuses verified guest ID
    returning = auth.resolve_owner_from_cookies({auth.GUEST_COOKIE_NAME: signed})
    assert returning.is_authenticated is False
    assert returning.owner_id == gid
    assert returning.new_guest_cookie is None

    # Authenticated JWT takes precedence while retaining guest_id for migration
    jwt_token = auth.create_access_token("usr_999", "u@example.com", "User")
    authed = auth.resolve_owner_from_cookies(
        {
            auth.GUEST_COOKIE_NAME: signed,
            auth.AUTH_COOKIE_NAME: jwt_token,
        }
    )
    assert authed.is_authenticated is True
    assert authed.owner_id == "usr_999"
    assert authed.guest_id == gid
    assert authed.user["email"] == "u@example.com"
