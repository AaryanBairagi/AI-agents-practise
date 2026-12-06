import asyncio
import uuid

from fastapi import FastAPI, Request

app = FastAPI()

TASKS = {}
KITCHEN = set()

BASE_URL = "http://localhost:9005"

AGENT_CARD = {
    "name" : "Kitchen Agent",
    "description" : "Cooks your food. Takes a few seconds.",
    "version" : "1.0.0",
    "capabilities" : {},
    "supportedInterfaces" : [
        {"url" : BASE_URL, "protocolBinding" : "JSONRPC", "protocolVerson" : "1.0.0"}
    ],
    "defaultInputModes" : ["text/plain"],
    "defaultOutputModes" : ["text/plain", "application/json"],
    "skills" : [{
        "id" : "cook",
        "name" : "Cook",
        "description" : "Cooks any food, you say.",
        "tags" : ["food"]
    }],
    
}

@app.get("/.well-known/agent-card.json")
def handle_agent_card():
    return AGENT_CARD

@app.post("/")
async def rpc(request : Request):
    body = await request.json()

    request_id = body["id"]
    method = body["method"]

    if method == "SendMessage":
        task = await send_message(body["params"])
        return {"jsonrpc": "2.0", "id": request_id, "result": {"task": task}}

    if method == "GetTask":
        task = TASKS.get(body["params"]["id"])

        if task is None:
            return {"jsonrpc" : "2.0", "id" : request_id, "error" : {"code" : -32001, "message" : "Task not found."}}
                
        return {"jsonrpc" : "2.0", "id" : request_id, "result" : task}

    return {"jsonrpc" : "2.0", "id" : request_id, "error" : {"code" : -32601, "message" : "Method not found."}}


async def send_message(params):
    message = params["message"]
    # ToDo1: read params["configuration"] (may be missing!) and get "returnImmediately" (default False)

    config = params.get("configuration", {})
    take_a_number = config.get("returnImmediately", False)

    # ToDo2: create the task (id, contextId, history, artifacts), save it in TASKS, 
    #        read the food name, and reply(...) WORKING "Order received..."

    task = {
        "id" : str(uuid.uuid4()), 
        "contextId" : str(uuid.uuid4()),
        "history" : [],
        "artifacts" : []
    }

    task_id = task["id"]
    TASKS[task_id] = task

    food = message["parts"][0]["text"]
    reply(task, "TASK_STATE_WORKING", f"Order recieved : {food}. Cooking...")

    # ToDo3: start cook(task, food) in the BACKGROUND with asyncio.create_task,
    #        add the job to KITCHEN, and remove it when done (add_done_callback)

    job = asyncio.create_task(cook(task, food))
    KITCHEN.add(job)
    job.add_done_callback(KITCHEN.discard)

    # ToDo4: if returnImmediately -> return the task now
    #         else -> await the job, then return the task

    if take_a_number:
        return task                             # state = WORKING, food not ready yet
    
    await job                                   # stand here until cooking finishes

    return task                                 # state = COMPLETED, tray included


async def cook(task, food):
    """The slow work. Runs in the background while the server keeps answering requests."""
    # ToDo 5: sleep 3 s, reply WORKING "Packing...", sleep 2 s,
    #         append a "tray" artifact (text part + data part), reply COMPLETED
    asyncio.sleep(3)
    reply(task, "TASK_STATE_WORKING", f"Packing your food : {food}")
    asyncio.sleep(2)

    artifact = {
        "artifactId" : str(uuid.uuid4()),
        "name" : "Tray",
        "parts" : [
            {"text" : f"Here is your food! {food}"},
            {"data" : {"item" : food, "price" : 199},
             "mediaType" : "application/json"}
        ]
    }

    task["artifacts"].append(artifact)
    reply(task, "TASK_STATE_COMPLETED", "Order Ready. Collect your food!")


def reply(task, state, text):
    agent_msg = {
        "messageId" : str(uuid.uuid4()),
        "role" : "ROLE_AGENT",
        "parts" : [{"text" : text}]
    }

    task["status"] = {"state" : state, "message" : agent_msg}
    task["history"].append(agent_msg)