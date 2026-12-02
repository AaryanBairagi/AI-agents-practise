import asyncio
import sys

from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader
from langchain_huggingface import HuggingFaceEmbeddings
from llmfuse import AllProvidersFailedError, AsyncFuseClient, DeadlineExceededError, as_async
from llmfuse.providers import AnthropicProvider, GroqProvider, OpenAIProvider
from llmfuse_chunker import THINK_BLOCK, LLMFuseChunker


load_dotenv()


async def main(pdf_path: str, query: str) -> None:
    groq_provider = as_async(GroqProvider(model="qwen/qwen3.8-27b", max_tokens=4096))
    openai_provider = as_async(OpenAIProvider(model="gpt-4.1-mini", max_tokens=4096))
    anthropic_provider = as_async(AnthropicProvider(model="claude-haiku-5-5", max_tokens=4096))

    client = AsyncFuseClient(
        providers = [groq_provider, openai_provider, anthropic_provider],
        max_wait = 10.0, requests_per_minute = 20, hedge_after = 5.0
    )

    # ---------- R: load, chunk (LLM), embed, retrieve ----------
    pages = PyPDFLoader(pdf_path).load()
    chunks = await LLMFuseChunker(client).split_documents(pages)      # await, not asyncio.run

    embeddings = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
    vector_db = Chroma.from_documents(chunks, embeddings)
    retrieved = vector_db.as_retriever(search_kwargs={"k": 3}).invoke(query)

    print(f"pages: {len(pages)}, chunks: {len(chunks)}")
    for i, doc in enumerate(retrieved, start=1):
        print(f"[page {i}]: {doc.page_content[:300]}")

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

    try:
        response = await client.complete(prompt, timeout=60)      # give up after 60 s total

    except (AllProvidersFailedError, DeadlineExceededError) as error:
        print("Every provider failed:")
        for provider_name, reason in error.errors.items():
            print(f"  {provider_name}: {reason}")
        sys.exit(1)

    print("\n" + THINK_BLOCK.sub("", response.text).strip())          # hide Qwen's <think>
    print(f"\n(answered by: {response.provider})")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2]))                       # the ONE asyncio.run