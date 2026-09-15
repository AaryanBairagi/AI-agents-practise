"""Rebuild the FAISS index from sample/*.txt.

Run this after editing or adding documents:

    python build_index.py
"""

import dotenv

dotenv.load_dotenv()

from rag_core import DOCS_DIR, INDEX_DIR, build_index

if __name__ == "__main__":
    count = build_index()
    print(f"Indexed {count} chunks from {DOCS_DIR}/ into {INDEX_DIR}/")