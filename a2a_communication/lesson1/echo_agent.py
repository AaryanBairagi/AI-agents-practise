import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI()
BASE_URL = "http://localhost:9001"


AGENT_CARD = {
    "name": "Echo Agent",
    "description": "Repeats your message back in uppercase.",
    "version": "1.0.0",
    "supportedInterfaces": [
        {"url": BASE_URL, "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}
    ],
    "capabilities": {"streaming": False, "pushNotifications": False},
    "defaultInputModes": ["text/plain"],    # MIME types I accept
    "defaultOutputModes": ["text/plain"],   # MIME types I return
    "skills": [                             # what I'm good at (used for routing)
        {
            "id": "echo",
            "name": "Echo",
            "description": "Echoes text back in uppercase",
            "tags": ["demo", "echo"],
            "examples": ["hello there"],
        }
    ],
}


@app.get("/.well-known/agent-card.json")
async def agent_card():
    return AGENT_CARD


def rpc_error(req_id, code, message):
    return JSONResponse({"jsonrpc": "2.0", "id": req_id,
                         "error": {"code": code, "message": message}})


@app.post("/")
async def jsonrpc(request: Request):
    body = await request.json()
    req_id = body.get("id")

    if request.headers.get("A2A-Version") != "1.0":
        return rpc_error(req_id, -32009, "VersionNotSupported: send A2A-Version: 1.0")

    if body.get("method") != "SendMessage":
        return rpc_error(req_id, -32601, f"Method not found: {body.get('method')}")

    msg = body["params"]["message"]
    user_text = " ".join(p["text"] for p in msg["parts"] if "text" in p)

    reply = {
        "messageId": str(uuid.uuid4()),
        "role": "ROLE_AGENT",
        "parts": [{"text": user_text.upper()}],
        "contextId": msg.get("contextId") or str(uuid.uuid4()),
    }

    return JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": {"message": reply}})