# split_documents(pages)        ← YOU call this. Loops over all pages.
#    └─ chunk_text(page_text)   ← one page → list of chunk strings
#         ├─ split_sentences    ← text → list of sentences
#         └─ group(sentences)  ← asks the LLM "which sentences go together?"
#              ├─ build_prompt  ← sentences → numbered prompt
#              ├─ parse_groups  ← LLM reply → [[1,2,3],[4,5,6]]   (checked)
#              └─ fallback_groups ← if the LLM messed up: [[1,2,3,4],[5,6]]



import asyncio
import json
import re

from langchain_core.documents import Document
from llmfuse import AsyncFuseClient, LLMFuseError, as_async
from llmfuse.providers import GroqProvider, OpenAIProvider

# a sentence ends at . ! or ?, followed by space, followed by a capital/digit/quote/bracket
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")
THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)   # reasoning models "think out loud"


PROMPT = """You split a document into chunks for a search engine.
Each chunk must be about ONE topic, so it can answer a question on its own.

Rules:
- Use every sentence number exactly once, in the original order.
- A chunk is a run of consecutive sentence numbers.
- Aim for 2 to {max_sentences} sentences per chunk.
- Reply with ONLY JSON, no explanation, like: {{"chunks": [[1, 2, 3], [4, 5]]}}

Sentences:
{numbered}"""


class LLMFuseChunker:
    def __init__(self, client: AsyncFuseClient, max_sentences: int = 8,
                 window: int = 40, concurrency: int = 3):
        self.client = client
        self.max_sentences = max_sentences          # soft upper limit per chunk
        self.window = window                        # max sentences sent in ONE LLM call
        self._gate = asyncio.Semaphore(concurrency) # max LLM calls running at once

    # ---------- 1. text -> sentences ----------
    @staticmethod
    def split_sentences(text: str) -> list[str]:
        text = re.sub(r"\s+", " ", text).strip()    # PDF line breaks/tabs -> single spaces
        return [s for s in SENTENCE_END.split(text) if s]


    # ---------- 2. sentences -> prompt ----------
    def build_prompt(self, sentences: list[str]) -> str:
        numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(sentences, start=1))
        return PROMPT.format(max_sentences=self.max_sentences, numbered=numbered)


    # ---------- 3. LLM reply -> validated groups ----------
    @staticmethod
    def parse_groups(reply: str, n_sentences: int) -> list[list[int]]:
        reply = THINK_BLOCK.sub("", reply)          # drop <think>...</think>
        start, end = reply.find("{"), reply.rfind("}")
        if start == -1 or end == -1:
            raise ValueError("no JSON object in reply")
        groups = json.loads(reply[start:end + 1])["chunks"]

        flat = [number for group in groups for number in group]
        if flat != list(range(1, n_sentences + 1)):  # every number once, in order -> no gaps/dupes
            raise ValueError(f"invalid grouping {groups} for {n_sentences} sentences")
        return groups


    def fallback_groups(self, n_sentences: int) -> list[list[int]]:
        """If the LLM fails or replies garbage: plain fixed-size groups. Never lose text."""
        size = self.max_sentences
        return [list(range(first, min(first + size, n_sentences + 1)))
                for first in range(1, n_sentences + 1, size)]


    async def _group(self, sentences: list[str]) -> list[list[int]]:
        async with self._gate:                      # wait here if `concurrency` calls are running
            try:
                response = await self.client.complete(self.build_prompt(sentences))
                return self.parse_groups(response.text, len(sentences))
            except (LLMFuseError, ValueError, KeyError, TypeError) as error:
                print(f"  [fallback chunking] {type(error).__name__}: {error}")
                return self.fallback_groups(len(sentences))


    # ---------- 4. public API ----------
    async def chunk_text(self, text: str) -> list[str]:
        #Step 1 : Split paragraph into sentences
        sentences = self.split_sentences(text)
        if len(sentences) <= 2:                     # too short to be worth an LLM call
            return [" ".join(sentences)] if sentences else []

        #Step 2 : Group all the sentences into a list
        chunks = []
        for start in range(0, len(sentences), self.window):
            part = sentences[start:start + self.window]
            for group in await self._group(part):
                chunks.append(" ".join(part[n - 1] for n in group))   # numbers are 1-based
                
        return chunks


    async def split_documents(self, pages: list[Document]) -> list[Document]:
        """Drop-in for splitter.split_documents(pages), but you must `await` it."""
        per_page = await asyncio.gather(*(self.chunk_text(p.page_content) for p in pages))
        return [
            Document(page_content=text, metadata={**page.metadata, "chunk": i})
            for page, texts in zip(pages, per_page)
            for i, text in enumerate(texts)
        ]


async def main() -> None:
    providers = [
        as_async(GroqProvider(model="qwen/qwen3.8-27b", max_tokens=4096)),
        as_async(OpenAIProvider(model="gpt-4.1-mini", max_tokens=4096)),
    ]
    client = AsyncFuseClient(providers=providers, max_wait=10.0, requests_per_minute=20)

    sample = ("The heap stores all objects. It is shared by all threads. "
              "The garbage collector frees unused objects. "
              "HashMap stores key-value pairs in buckets. Collisions form a linked list. "
              "It resizes after 12 entries by default.")

    chunker = LLMFuseChunker(client)
    for i, chunk in enumerate(await chunker.chunk_text(sample), start=1):
        print(f"chunk {i}: {chunk}")


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    asyncio.run(main())