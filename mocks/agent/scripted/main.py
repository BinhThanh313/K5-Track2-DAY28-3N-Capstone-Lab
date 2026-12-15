"""Offline protocol harness only. The caller explicitly scripts a single tool call."""

import json
import uuid

from fastapi import FastAPI

app = FastAPI()


@app.post("/v1/chat/completions")
def completion(body: dict):
    last = body["messages"][-1]
    msg = {"role": "assistant", "content": last["content"]}
    if last["role"] == "user":
        value = json.loads(last["content"].split("\n")[-1])
        if "tool" in value:
            msg.update(
                content=None,
                tool_calls=[
                    {
                        "id": "call_" + uuid.uuid4().hex,
                        "type": "function",
                        "function": {
                            "name": value["tool"],
                            "arguments": json.dumps(value["args"]),
                        },
                    }
                ],
            )
        elif "documents" in value:
            msg["content"] = " ".join(d["content"] for d in value["documents"])
    return {
        "id": uuid.uuid4().hex,
        "created": 0,
        "model": "llm",
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "message": msg,
                "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop",
            }
        ],
    }
