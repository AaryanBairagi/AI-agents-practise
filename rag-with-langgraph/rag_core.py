"""Core RAG agent: document loading, FAISS index, tools, and the LangGraph loop.

Kept free of Streamlit imports so it can be tested from a plain script.
"""

import glob
import operator
import os
from typing import Annotated, Literal, TypedDict

from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.messages import AnyMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_groq import ChatGroq
from langgraph.graph import END, START, StateGraph

DOCS_DIR = "sample"
INDEX_DIR = "faiss-index"
EMBED_MODEL = "models/gemini-embedding-001"
CHAT_MODEL = "qwen/qwen3.8-27b"
MAX_CHUNK_CHARS = 500
TOP_K = 3

SYSTEM_PROMPT = """You are a helpful assistant for Meridian Logistics.

You have two kinds of tools:
- add, subtract, multiply for arithmetic
- search_docs to look up the Meridian operations handbook

Always call search_docs before answering any question about Meridian's
facilities, inventory tiers, safety protocol, shifts, fleet, service levels,
escalation, or procurement. Answer only from what search_docs returns. If the
retrieved text does not contain the answer, say you could not find it in the
handbook rather than guessing.
"""


# ---------------------------------------------------------------- chunking

def load_and_split(docs_dir: str = DOCS_DIR, max_chars: int = MAX_CHUNK_CHARS) -> list[Document]:
    """Read every .txt in docs_dir and pack paragraphs into ~max_chars chunks."""
    chunks: list[Document] = []

    for file_path in glob.glob(os.path.join(docs_dir, "*.txt")):
        with open(file_path, mode="r", encoding="utf-8") as file:
            text = file.read()

        source = os.path.basename(file_path)
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]

        current = ""
        for para in paragraphs:
            if current and len(current) + len(para) + 2 > max_chars:
                chunks.append(Document(page_content=current, metadata={"source": source}))
                current = para
            else:
                current = (current + "\n\n" + para).strip()

        if current:
            chunks.append(Document(page_content=current, metadata={"source": source}))

    return chunks


# ------------------------------------------------------------- vector store

def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    return GoogleGenerativeAIEmbeddings(model=EMBED_MODEL)


def build_index(docs_dir: str = DOCS_DIR, index_dir: str = INDEX_DIR) -> int:
    """Build the FAISS index from scratch and save it. Returns the chunk count."""
    chunks = load_and_split(docs_dir)
    if not chunks:
        raise ValueError(f"No .txt files found in '{docs_dir}/'")

    store = FAISS.from_documents(chunks, get_embeddings())
    store.save_local(index_dir)
    return len(chunks)


def load_index(index_dir: str = INDEX_DIR) -> FAISS:
    """Load the index, building it first if it isn't on disk yet."""
    if not os.path.exists(os.path.join(index_dir, "index.faiss")):
        build_index(index_dir=index_dir)

    return FAISS.load_local(
        index_dir,
        get_embeddings(),
        allow_dangerous_deserialization=True,
    )


# -------------------------------------------------------------------- tools

@tool
def add(a: int, b: int) -> int:
    """Add two numbers a and b."""
    return a + b


@tool
def subtract(a: int, b: int) -> int:
    """Subtract b from a."""
    return a - b


@tool
def multiply(a: int, b: int) -> int:
    """Multiply two numbers a and b."""
    return a * b


def make_search_tool(vector_store: FAISS):
    """Build the search tool over an already-loaded store.

    Taking the store as an argument keeps it out of the function body, so the
    index is not reloaded from disk on every single call.
    """

    @tool
    def search_docs(query: str) -> str:
        """Search the Meridian Logistics operations handbook. Covers facilities,
        inventory tiers, safety protocol, shift structure, fleet, technology
        systems, client service levels, escalation, and procurement."""
        docs = vector_store.similarity_search(query, k=TOP_K)
        if not docs:
            return "No matching passages found in the handbook."
        return "\n\n---\n\n".join(
            f"[source: {d.metadata.get('source', 'unknown')}]\n{d.page_content}"
            for d in docs
        )

    return search_docs


# -------------------------------------------------------------------- graph

class StateSchema(TypedDict):
    messages: Annotated[list[AnyMessage], operator.add]
    llm_calls: int


def build_agent(vector_store: FAISS, max_tool_loops: int = 5):
    """Wire up the ReAct loop and return the compiled graph."""
    tools = [add, subtract, multiply, make_search_tool(vector_store)]
    tools_by_name = {t.name: t for t in tools}

    llm = ChatGroq(model=CHAT_MODEL, max_tokens=1024, temperature=0.2)
    llm_with_tools = llm.bind_tools(tools)

    def llm_node(state: StateSchema) -> dict:
        response = llm_with_tools.invoke(
            [SystemMessage(content=SYSTEM_PROMPT), *state["messages"]]
        )
        return {
            "messages": [response],
            "llm_calls": state.get("llm_calls", 0) + 1,
        }

    def tool_node(state: StateSchema) -> dict:
        results = []
        for call in state["messages"][-1].tool_calls:
            selected = tools_by_name.get(call["name"])
            if selected is None:
                output = f"Unknown tool: {call['name']}"
            else:
                try:
                    output = str(selected.invoke(call["args"]))
                except Exception as exc:
                    output = f"Tool error: {exc}"
            results.append(ToolMessage(content=output, tool_call_id=call["id"]))
        return {"messages": results}

    def should_continue(state: StateSchema) -> Literal["tool_node", "__end__"]:
        # Hard stop so a confused model can't loop forever on your API quota.
        if state.get("llm_calls", 0) >= max_tool_loops:
            return END
        if getattr(state["messages"][-1], "tool_calls", None):
            return "tool_node"
        return END

    builder = StateGraph(StateSchema)
    builder.add_node("llm_node", llm_node)
    builder.add_node("tool_node", tool_node)

    builder.add_edge(START, "llm_node")
    builder.add_conditional_edges("llm_node", should_continue, ["tool_node", END])
    builder.add_edge("tool_node", "llm_node")

    return builder.compile()