"""Skeleton smoke test so `pytest` passes on a fresh clone. Delete once real tests exist."""


def test_packages_import() -> None:
    import src.api  # noqa: F401
    import src.config  # noqa: F401
    import src.engine  # noqa: F401
    import src.eval  # noqa: F401
    import src.mcp_gateway  # noqa: F401
    import src.security  # noqa: F401
