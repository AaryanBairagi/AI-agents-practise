import json
import uuid

import httpx

AGENT = "http://localhost:9001"

## DISCOVERY — fetch the Agent Card from the well-known path

card = httpx.get(f"{AGENT}/.well-known/agent-card.json").json()
print("Found agent:", card["name"], "| skills:", [s["id"] for s in card["skills"]])

## pick an endpoint the agent advertises (first = preferred)
interface = card["supportedInterfaces"][0]
assert interface["protocolBinding"] == "JSONRPC"
endpoint = interface["url"]

##every request is jsonRPC, {"jsonrpc", "id", "method", "params"}
request = {
    "jsonrpc": "2.0",
    "id": 1,                       # JSON-RPC request id (pairs request<->response)
    "method": "SendMessage",
    "params": {
        "message": {
            "messageId": str(uuid.uuid4()),   # unique per message, client-generated
            "role": "ROLE_USER",                # user request
            "parts": [{"text": "ai is crazy"}],
        }
    },
}

resp = httpx.post(endpoint, json=request, headers={"A2A-Version": "1.0"}).json()
print(json.dumps(resp, indent=2))

result = resp["result"]
if "message" in result:
    print("\nAgent replied:", result["message"]["parts"][0]["text"])