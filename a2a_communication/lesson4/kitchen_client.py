import time
import uuid

import httpx

BASE_URL = "http://localhost:9005"

task_state = ["TASK_STATE_COMPLETED", "TASK_STATE_REJECTED", "TASK_STATE_FAILED", "TASK_STATE_CANCELED"]

def order(food, take_a_number = 0):
    """SendMessage. take_a_number=True -> returnImmediately."""
    message = {
        "messageId" : str(uuid.uuid4()),
        "role" : "ROLE_USER",
        "parts" : [{"text" : food}]
    }

    params = {
        "message" : message, 
        "configuration" : {"returnImmediately" : take_a_number}
    }

    body = {"jsonrpc" : "2.0", "id" : 1, "method" : "SendMessage", "params" : params}

    data = httpx.post(url=BASE_URL, json=body, headers={"A2A-version" : "1.0"}, timeout=30).json() 
    
    return data["result"]["task"]


def check_screen(task_id):
    """GetTask: look at the order screen for this order number."""
    params = {"taskId" : task_id}

    body = {"jsonrpc" : "2.0", "id" : 2, "method" : "GetTask", "params" : params}

    data = httpx.post(url=BASE_URL, json=body, headers={"A2A-version" : "1.0"}).json()

    return data["result"]

def show(task):
    pass

# ---------------------------------------------------------------- 1. wait at the counter
print("1) WAIT AT THE COUNTER (default)")

start = time.time()
task = order("burger")
print(f"  (got reply after : {time.time() - start:1f} seconds)")
show(task)

# ---------------------------------------------------------------- 2. take a number
print("\n2) TAKE A NUMBER (returnImmediately)")

start = time.time()
task = order("fries", take_a_number = True)
print(f"  (got a reply after {time.time() - start:.1f} seconds)")
show(task)