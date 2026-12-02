import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI()

##tasks dictionary : task_id -> task object
TASKS : dict[str, dict] = {} 

AGENT_CARD = {
    "id" : str(uuid.uuid4()),
    "description" : "This is a greeting agent that can greet other agents.",
    "version" : "1.0.0",
    "capabilities" : { "streaming" : False , "pushNotifications" : False },
    "defaultInputModes" : ["text/plain"],
    "defaultOutputModes" : ["text/plain"],
    "skills" : [
        {
            "id" : "greet",
            "name" : "Greet",
            "description" : "A simple greeting skill.",
            "tags" : ["greeting" , "demo"]
        }
    ],
}

@app.get("/.well-known/agent-communication")
async def agent_communication():
    return AGENT_CARD


@app.post("/")
async def rpc_resolve(request : Request):
    body = await request.json()
    print("Received Request :", body)

    method = body.get("method")

    if method == "SendMessage":
        task = send_message(body["params"]["message"])
        return JSONResponse({"jsonpc" : 2.0, "id" : body["id"], "result" : {"task" : task}})

    if method == "GetTask":
        task_id = body["params"]["id"] ##taskid is same as the request id of the message sent by the client
        task = TASKS.get(task_id)
        return JSONResponse({"jsonrpc" : 2.0, "id" : body["id"], "result" : {"task" : task}})

    return JSONResponse({"jsonrpc" : 2.0,  "id" : body["id"] , "error" : { "code" : -32601 , "message" : f"Method {method} not found"}})


def send_message(message):
    # Implementation for sending a message
    if "task_id" not in message:
        ##create the task and save it in TASKS
        task = {
            "task_id" : str(uuid.uuid4()),
            "history" : [],
            "contextId" : str(uuid.uuid4())
        }

        TASKS[task["task_id"]] = task #get the id from task and add it to the TASKS dictionary
        task["history"].append(message)
        reply(task, "TASK_STATE_INPUT_REQUIRED", "Please provide your name.")

    else:
        task_id = message["task_id"]
        task = TASKS.get(task_id)
        task["history"].append(message)
        reply(task, "TASK_STATE_COMPLETED", f"Hello {message['parts'][0]['text']}! Nice to meet you.")

    return task

def reply(task, state, text):
    """Agent says something + task moves to a new state."""
    agent_msg = {
        "messageId" : str(uuid.uuid4()),
        "role" : "ROLE_AGENT",
        "parts" : [
            {"text" : text}
        ]
    }
    task["status"] = {"state" : state , "message" : agent_msg}
    task["history"].append(agent_msg)