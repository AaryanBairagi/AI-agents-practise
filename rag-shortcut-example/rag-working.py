import os

import dotenv
from langchain_chroma import Chroma
from langchain_community.document_loaders import DirectoryLoader, TextLoader
from langchain_experimental.text_splitter import SemanticChunker
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_huggingface import HuggingFaceEmbeddings

dotenv.load_dotenv()

# Paths are anchored to this script's folder, so it works no matter where you run it from
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DOCS_PATH = os.path.join(BASE_DIR, "sample_docs")
INDEX_DIR = os.path.join(BASE_DIR, "index_docs")

EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


def load_documents(docs_path: str) -> list:
    """Load all the text files from the documents' directory."""
    print(f"Loading Documents from path : {docs_path}")

    if not os.path.exists(docs_path):
        raise FileNotFoundError(f"The path {docs_path} does not exist. Please create one.")

    loader = DirectoryLoader(
        path=docs_path,
        glob="*.txt",
        show_progress=True,
        loader_cls=TextLoader,
    )

    documents = loader.load()

    if len(documents) == 0:
        raise FileNotFoundError(f"No .txt files found in {docs_path}.")

    return documents


def split_documents(documents: list, embedding_model) -> list:
    """Split documents into semantically coherent chunks."""
    text_splitter = SemanticChunker(embeddings=embedding_model)
    chunks = text_splitter.split_documents(documents)
    print(f"Split {len(documents)} document(s) into {len(chunks)} chunk(s)")
    return chunks


def get_vector_store(embedding_model):
    """Load the persisted Chroma index if it exists, otherwise build it once.

    Chroma.from_documents APPENDS to an existing index, so building on every run
    would duplicate every chunk. Delete the index_docs folder to rebuild after
    changing your documents.
    """
    if os.path.exists(INDEX_DIR):
        print(f"Loading existing vector store from : {INDEX_DIR}")
        return Chroma(
            persist_directory=INDEX_DIR,
            embedding_function=embedding_model,
        )

    documents = load_documents(DOCS_PATH)
    chunks = split_documents(documents, embedding_model)

    vector_store = Chroma.from_documents(
        documents=chunks,
        embedding=embedding_model,
        persist_directory=INDEX_DIR,
    )
    print("Vector store created successfully")
    return vector_store


def retrieve_chunks(query: str, vector_store) -> str:
    """Return the top-3 most similar chunks joined into one context string."""
    chunks = vector_store.similarity_search(query, k=3)
    return "\n\n".join(chunk.page_content for chunk in chunks)


def answer_the_query(query: str, chunks: str, chat_history: list, llm) -> str:
    messages = [
        ("system", f"Based on the given chunks : {chunks} , answer the user query"),
        *chat_history,
        ("user", query),
    ]

    response = llm.invoke(messages)

    # Some models return content as a list of blocks instead of a plain string
    if isinstance(response.content, list):
        return "".join(
            block["text"] for block in response.content
            if isinstance(block, dict) and block.get("type") == "text"
        )

    return response.content


def start_chat(vector_store, llm, chat_history: list):
    print("Ask me a question. Type 'quit' or 'exit' to exit")

    while True:
        question = input("\nEnter your question : ").strip()

        if not question:
            continue

        if question.lower() in ("quit", "exit"):
            print("Goodbye :)")
            break

        chunks = retrieve_chunks(question, vector_store)
        response = answer_the_query(question, chunks, chat_history, llm)

        print(f"AI response : {response}")

        chat_history.append(("user", question))
        chat_history.append(("assistant", response))


def show_chat_history(chat_history: list):
    print(chat_history)


def main():
    print("MAIN")

    # 1. Load the embedding model ONCE and reuse it everywhere
    embedding_model = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL_NAME)

    # 2. Load the existing index, or load docs -> chunk -> embed -> save (first run only)
    vector_store = get_vector_store(embedding_model)

    # 3. Create the LLM once
    llm = ChatGoogleGenerativeAI(
        model="gemma-4-31b-it",
        max_tokens=1024,
    )

    # 4. Chat loop
    chat_history = []
    start_chat(vector_store, llm, chat_history)


if __name__ == "__main__":
    main()