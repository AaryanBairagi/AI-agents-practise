import json
import uuid

import httpx

URL = "http://localhost:9003"


def send(text, task_id=None):
    """Sending a greeting message. Pass task_id when you are ANSWERING an agent's task."""
    message = {
        "messageId" : str(uuid.uuid4()),
        "role" : "ROLE_USER",
        "parts" : [{"text" : text}]
    }

    if task_id:
        message["task_id"] = task_id

    body = {
        "jsonrpc" : "2.0",
        "id" : 1,
        "method" : "SendMessage",
        "params" : {"message" : message}
    }

    response = httpx.post(URL, json = body, headers = {"A2A-Version" : "1.0.0"})

    data = response.json()               
    print(json.dumps(data, indent = 2))
    return data["result"]["task"]       


def show(task):
    print(task["status"]["state"], "->", task["status"]["message"]["parts"][0]["text"])


task1 = send("Aaryan Bairagi")
show(task1)