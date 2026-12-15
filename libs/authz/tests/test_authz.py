import time

import jwt as pyjwt
import pytest

from authz import (
    Forbidden,
    Unauthorized,
    UnknownTool,
    allowed_tools,
    issue,
    require_tool,
    verify,
    visible_min_roles,
)

SECRET = "test-secret-0123456789abcdef"


def _raw(payload, alg="HS256", key=SECRET):
    return pyjwt.encode(payload, key, algorithm=alg)


def _base(**kw):
    now = int(time.time())
    return {"iss": "vin-day28", "sub": "u1", "role": "analyst", "iat": now, "exp": now + 60, **kw}


def test_roundtrip_and_bearer_prefix():
    tok = issue("analyst", "analyst", 60, secret=SECRET)
    for value in (tok, f"Bearer {tok}", f"bearer  {tok} "):
        c = verify(value, secret=SECRET)
        assert (c.sub, c.role) == ("analyst", "analyst")


@pytest.mark.parametrize("token", [None, "", "Bearer ", "khong-phai-jwt"])
def test_missing_or_garbage(token):
    with pytest.raises(Unauthorized):
        verify(token, secret=SECRET)


def test_wrong_secret_issuer_expired():
    with pytest.raises(Unauthorized):
        verify(_raw(_base(), key="another-secret-0123456789"), secret=SECRET)
    with pytest.raises(Unauthorized):
        verify(_raw(_base(iss="evil")), secret=SECRET)
    with pytest.raises(Unauthorized):
        verify(_raw(_base(exp=int(time.time()) - 3600)), secret=SECRET)


def test_alg_none_rejected():
    tok = pyjwt.encode(_base(), key=None, algorithm="none")
    with pytest.raises(Unauthorized):
        verify(tok, secret=SECRET)


def test_hs512_rejected():
    with pytest.raises(Unauthorized):
        verify(_raw(_base(), alg="HS512"), secret=SECRET)


@pytest.mark.parametrize("missing", ["exp", "sub", "role", "iat"])
def test_required_claims(missing):
    p = _base()
    del p[missing]
    with pytest.raises(Unauthorized):
        verify(_raw(p), secret=SECRET)


def test_unknown_role_forbidden():
    with pytest.raises(Forbidden):
        verify(_raw(_base(role="root")), secret=SECRET)
    with pytest.raises(ValueError):
        issue("x", "root", secret=SECRET)


def test_matrix_matches_api_spec():
    assert allowed_tools("viewer") == sorted(
        ["describe_dataset", "read_crm", "query_gold", "get_lineage",
         "search_documents", "get_document", "run_python"]
    )
    assert allowed_tools("research") == ["describe_dataset", "get_document", "search_documents"]
    assert set(allowed_tools("analyst")) == set(allowed_tools("admin"))
    assert {"read_erp", "create_credit_request", "ask_research_agent"} <= set(allowed_tools("analyst"))


def test_require_tool_errors():
    require_tool("analyst", "read_erp")
    with pytest.raises(Forbidden) as e:
        require_tool("viewer", "read_erp")
    assert e.value.status == 403
    with pytest.raises(UnknownTool) as e:
        require_tool("admin", "drop_table")
    assert e.value.status == 404


def test_visible_min_roles():
    assert visible_min_roles("viewer") == ["viewer"]
    assert visible_min_roles("research") == ["viewer", "analyst"]
    assert visible_min_roles("analyst") == ["viewer", "analyst"]
    assert visible_min_roles("admin") == ["viewer", "analyst", "admin"]
