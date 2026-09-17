import dotenv
import os
from langchain_chroma import Chroma
from langchain_experimental.text_splitter import SemanticChunker
from langchain_community.document_loaders import DirectoryLoader , TextLoader
from langchain_google_genai import GoogleGenerativeAIEmbeddings , ChatGoogleGenerativeAI
from langchain_huggingface import HuggingFaceEmbeddings


dotenv.load_dotenv()

INDEX_DIR = "index_docs"

def load_documents(docs_path="sample_docs") :
    """Load all the text file from the documents' directory"""
    print("Loading Documents from path : {docs_path}")

    if not os.path.exists(docs_path):
        raise FileNotFoundError(f"The path {docs_path} does not exist. Please create one.")
    
    loader = DirectoryLoader(
        path = docs_path,
        glob = "*.txt",
        show_progress = True,
        loader_cls = TextLoader,
    )

    documents = loader.load()

    if len(documents) == 0 :
        raise FileNotFoundError(f"Files does'nt exist in the given directory path.")

    return documents


def split_documents(docs_path):
    embedding_model = HuggingFaceEmbeddings(model_name = "sentence-transformers/all-MiniLM-L6-v2")

    text_splitter = SemanticChunker(
        embeddings = embedding_model
    )

    chunks = text_splitter.split_documents(docs_path)

    return chunks


def save_vector_store(chunks : list):
    """Create and persist vector database using chroma db"""

    embeddings_model = HuggingFaceEmbeddings(model_name = "sentence-transformers/all-MiniLM-L6-v2") 

    vector_store = Chroma.from_documents(documents = chunks , embedding = embeddings_model, persist_directory=INDEX_DIR)
    print("Vector store created successfully")
    return vector_store


def retrieve_chunks(query : str) -> str :
    embedding_model = HuggingFaceEmbeddings(model_name = "sentence-transformers/all-MiniLM-L6-v2")
    vector_store = Chroma(
        persist_directory=INDEX_DIR,
        embedding_function=embedding_model
    )    
    chunks = vector_store.similarity_search(query , k = 3)
    return "\n\n".join(chunk.page_content for chunk in chunks)


chat_history = []


def answer_the_query(query : str , chunks : str , chat_history : list) -> str:
    llm = ChatGoogleGenerativeAI(
        model = "gemma-4-31b-it",
        max_tokens = 1024,
    )

    messages = [
        ("system" , f"Based on the given chunks : {chunks} , answer the user query"),
        
    ]

    messages.extend(chat_history)
    messages.append(("user" , query))
    response = llm.invoke(messages)

    return response.content


def start_chat() : 
    print("Ask me a question. Type 'quit' to exit")

    while True:
        question = input("\nEnter your question : ")

        if question.lower() == "exit":
            print("Goodbye :)")
            break

        chunks = retrieve_chunks(question)

        response = answer_the_query(question , chunks , chat_history)

        print(f"AI response : {response}")

        chat_history.append(("user", question))
        chat_history.append(("assistant", response))

def show_chat_history() : 
    print(chat_history)


def main():
    print("MAIN")

    #1. Load the Documents
    documents = load_documents()

    #2. Convert them to chunks
    chunks = split_documents(documents)

    #3. Save these documents into vector stores
    vector_store = save_vector_store(chunks)

    start_chat()

if __name__ == "__main__":
    main()