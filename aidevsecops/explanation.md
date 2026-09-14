You're not lost because the code is hard — you're lost because I never explained what the thing *does*. Let me fix that first, then walk every line.

## What you're building, in plain English

A program you point at a folder of Python code. It reads every `.py` file, flags lines that look dangerous, and prints a ranked list like:

```
[critical] CWE-78  /app/db.py:3  Use of os.system() — os.system("pg_dump " + name)
```

That's it. That's the end product of milestones 1–2. Later milestones add an LLM that judges whether each flag is a *real* problem or a false alarm, plus a human approval step and a scoring harness.

Commercial tools that do exactly this: Semgrep, Bandit, GitHub CodeQL. You're building a small one with an AI layer on top — which is the part that doesn't exist well yet, and the reason it's portfolio-worthy.

## The data, as it moves through

Here's what you're actually losing track of — the *shape* of the data changes at each stage:## What a CWE is

**CWE = Common Weakness Enumeration.** It's a public catalogue, run by MITRE, that gives every *category* of software bug a permanent number. CWE-78 is always "OS Command Injection," everywhere, forever.

Why it matters: it's the shared vocabulary of the security world. A finding that says "dangerous function" is an opinion. A finding that says "CWE-78" is a claim anyone can look up at `cwe.mitre.org/data/definitions/78.html`. Every commercial scanner tags findings this way, so tagging yours the same way is what makes your tool look professional rather than homemade.

Don't confuse it with **CVE**, which you'll meet in a later milestone. CWE = a *kind* of flaw ("command injection"). CVE = one *specific* flaw in one specific product ("Log4j version 2.14 has this bug"). CWE is the disease category; CVE is the individual patient.

## Your ten rules, one line each

| # | Pattern it catches | CWE | Why it's dangerous |
|---|---|---|---|
| 1 | `password = "hunter2"` and friends | 798 | A secret typed directly into source code — anyone who reads the repo, or clones it, now has your password |
| 2 | `aws_secret_access_key = "..."` | 798 | Same, but for AWS. Bots continuously scrape public GitHub for these and spin up crypto miners on your account within minutes |
| 3 | `-----BEGIN PRIVATE KEY-----` | 798 | A cryptographic private key committed to the repo. Whoever has it can impersonate your server or decrypt your traffic |
| 4 | `eval(...)` | 95 | `eval` executes a string as Python. If any part of that string came from a user, the user is now running code on your machine |
| 5 | `exec(...)` | 95 | Same as `eval` but for whole statements, so it can do even more |
| 6 | `subprocess.run(..., shell=True)` | 78 | `shell=True` hands your string to `/bin/sh`. A user typing `x; rm -rf /` gets both commands run |
| 7 | `os.system(...)` | 78 | Always goes through the shell — there is no safe mode. Same injection risk as above |
| 8 | `pickle.load(...)` | 502 | Unpickling *constructs objects*, which means running code. A crafted pickle file is remote code execution |
| 9 | `yaml.load(x)` with no `Loader=` | 502 | PyYAML's default loader can build arbitrary Python objects. Same problem; `yaml.safe_load` is the fix |
| 10 | `verify=False` | 295 | Turns off HTTPS certificate checking. Anyone on the network can sit in the middle, read and alter your traffic |

The severity levels follow one rule: **critical** = an attacker gets to run code or gets full credentials with no preconditions. **high** = the same outcome but it needs something to go their way. **medium** = they need to already be positioned on your network.

Notice rules 4–9 are all one idea: *a string turning into executable behaviour*. That's the single most common serious flaw in real code, and it's the one an LLM is genuinely good at judging — because the question isn't "is `eval` here" (regex answers that) but "can a user reach it" (regex can't).

---

# The code, top to bottom

## Segment 1 — Imports

```python
import operator
import re
from pydantic import BaseModel, Field
from typing import Literal, TypedDict, Annotated
from langgraph.graph import StateGraph, START, END
from pathlib import Path
from langgraph.types import Send
```

- `operator` — gives you `+` as a *function*. `operator.add(a, b)` does the same as `a + b`. Needed because LangGraph wants a function it can call, not an expression.
- `re` — regular expressions. Pattern-matching on text.
- `BaseModel` — pydantic's class that *checks its own data* when you create it.
- `Field` — lets you attach rules to one field (like "must be between 0 and 1").
- `Literal` — a type meaning "must be exactly one of these values."
- `TypedDict` — a dict whose keys are declared in advance. Documentation for a dict.
- `Annotated` — lets you staple extra info onto a type. LangGraph reads that extra info.
- `StateGraph`, `START`, `END` — the graph builder and its two built-in endpoints.
- `Path` — file paths as objects instead of strings.
- `Send` — "run this node with this input," used for spawning workers.

## Segment 2 — `Finding`

```python
class Finding(BaseModel):
    file: str
    line: int
    severity: Literal["critical", "high", "medium", "low"]
    cwe: str
    title: str
    evidence: str
    confidence: float = Field(ge=0.0, le=1.0)
```

One suspected problem. `file` and `line` say where it is. `severity` says how bad. `cwe` is the catalogue number. `title` is the human label. `evidence` is the actual offending line of source. `confidence` is how sure we are — `0.5` right now because a regex match is basically a coin flip.

`BaseModel` means it validates on creation, so a bad value fails at the moment you make the object, not fifty lines later. `ge` is greater-or-equal, `le` is less-or-equal.

This is the one shape that the whole pipeline speaks — regex produces `Finding`s, the LLM will produce `Finding`s, the report renders `Finding`s.

## Segment 3 — `ReviewState`

```python
class ReviewState(TypedDict):
    repo_path: str
    files: list[str]
    report: str
    findings: Annotated[list[Finding], operator.add]
```

The shared whiteboard. Nodes never call each other — they read from this and write back to it.

`Annotated[list[Finding], operator.add]` on `findings` only: it's a list of `Finding`, and when two nodes write it at once, glue the lists together instead of one overwriting the other. The other three keys have exactly one writer each, so they don't need it.

## Segment 4 — `FileTask`

```python
class FileTask(TypedDict):
    path: str
```

A worker doesn't get the whole whiteboard. It gets one small envelope containing one file path. This is a separate type because it *is* separate data.

## Segment 5 — `RULES`

Each entry is four things in a tuple: the compiled pattern, the CWE number, the human title, the severity.

```python
(re.compile(r'\bpickle\.loads?\s*\('), "CWE-502", "Unsafe deserialization", "high")
```

Regex pieces you'll keep seeing:

| Symbol | Means |
|---|---|
| `\b` | word boundary — so `pickle.load` matches but `mypickle.load` doesn't |
| `s?` | the previous character is optional — covers both `load` and `loads` |
| `\s*` | any amount of whitespace, including none |
| `\(` | a literal `(` — the backslash stops it meaning "group" |
| `(?i)` | case-insensitive for the whole pattern |
| `[^"\']{8,}` | at least 8 characters that aren't quotes — a long enough string to be a real secret |
| `(?!...)` | negative lookahead: match only if this does **not** follow |

`re.compile` at the top of the file means the pattern is parsed once at startup instead of on every line of every file.

## Segment 6 — The three constants

```python
SKIP_DIRS = {".venv", "node_modules", ".git", ...}
MAX_FILES = 40
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
```

`SKIP_DIRS` is a set of folder names to ignore — you don't want to audit the thousands of files in someone else's library. A `set` (curly braces) not a list, because sets support the `&` intersection trick below.

`MAX_FILES` caps a run while you're still developing. `SEVERITY_ORDER` turns words into numbers so you can sort by them, since `"critical" < "high"` alphabetically would put them in the wrong order.

## Segment 7 — `discover`

```python
def discover(state: ReviewState) -> dict:
    root = Path(state["repo_path"]).expanduser().resolve()
    if not root.exists():
        raise FileNotFoundError(f"{root} does not exist")
    files = [str(p) for p in root.rglob("*.py") if not SKIP_DIRS & set(p.parts)]
    files.sort()
    return {"files": files[:MAX_FILES]}
```

Finds every Python file worth scanning.

- `.expanduser()` turns `~/Desktop/repo` into `/Users/aaryanbairagi/Desktop/repo`.
- `.resolve()` makes it absolute and removes `..`.
- `.rglob("*.py")` walks the folder recursively, yielding every `.py` file.
- `p.parts` splits a path into a tuple: `('Users', 'aaryan', 'repo', 'app.py')`.
- `SKIP_DIRS & set(p.parts)` is set intersection. If the path passed through *any* skipped folder, the result is non-empty, so `not` makes it `False` and the file is dropped.
- Returns `{"files": ...}` — a dict of only the key it owns. It does not touch or return `state`.

## Segment 8 — `fan_out`

```python
def fan_out(state: ReviewState) -> list[Send] | str:
    if not state["files"]:
        return "summarize"
    return [Send("analyze_file", {"path": p}) for p in state["files"]]
```

This is **not a node.** It's a routing function — it decides *where to go next*, it doesn't do work.

If there are no files, return the string `"summarize"`, meaning "skip ahead to that node." Otherwise return a list of `Send` objects, one per file. `Send("analyze_file", {"path": p})` means "run the node called `analyze_file` with `{"path": p}` as its input." Ten files, ten `Send`s, ten live copies of that node.

## Segment 9 — `analyze_file`

```python
def analyze_file(task: FileTask) -> dict:
    path = task["path"]
    try:
        lines = Path(path).read_text(errors="ignore").splitlines()
    except OSError:
        return {"findings": []}
    out = []
    for lineno, text in enumerate(lines, start=1):
        if text.lstrip().startswith("#"):
            continue
        for rx, cwe, title, severity in RULES:
            if rx.search(text):
                out.append(Finding(...))
    return {"findings": out}
```

The actual worker. Runs once per file, in parallel with all the others.

- Its parameter is `task`, not `state` — it receives the envelope, not the whiteboard. `task["files"]` would be a `KeyError`.
- `read_text(errors="ignore")` won't crash on a file with odd bytes.
- `except OSError` catches permission problems and returns an empty result instead of killing the whole run.
- `splitlines()` gives a list of lines.
- `enumerate(lines, start=1)` gives `(1, "import os")`, `(2, "")`, ... `start=1` because humans and editors count lines from 1, not 0.
- `text.lstrip().startswith("#")` skips comments — a commented-out `password = "x"` isn't a vulnerability.
- The inner loop tries all ten patterns against the line; `rx.search(text)` returns a match object or `None`.
- `text.strip()[:160]` trims whitespace and caps the stored evidence at 160 characters so one minified line can't bloat your report.
- Returns `{"findings": [...]}` — which goes back to the **parent** whiteboard, where `operator.add` merges it with every other worker's list.

## Segment 10 — `summarize`

```python
findings = sorted(state.get("findings", []),
                  key=lambda f: (SEVERITY_ORDER[f.severity], f.file, f.line))
```

`sorted` with a `key` function: for each finding, build the tuple `(severity_number, filename, line_number)` and sort by that. Tuples compare left to right, so it sorts by severity first, then groups by file, then orders by line. `state.get("findings", [])` returns `[]` if the key was never written, instead of raising.

```python
counts[f.severity] = counts.get(f.severity, 0) + 1
```

Counting. `counts.get(key, 0)` means "current count, or 0 if this is the first one."

```python
f"  [{f.severity:<8}] {f.cwe:<9} {f.file}:{f.line}"
```

`:<8` inside an f-string means left-align, pad to 8 characters. That's what makes the columns line up.

`or "none"` at the end of the tally: if there were no findings, `", ".join(...)` produces an empty string, which is falsy, so `or` substitutes `"none"`.

## Segment 11 — `build_graph`

```python
builder_graph.add_node("discover", discover)          # name -> function
builder_graph.add_edge(START, "discover")             # entry point
builder_graph.add_conditional_edges("discover", fan_out, ["analyze_file", "summarize"])
builder_graph.add_edge("analyze_file", "summarize")   # all workers land here
builder_graph.add_edge("summarize", END)
return builder_graph.compile()
```

`add_node(name, function)` registers a function under a name. `add_edge(a, b)` is a fixed route: always go from a to b. `add_conditional_edges(source, router, path_map)` is a decided-at-runtime route — the third argument lists every node the router is allowed to name, so LangGraph can validate and draw the graph.

`.compile()` freezes the design into a runnable object. Nothing executes until you call `.invoke()`.

## Segment 12 — `__main__`

```python
result = graph.invoke({"repo_path": target}, config={"max_concurrency": 8})
print(result["report"])
```

`invoke` runs the whole graph and returns the final whiteboard. You pass only `repo_path` because every other key gets filled in by a node. `max_concurrency=8` caps how many workers run at once — irrelevant for regex, essential once each worker is an LLM call.

---

If one thing should stick: **every node reads the whiteboard and returns a dict of just the keys it owns.** That single rule explains `discover`, `analyze_file`, and `summarize`, and it's why the reducer on `findings` has to exist.


Here's a 24-line file to trace against:

```
 1  import os
 2  import subprocess
 3
 4  API_KEY = "sk-live-8f2b91c7d4e6a0"
 5
 6  DEFAULTS = {"retries": 3}
 7
 8
 9  def bootstrap():
10      os.system("mkdir -p /tmp/cache")
11
12
13  def handle_upload(request):
14      filename = request.files["f"].filename
15      dest = "/var/data/" + filename
16      subprocess.run("cp " + filename + " " + dest, shell=True)
17      return dest
18
19
20  def compute(expr):
21      return eval(expr)
22
23
24  os.system("echo startup complete")
```

`len(lines) = 24`. I ran all four cases below and the output is real, not illustrative.

## Case 1 — normal, nothing clamps

`build_context(path, line=16, window=4)`

```
lo = max(0, 16 - 1 - 4) = max(0, 11) = 11
hi = min(24,  16 + 4)   = min(24, 20) = 20
range(11, 20) → indices 11..19 → source lines 12..20
```

Output:

```
      12 | 
      13 | def handle_upload(request):
      14 |     filename = request.files["f"].filename
      15 |     dest = "/var/data/" + filename
 >>   16 |     subprocess.run("cp " + filename + " " + dest, shell=True)
      17 |     return dest
      18 | 
      19 | 
      20 | def compute(expr):

enclosing = 'def handle_upload(request):'
```

Four lines above, four below. That symmetry is why `hi` is `line + window` and not `line + window + 1` — `range` excludes its upper bound, and the flagged line sits at index `line - 1`, so the arithmetic works out.

## Case 2 — near the top, `lo` clamps

`build_context(path, line=4, window=4)`

```
lo = max(0, 4 - 1 - 4) = max(0, -1) = 0     ← clamped
hi = min(24, 4 + 4)    = min(24, 8)  = 8
range(0, 8) → source lines 1..8
```

```
       1 | import os
       2 | import subprocess
       3 | 
 >>    4 | API_KEY = "sk-live-8f2b91c7d4e6a0"
       5 | 
       6 | DEFAULTS = {"retries": 3}
       7 | 
       8 | 

enclosing = '<module level — runs on import>'
```

This is the case the `max(0, ...)` exists for. Without it, `lo` would be `-1`, and `range(-1, 8)` yields `-1, 0, 1, ...` — Python reads `lines[-1]` as the **last line of the file**, so your excerpt would open with line 24 pasted at the top. No error, just a quietly wrong prompt. That's the worst kind of bug, because the model would dutifully reason about code that isn't there.

Note the backwards scan ran all the way to index 0 without finding a `def`, so `enclosing` kept its default.

## Case 3 — near the bottom, `hi` clamps

`build_context(path, line=24, window=4)`

```
lo = max(0, 24 - 1 - 4) = 19
hi = min(24, 24 + 4)    = min(24, 28) = 24    ← clamped
range(19, 24) → source lines 20..24
```

```
      20 | def compute(expr):
      21 |     return eval(expr)
      22 | 
      23 | 
 >>   24 | os.system("echo startup complete")

enclosing = 'def compute(expr):'
```

**And there's the limitation I flagged, live.** Line 24 is module-level code — it runs on import. But the backwards scan finds `def compute(expr):` on line 20 first and stops. The model is told this line lives inside `compute()`, which is false.

Here that's mostly harmless. On a real repo it matters: module-level `os.system` executes for anyone who imports your package, which is more dangerous than the same call inside a function nobody calls. The heuristic hides the worse case.

The fix is `ast` — parse the file, find the function node whose line span actually contains line 24, get `None`, report module level correctly. Worth doing, and worth writing up in your README as a known limitation you identified and addressed.

## Case 4 — the real default, `window=12`

`build_context(path, line=16)` — this is what actually runs in the pipeline. `lo = 3`, `hi` clamps to 24, so on a file this short you get lines 4–24, nearly everything.

Here is the exact string the judge sends as the user message:

```
File: demo/target.py
Flagged line: 16
Rule: CWE-78 — Shell injection risk
Enclosing function: def handle_upload(request):

Source (>> marks the flagged line):
      4 | API_KEY = "sk-live-8f2b91c7d4e6a0"
      5 | 
      6 | DEFAULTS = {"retries": 3}
      ...
     13 | def handle_upload(request):
     14 |     filename = request.files["f"].filename
     15 |     dest = "/var/data/" + filename
>>   16 |     subprocess.run("cp " + filename + " " + dest, shell=True)
     17 |     return dest
      ...
```

Roughly **190 tokens**, plus ~130 for the system prompt and schema. Call it 320 in, 150 out — about 470 per judgement. Against Groq's 6,000 TPM ceiling that's ~12 findings per minute, which is why `MAX_JUDGED` is 15 and `max_concurrency` is 4.

## Why this excerpt should produce the right verdict

Everything the model needs to answer "is this reachable" is visible: line 14 pulls `filename` from `request.files`, line 15 builds `dest` from it, line 16 concatenates both into a shell command with `shell=True`. That's a complete taint path in three lines — user input to shell execution.

Compare with line 10 inside `bootstrap()`: also `os.system`, also flagged by regex, but the argument is a fixed string with no parameter anywhere. Same rule, same CWE, opposite verdict. That difference is invisible to regex and obvious in this excerpt — which is the entire justification for the milestone.

Try dropping `CONTEXT_WINDOW` to 2 and re-running. Line 14 falls out of the window, the taint path becomes invisible, and the model has to guess. That's a fast way to feel why the window size is a real tuning knob and not an arbitrary constant.