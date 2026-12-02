import os
import sys

from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from llmfuse import AllProvidersFailedError, FuseClient
from llmfuse.providers import GroqProvider, OpenAIProvider

load_dotenv()

os.environ["GROQ_API_KEY"] = os.getenv("GROQ_API_KEY")
os.environ["OPENAI_API_KEY"] = os.getenv("OPENAI_API_KEY")


pdf_path = sys.argv[1]
query = sys.argv[2]

loader = PyPDFLoader(pdf_path)
pages = loader.load()                                  # one Document per PDF page

splitter = RecursiveCharacterTextSplitter(
    chunk_size=600,
    chunk_overlap=100,
    separators=["\n\n", "\n", ". ", " ", ""],          # biggest break first -> smallest last
)
chunks = splitter.split_documents(pages)

embeddings = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
vector_db = Chroma.from_documents(chunks, embeddings)  # embeds every chunk, stores in RAM
retriever = vector_db.as_retriever(search_kwargs={"k": 3})

retrieved = retriever.invoke(query)                    # top-3 chunks (Documents)

print(f"pages: {len(pages)}, chunks: {len(chunks)}")
hits = [p.metadata["page"] + 1 for p in pages if "coverage" in p.page_content.lower()]
print("pages that contain 'coverage':", hits)
for i, doc in enumerate(retrieved, start=1):
    print(f"\n--- [{i}] page {doc.metadata.get('page', 0) + 1} ---")
    print(doc.page_content[:300])


context = "\n\n".join(
    f"[{i}] (page {doc.metadata.get('page', 0) + 1})\n{doc.page_content}"
    for i, doc in enumerate(retrieved, start=1)
)

prompt = f"""Answer the question using ONLY the context below.
Cite the passages you used like [1] or [2].
If the answer is not in the context, reply: I don't know based on this PDF.

Context:
{context}

Question: {query}
Answer:"""

client = FuseClient(
    providers=[
        GroqProvider(model = "qwen/qwen3.8-27b"),    
        OpenAIProvider(model = "openai/gpt-4.1-mini")                   
    ],
)

try:
    response = client.complete(prompt)
except AllProvidersFailedError as error:
    print("Every provider failed:")
    for provider_name, reason in error.errors.items():
        print(f"  {provider_name}: {reason}")
    sys.exit(1)

print(response.text)
print(f"\n(answered by: {response.provider})")