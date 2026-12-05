import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

TASKS = {}

BASE_URL = "http://localhost:9003"

AGENT_CARD = {
    "name" : "Stats Agent",
    "description" : "Count the characters and words in your sentence.",
    "version" : "1.0.0",
    "capabilities" : {"streaming" : False, "pushNotifications" : False},
    "supportedInterfaces" : [{"url" : BASE_URL, "protocolBinding" : "JSONRPC", "protocolVersion" : "1.0"}],
    "defaultInputModes" : ["text/plain"],
    "defaultOutputModes" : ["text/plain", "application/json"],
    "skills" : [{
        "id" : "word_stats",
        "name" : "Word Stats",
        "description" : "Count the characters and words in your sentence.",
        "tags" : ["stats", "text"],
    }]
}

app = FastAPI()


@app.get("/.well-known/agent-card.json")
async def agent_card() -> dict:
    return AGENT_CARD


@app.post("/")
async def handle_request(request : Request) -> JSONResponse:
    body = await request.json()
    req_id = body["id"]
    method = body["method"]

    if method == "SendMessage":
        message = body["params"].get("message")
        task = send_message(message)
        return JSONResponse({"jsonrpc" : "2.0" , "id" : req_id, "result" : {"task" : task}})

    if method == "GetTask":
        task_id = body["params"]["id"]
        task = TASKS.get(task_id)

        if task is None:
            return JSONResponse({"jsonrpc" : "2.0" , "id" : req_id, "error" : {"code" : -32001, "message" : "Task not found"}})

        return JSONResponse({"jsonrpc" : "2.0" , "id" : req_id, "result" : task})

    return JSONResponse({"jsonrpc" : "2.0" , "id" : req_id, "error" : {"code" : -32601, "message" : "Method not found"}})


def send_message(message : dict):
    ##ToDo-2: create the task with id, contextId, history (with msg in it), artifacts=[] and save it in TASKS
    task = {
        "id" : str(uuid.uuid4()),
        "contextId" : str(uuid.uuid4()),
        "history" : [message],
        "artifacts" : []
    }
    
    task_id = task["id"]
    TASKS[task_id] = task

    ##ToDo3: read the text, split into words, build the stats dict (words, characters, longest_word)
    text = message["parts"][0]["text"]
    words = text.split()
    stats = {
        "words" : len(words),
        "characters" : len(text),
        "longest_word" : max(words, key=len) if words else ""
    }

    ##ToDo4: build the artifact: artifactId, name, parts = [text part, data part]
    artifact = {
        "artifactId" : str(uuid.uuid4()),
        "name" : "word_stats",
        "parts" : [
            {"text": f"Your text has {stats['words']} words and {stats['characters']} characters."},
            {"data": stats, "mediaType": "application/json"},
        ]
    }

    ##ToDo5: append the artifact to the task
    task["artifacts"].append(artifact)

    ##ToDo6: reply(...) with COMPLETED and a short message, then return the task
    reply(task, "TASK_STATE_COMPLETED", "Done! Your stats are in the artifact.")

    return task


def reply(task, state, text):
    agent_msg = {"messageId" : str(uuid.uuid4()), "role" : "ROLE_AGENT", "parts" : [{"text" : text}]}
    # FIX 8: the field is "status" (state lives INSIDE status)
    task["status"] = {"state" : state, "message" : agent_msg}
    task["history"].append(agent_msg)