# Implements: SPEC-AUTH-001 @login / SPEC-AUTH-002 / FLOW-AUTH-001 / IF-AUTH-001 / DATA-USER-001 / DATA-AUTH-001
# Design: DES-AUTH-001 / DDES-AUTH-001
# Sample fixture for impl_check.py (not a real implementation).

def login(email: str, password: str):
    """Authenticate a user and apply the account-lock rule."""
    raise NotImplementedError


class AuthService:
    """Authentication service (class name defined in DDES-AUTH-001)."""

    def authenticate(self, email: str, password: str):
        return login(email, password)
# PERM-AUTH-001: authorization matrix is enforced by the auth guard.
# STATE-AUTH-001: account state transitions (normal <-> locked).
