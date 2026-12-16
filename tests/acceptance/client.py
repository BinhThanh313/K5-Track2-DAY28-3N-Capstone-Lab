import os
import subprocess
import time

import httpx

base = os.getenv("AGENT_URL", "http://127.0.0.1:28101")
api = httpx.Client(base_url=base, timeout=240, trust_env=False)


def request(path, token=None, body=None, status=200):
    r = api.request(
        "GET" if body is None else "POST",
        path,
        json=body,
        headers={"Authorization": "Bearer " + token} if token else {},
    )
    assert r.status_code == status, (path, r.status_code, r.text[:160])
    return r.json()


def login(role):
    return request(
        "/auth/login",
        body={"username": role, "password": os.environ[role.upper() + "_PASSWORD"]},
    )["access_token"]


def tool(token, name, status=200, **args):
    return request("/tools/call", token, {"tool": name, "args": args}, status).get(
        "result"
    )


def chat(token, message, thread_id=None):
    return request("/chat", token, {"message": message, "thread_id": thread_id})


def resume(token, tid, approve, status=200):
    return request(
        "/chat/resume", token, {"thread_id": tid, "approve": approve}, status
    )


def restart(project):
    ids = subprocess.check_output(
        [
            "docker",
            "ps",
            "-q",
            "--filter",
            f"label=com.docker.compose.project={project}",
            "--filter",
            "label=com.docker.compose.service=agent-api",
        ],
        text=True,
    ).split()
    assert len(ids) == 1, "Expected one agent-api container"
    subprocess.run(["docker", "restart", ids[0]], check=True)
    for _ in range(60):
        try:
            if api.get("/health").is_success:
                return
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise TimeoutError("agent-api restart")
