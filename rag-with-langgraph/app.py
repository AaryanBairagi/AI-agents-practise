"""Streamlit chat UI for the Meridian handbook RAG agent."""

import os

import dotenv
import streamlit as st
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

st.set_page_config(page_title="Meridian Handbook Assistant", page_icon="📦")


# ----------------------------------------------------------------- API keys
# Keys must land in os.environ before rag_core is imported, because the
# LangChain clients read them at construction time.

dotenv.load_dotenv(dotenv.find_dotenv(usecwd=True))


def _read_secret(name: str) -> str | None:
    """Prefer Streamlit secrets, fall back to the environment.

    Touching st.secrets raises StreamlitSecretNotFoundError when no
    secrets.toml exists anywhere, so this cannot be a plain .get().
    """
    try:
        return st.secrets[name]
    except Exception:
        return os.environ.get(name)


def _load_keys() -> list[str]:
    missing = []
    for name in ("GROQ_API_KEY", "GEMINI_API_KEY"):
        value = _read_secret(name)
        if value:
            os.environ[name] = value
        else:
            missing.append(name)
    return missing


missing_keys = _load_keys()
if missing_keys:
    st.error(
        "Missing API key(s): "
        + ", ".join(missing_keys)
        + "\n\nLocally, add them to a `.env` file in the project root. "
        "On Streamlit Cloud, add them under Settings → Secrets."
    )
    st.stop()

from rag_core import build_agent, load_index  # noqa: E402


# ----------------------------------------------------------------- resources
# Streamlit re-runs this whole script on every interaction. Without
# cache_resource, each message would rebuild the embeddings client and reload
# the FAISS index from disk.

@st.cache_resource(show_spinner="Loading knowledge base…")
def get_agent():
    vector_store = load_index()
    return build_agent(vector_store)


try:
    agent = get_agent()
except Exception as exc:
    st.error(f"Could not start the agent: {exc}")
    st.stop()


# ---------------------------------------------------------------------- UI

st.title("📦 Meridian Handbook Assistant")
st.caption("Ask about facilities, safety protocol, shifts, fleet, or service levels.")

with st.sidebar:
    st.subheader("Try asking")
    st.markdown(
        "- Which facilities are rated for hazardous material storage?\n"
        "- What is the night shift differential?\n"
        "- A T5 discrepancy is found at BHW-01. What happens?\n"
        "- What is 9 + 9?"
    )
    show_steps = st.toggle("Show tool calls", value=True)
    if st.button("Clear conversation"):
        st.session_state.messages = []
        st.rerun()

if "messages" not in st.session_state:
    st.session_state.messages = []

# Replay the visible part of the conversation. Tool messages stay in state for
# the model but are not rendered as chat bubbles.
for msg in st.session_state.messages:
    if isinstance(msg, HumanMessage):
        with st.chat_message("user"):
            st.markdown(msg.content)
    elif isinstance(msg, AIMessage) and msg.content:
        with st.chat_message("assistant"):
            st.markdown(msg.content)


def render_steps(new_messages: list) -> None:
    """Show what the agent did between the question and the answer."""
    steps = []
    for msg in new_messages:
        if isinstance(msg, AIMessage) and msg.tool_calls:
            for call in msg.tool_calls:
                steps.append(("call", call["name"], call["args"]))
        elif isinstance(msg, ToolMessage):
            steps.append(("result", None, msg.content))

    call_count = len([s for s in steps if s[0] == "call"])
    if call_count == 0:
        return

    with st.expander(f"{call_count} tool call(s)"):
        for kind, name, payload in steps:
            if kind == "call":
                st.markdown(f"**→ {name}**")
                st.code(str(payload), language="json")
            else:
                st.markdown("**← result**")
                st.text(str(payload)[:2000])


if prompt := st.chat_input("Ask a question…"):
    st.session_state.messages.append(HumanMessage(content=prompt))
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        sent_count = len(st.session_state.messages)
        result = None

        with st.spinner("Thinking…"):
            try:
                result = agent.invoke({
                    "messages": st.session_state.messages,
                    "llm_calls": 0,
                })
            except Exception as exc:
                st.error(f"Something went wrong: {exc}")

        if result is not None:
            new_messages = result["messages"][sent_count:]
            answer = result["messages"][-1].content or "(no answer returned)"

            st.markdown(answer)
            if show_steps:
                render_steps(new_messages)

            # Keep the full history, tool messages included. The API rejects an
            # AIMessage carrying tool_calls that is not followed by its matching
            # ToolMessage, so these must stay paired.
            st.session_state.messages = result["messages"]