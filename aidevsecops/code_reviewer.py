import operator #used for concatenation of two lists
import re #std. lib. used for regex
import os
import time # used later to reschedule the llm call when token limit hits
import warnings, logging
from pydantic import BaseModel , Field
from typing import Literal , TypedDict , Annotated , Optional
from langgraph.graph import StateGraph , START , END
from pathlib import Path
from langgraph.types import Send

warnings.filterwarnings("ignore", category=UserWarning, module="langchain_google_genai")
logging.getLogger("google_genai").setLevel(logging.ERROR)


class Finding(BaseModel) : 
    file : str
    line : int                                                   
    severity : Literal["critical" , "high" , "medium" , "low"]    
    cwe : str #CWE stands for Common Weakness Enumeration. 
    title : str
    evidence : str
    confidence : float = Field(ge = 0.0 , le = 1.0)


class Verdict(BaseModel) : 
    is_real : bool = Field(description="True if untrusted input can actually reach this line. "
                           "False if it is a false positive.")
    reasoning : str = Field(description = "One or two lines. Cite the specifics - variables or parameters")
    confidence : float = Field(ge = 0.0 , le = 1.0 , description="How sure you are 0.0 to 1.0")
    suggested_fix : str = Field(description="The concrete safer replacement, or empty string if not real.")


class Judged(BaseModel) :
    """One finding. Verdict is none when LLM call fails"""
    finding : Finding
    verdict : Optional[Verdict] = None #optional list of Verdict
    error : Optional[str] = None


class ReviewState(TypedDict):
    """The parent graph's state. Lives for the entire run."""
    repo_path : str
    files : list[str]
    report : str
    findings : Annotated[list[Finding] , operator.add]
    judged : Annotated[list[Judged] , operator.add]


class FileTask(TypedDict):
    """The payload ONE spawned worker receives. Not the parent state."""
    path: str


class JudgeTask(TypedDict):
    """Payload for one judge worker."""
    finding: Finding

 
RULES = [
    (re.compile(r'(?i)\b(api[_-]?key|secret|passwd|password|token)\s*=\s*["\'][^"\']{8,}'), 
     "CWE-798" , "Hardcoded credential" , "high"),
    (re.compile(r'(?i)\baws_secret_access_key\s*=\s*["\'][^"\']+'), 
     "CWE-798" , "Hardcoded credential" , "high"),
    (re.compile(r'-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----'), 
     "CWE-798", "Private key in source", "critical"),
    (re.compile(r'\beval\s*\('),   "CWE-95",  "Use of eval()",             "high"),
    (re.compile(r'\bexec\s*\('),   "CWE-95",  "Use of exec()",             "high"),
    (re.compile(r'subprocess\.\w+\([^)]*shell\s*=\s*True'),
                                   "CWE-78",  "Shell injection risk",      "critical"),
    (re.compile(r'\bos\.system\s*\('),
                                   "CWE-78",  "Use of os.system()",        "critical"),
    (re.compile(r'\bpickle\.loads?\s*\('),
                                   "CWE-502", "Unsafe deserialization",    "high"),
    (re.compile(r'\byaml\.load\s*\((?![^)]*Loader\s*=)'),
                                   "CWE-502", "yaml.load without Loader",  "high"),
    (re.compile(r'verify\s*=\s*False'),
                                   "CWE-295", "TLS verification disabled", "medium"),
]


SKIP_DIRS = {".venv" , "env" , "venv" , "node_modules" , ".git" , "dist" , "build" , 
            "site-packages" , "__pycache__" , ".mypy_cache", ".pytest_cache"}

MAX_FILES = 40
MAX_JUDGED = 15          # FIX: was 45 — free tier will 429 long before that. Raise once stable.
CONTEXT_WINDOW = 12

SEVERITY_ORDER = {"critical" : 0 , "high" : 1 , "medium" : 2 , "low" : 3}

GEMINI_KEY = os.getenv("GEMINI_API_KEY")
USE_LLM = bool(GEMINI_KEY)
_judge_llm = None


###################------------LLM--------------#################

if USE_LLM : 
    from langchain_google_genai import ChatGoogleGenerativeAI

    llm = ChatGoogleGenerativeAI(
        # FIX: was "gemma-4-31b-it". Gemma models on the Google AI API do not
        # support function calling, which is how with_structured_output works.
        model = "gemini-3.6-flash",
        google_api_key = GEMINI_KEY,   # FIX: the client looks for GOOGLE_API_KEY, not GEMINI_API_KEY
        max_tokens = 2048,
        temperature = 0,               # FIX: was 0.2 — a judge must be deterministic
    )

    _judge_llm = llm.with_structured_output(Verdict) #it will generate output in Verdict format


JUDGE_SYSTEM = """
You are a precise application security reviewer.

You are given ONE suspicious line already flagged by a pattern matcher and the surrounding source code. 
The scanner is dumb , it only matched source code.

Your single question: can data an attacker controls reach the flagged line?
Attacker-controlled means HTTP request data, CLI arguments, environment values,
file contents, database rows, or anything passed in from outside the module.

Mark is_real = false when the value is a hardcoded constant, a developer-only
script, test code, or otherwise unreachable from outside. Do not invent risk to
seem thorough. A confident false positive is worse than a missed nitpick.
"""

###################------------CONTEXT BUILD--------------#################

def build_context(path: str, line: int, window: int = CONTEXT_WINDOW) -> tuple[str, str]:
    try:
        lines = Path(path).read_text(errors="ignore").splitlines()
    except OSError:
        return "(unreadable)", "(unknown)"

    low = max(0, line - 1 - window)
    high = min(len(lines), line + window)

    excerpt = "\n".join(
        f"{'>>' if i + 1 == line else '  '} {i + 1:4d} | {lines[i]}"
        for i in range(low, high)
    )

    enclosing = "<module level — runs on import>"
    for i in range(min(line, len(lines)) - 1, -1, -1):
        stripped = lines[i].lstrip()
        if stripped.startswith("def ") or stripped.startswith("async def "):
            enclosing = stripped
            break

    return excerpt, enclosing


###################------------NODES--------------#################

def discover(state : ReviewState) -> dict :
    root = Path(state["repo_path"]).expanduser().resolve()

    if not root.exists():
        raise FileNotFoundError(f"{root} does not exist")

    files = [
        str(p) for p in root.rglob("*")
        if p.suffix in {".py" , ".js" , ".ts" , ".env" , ".yaml" , ".yml"}
        and p.is_file()
        and not SKIP_DIRS & set(p.parts)
    ]

    files.sort()

    print(f"[discover] {len(files)} -> spawning { min(len(files) , MAX_FILES) } workers")

    return {"files" : files[ : MAX_FILES]}


def fan_out_files(state : ReviewState) -> list[Send] | str :
    """
    NOT a node. A routing function on a conditional edge.
    Returns one Send per file — LangGraph spawns that many live instances.
    """
    if not state["files"]:
        return "summarize"
    return [Send("analyze_file" , {"path" : p}) for p in state["files"]]

 
def analyze_file(task: FileTask) -> dict:
    """
    Runs once PER FILE. Receives the Send payload, not ReviewState.
    `task["path"]` exists; `task["files"]` does not.
    """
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
                out.append(Finding(
                    file=path, line=lineno, severity=severity, cwe=cwe,
                    title=title, evidence=text.strip()[:160], confidence=0.5,
                ))
    return {"findings": out}                     # merges into PARENT state
 

def gather(state : ReviewState) -> dict :
    """
    A barrier. Does no work — exists so every analyze_file instance finishes
    before we fan out again. You cannot fan out twice without joining first.
    """
    n = len(state.get("findings" , []))
    print(f"[gather] {n} candidates  judging -> { min(n , MAX_JUDGED) }")
    return {}


def fan_out_findings(state : ReviewState) -> list[Send] | str :   # FIX: added return annotation
    findings = sorted(
        state.get("findings" , []),
        key = lambda f : (SEVERITY_ORDER[f.severity] , f.file , f.line) #comparator: what to sort on
        ) #worst/severe first
    findings = findings[ : MAX_JUDGED]

    if not findings:
        return "summarize"

    return [Send("judge" , {"finding" : f}) for f in findings]


def _stub_verdict (f : Finding) -> Verdict : 
    """Used when GEMINI API key is unset, so test the graph for free"""
    return Verdict(
        is_real = f.severity in ["critical" , 'high'],
        reasoning = "STUB — no API key set, severity used as a stand-in.",
        confidence = 0.5,
        suggested_fix = ""
    )


def _invoke_with_retry(messages, attempts: int = 3):
    """Gemini api may throw rate limit when you exceed tokens-per-minute. Back off and retry."""
    for n in range(attempts):
        try:
            result = _judge_llm.invoke(messages)
            # FIX: structured output can come back empty. Without this the finding
            # lands in "needs manual review" with error=None and no explanation.
            if result is None:
                raise ValueError("model returned no structured output")
            return result
        except Exception:
            if n == attempts - 1:
                raise
            time.sleep(2 ** n * 3)               


def judge(task : JudgeTask) -> dict :
    """Runs once PER FINDING. One LLM call , one typed answer"""
    f = task["finding"]

    if not USE_LLM:
        return {"judged": [Judged(finding=f, verdict=_stub_verdict(f))]}

    excerpt , enclosing = build_context(f.file , f.line)

    user_msg = (
        f"File: {f.file}\n"
        f"Flagged line: {f.line}\n"
        f"Rule: {f.cwe} — {f.title}\n"
        f"Enclosing function: {enclosing}\n\n"
        f"Source (>> marks the flagged line):\n{excerpt}"
    )

    print(f"  [judge] {Path(f.file).name}:{f.line} {f.cwe}")

    try : 
        judged_verdict = _invoke_with_retry([
            {"role" : "system" , "content" : JUDGE_SYSTEM},
            {"role" : "user" , "content" : user_msg}
        ])

        return {"judged": [Judged(finding=f, verdict=judged_verdict)]}

    except Exception as e :
        # NEVER drop a finding because the model failed. Degrade toward showing MORE.
        return {"judged": [Judged(finding=f, error=f"{type(e).__name__}: {e}"[:160])]}


def summarize(state: ReviewState) -> dict:
    judged = state.get("judged", [])
    raw = state.get("findings", [])
 
    confirmed = [j for j in judged if j.verdict and j.verdict.is_real]
    dismissed = [j for j in judged if j.verdict and not j.verdict.is_real]
    unreviewed = [j for j in judged if j.verdict is None]
 
    confirmed.sort(key=lambda j: (SEVERITY_ORDER[j.finding.severity], j.finding.file, j.finding.line))
 
    out = [
        f"{len(raw)} regex candidates -> {len(judged)} reviewed "
        f"-> {len(confirmed)} confirmed, {len(dismissed)} dismissed, "
        f"{len(unreviewed)} need manual review",
        "",
        "CONFIRMED",
        "─────────",
    ]
    for j in confirmed:
        f, v = j.finding, j.verdict
        out.append(f"  [{f.severity:<8}] {f.cwe:<9} {f.file}:{f.line}  (conf {v.confidence:.2f})")
        out.append(f"             {f.title} — {f.evidence}")
        out.append(f"             why: {v.reasoning}")
        if v.suggested_fix:
            out.append(f"             fix: {v.suggested_fix}")
        out.append("")
 
    if dismissed:
        out += ["DISMISSED AS FALSE POSITIVES", "───────────────────────────"]
        for j in dismissed:
            f = j.finding
            out.append(f"  {f.cwe:<9} {f.file}:{f.line}  {f.title}")
            out.append(f"             why: {j.verdict.reasoning}")
        out.append("")
 
    if unreviewed:
        out += ["NEEDS MANUAL REVIEW (judge failed)", "──────────────────────────────────"]
        for j in unreviewed:
            f = j.finding
            out.append(f"  [{f.severity:<8}] {f.cwe:<9} {f.file}:{f.line}  {f.title}")
            out.append(f"             error: {j.error}")
 
    return {"report": "\n".join(out)}


###################------------GRAPH--------------#################
 
def build_graph():
    builder_graph = StateGraph(ReviewState)

    builder_graph.add_node("discover" , discover)
    builder_graph.add_node("analyze_file" , analyze_file)
    builder_graph.add_node("judge" , judge)
    builder_graph.add_node("gather" , gather)
    builder_graph.add_node("summarize" , summarize)

    builder_graph.add_edge(START , "discover")

    builder_graph.add_conditional_edges(
        "discover" ,
        fan_out_files ,
        ["analyze_file" , "summarize"] ,
    )

    builder_graph.add_edge("analyze_file" , "gather")

    builder_graph.add_conditional_edges(
        "gather",
        fan_out_findings,
        ["judge" , "summarize"]
    )

    builder_graph.add_edge("judge" , "summarize")

    builder_graph.add_edge("summarize" , END)

    return builder_graph.compile()


graph = build_graph()


def save_graph_png(path : str = "graph.png") :
    """Call manually — draw_mermaid_png() makes a network call to mermaid.ink."""
    graph.get_graph().draw_mermaid_png(output_file_path = path)
    print(f"wrote {path}")


def smoke_test_llm() :
    """Ten-second check that the model can actually produce structured output."""
    if not USE_LLM :
        print("no GEMINI_API_KEY set — stub mode")
        return
    try :
        v = _judge_llm.invoke([
            {"role" : "system" , "content" : JUDGE_SYSTEM},
            {"role" : "user" , "content" : "def f(req): eval(req.args['q'])  # flagged line 1"},
        ])
        print("structured output OK ->" , v)
    except Exception as e :
        print(f"structured output FAILED -> {type(e).__name__}: {e}")


###################------------MAIN--------------#################

if __name__ == "__main__":
    import sys
 
    args = sys.argv[1:]

    if "--smoke" in args :                      
        smoke_test_llm()
        sys.exit(0)

    if "--png" in args :                         
        save_graph_png()
        sys.exit(0)

    target = args[0] if args else "."

    print(f"[mode] {'LLM (Gemini)' if USE_LLM else 'STUB — set GEMINI_API_KEY for real judging'}")

    result = graph.invoke(
        {"repo_path": target},
        config={"max_concurrency": 2},           
    )

    print()
    print(result["report"])
