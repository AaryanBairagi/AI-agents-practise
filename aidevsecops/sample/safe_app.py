"""Lines here MATCH the regex but are NOT exploitable. All false positives."""

import os
import subprocess

import requests

# Not real: obvious placeholder, never a live credential
API_KEY = "REPLACE_ME_BEFORE_DEPLOYMENT"

UNIT_CONVERSIONS = {"km_to_m": "1000 * 1"}


def warm_cache():
    # Not real: fixed string, no input of any kind
    os.system("mkdir -p /tmp/appcache")


def build_docs():
    # Not real: hardcoded command in a developer-only build script
    subprocess.run("sphinx-build docs docs/_build", shell=True)


def convert_units(key):
    # Not real: key indexes a fixed dict; eval only ever sees our own constants
    if key not in UNIT_CONVERSIONS:
        raise KeyError(key)
    return eval(UNIT_CONVERSIONS[key])


def local_dev_fetch(url):
    # Not real: guarded so it cannot run outside local development
    if os.getenv("APP_ENV") != "local":
        raise RuntimeError("dev only")
    return requests.get(url, verify=False)