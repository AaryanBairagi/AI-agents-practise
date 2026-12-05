import json
import uuid

import httpx

BASE_URL = "http://localhost:9003"

def send(text):
    message = {"messageId" : str(uuid.uuid4()), "role" : "ROLE_USER", "parts" : [{"text" : text}]}
    body = {
        "jsonrpc" : "2.0",
        "method" : "SendMessage",
        "id" : 1,
        "params" : {"message" : message}
    }

    response = httpx.post(BASE_URL, json = body, headers = {"A2A-Version" : "1.0"}).json()
    return response["result"]["task"]

task = send(input("Type a sentence: "))

print("\nStatus :", task["status"]["state"], "->", task["status"]["message"]["parts"][0]["text"])

for artifact in task["artifacts"]:
    print(f"Artifact : {artifact['name']} | Parts : {len(artifact['parts'])}")

    for part in artifact["parts"]:
        if "text" in part:
            print(f"text part -> {part['text']}")

        elif "data" in part:
            stats = part["data"]
            print(json.dumps(stats, indent = 2))
