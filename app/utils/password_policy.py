FORBIDDEN_PASSWORDS = {"123456", "password"}


def validate_strong_password(password: str, username: str | None = None) -> None:
    normalized_password = password.casefold()
    if normalized_password in FORBIDDEN_PASSWORDS:
        raise ValueError("Password is not allowed")
    if username is not None and normalized_password == username.casefold():
        raise ValueError("Password must not match username")
    if len(password) < 12:
        raise ValueError("password must be at least 12 characters")
