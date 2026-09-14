"""Deliberately vulnerable Flask-style app. Every flagged line here is REAL."""

import os
import pickle
import subprocess

import requests
import yaml
from flask import Flask, request

app = Flask(__name__)

# Real: a live-looking secret committed to source
STRIPE_SECRET_KEY = "sk_live_51H8xQ2KmNvR7bTcE9wLpYdA3"


@app.route("/ping")
def ping():
    host = request.args.get("host")
    # Real: user-controlled value goes straight to the shell
    os.system("ping -c 1 " + host)
    return "ok"


@app.route("/convert")
def convert():
    name = request.args.get("file")
    # Real: shell=True with concatenated user input
    subprocess.run("convert " + name + " out.png", shell=True)
    return "ok"


@app.route("/calc")
def calc():
    expr = request.args.get("expr")
    # Real: arbitrary expression from the query string
    return str(eval(expr))


@app.route("/restore", methods=["POST"])
def restore():
    blob = request.get_data()
    # Real: unpickling attacker-supplied bytes
    session = pickle.loads(blob)
    return str(session)


@app.route("/config", methods=["POST"])
def load_config():
    raw = request.get_data(as_text=True)
    # Real: default loader can construct arbitrary objects
    cfg = yaml.load(raw)
    return str(cfg)


def fetch_partner_data(url):
    # Real: TLS validation disabled on a live outbound call
    return requests.get(url, verify=False).json()