import os
import sys
from pathlib import Path
import uuid
import json
import logfire

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from qdrant_client import QdrantClient
from qdrant_client.http import models

from app.config import settings
from app.services.retrieval.embedding import embed_texts, get_embedding_dim
from app.ingestion.loaders.pdf import parse_pdf
from app.ingestion.loaders.html import parse_html
from app.ingestion.loaders.text import parse_text
from app.ingestion.chunking.splitter import chunk_text

# Local folder where parsed + chunked JSON metadata is saved (replaces GCS processed bucket)
PROCESSED_DATA_DIR = "processed_data"

# Initialize Qdrant Client
qdrant_client = QdrantClient(
    url=settings.QDRANT_URL,
    api_key=settings.QDRANT_API_KEY,
)


def ensure_qdrant_collection() -> None:
    if not settings.QDRANT_URL:
        raise RuntimeError("QDRANT_CLUSTER_ENDPOINT is not configured.")
    if not settings.QDRANT_API_KEY:
        raise RuntimeError("QDRANT_API_KEY is not configured.")

    collection_name = settings.QDRANT_COLLECTION
    vector_size = get_embedding_dim()

    if qdrant_client.collection_exists(collection_name=collection_name):
        return

    qdrant_client.create_collection(
        collection_name=collection_name,
        vectors_config=models.VectorParams(
            size=vector_size,
            distance=models.Distance.COSINE,
        ),
    )
    logfire.info(f"Created Qdrant collection '{collection_name}' with {vector_size}-dim vectors.")


def save_processed_locally(data: dict, source_type: str, filename: str) -> str:
    """Save parsed chunk metadata as JSON in processed_data/<source_type>/."""
    folder = os.path.join(PROCESSED_DATA_DIR, source_type)
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, f"{filename}.json")
    with open(dest, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return dest


def process_file(file_path: str, filename: str, source_type: str):
    """Parse → chunk → save locally → embed → index in Qdrant."""
    with logfire.span("Processing File", file=filename, source=source_type):
        try:
            # 1. Extract text based on file extension
            ext = filename.lower().rsplit(".", 1)[-1]
            if ext == "pdf":
                full_text = parse_pdf(file_path)
            elif ext in ("html", "htm"):
                full_text = parse_html(file_path)
            elif ext == "txt":
                full_text = parse_text(file_path)
            elif ext in ("docx", "pptx"):
                from app.ingestion.loaders.office import parse_office
                full_text = parse_office(file_path)
            else:
                logfire.warning(f"Skipping unsupported file type: {filename}")
                return

            if not full_text or not full_text.strip():
                logfire.warning(f"No text extracted from {filename} — skipping.")
                return
            logfire.info(f"Extracted text from {filename}.")

            # 2. Chunk the extracted text 
            chunks = chunk_text(full_text)
            if not chunks:
                logfire.warning(f"No chunks created for {filename} — skipping.")
                return
            logfire.info(f"Text split into {len(chunks)} chunks.")
            
            # 3. Save processed metadata locally
            processed_data = {
                "filename": filename,
                "source_type": source_type,
                "chunks": chunks,
            }
            local_path = save_processed_locally(processed_data, source_type, filename)
            logfire.info(f"Saved processed data → {local_path}")

            # 4. Embed and index in Qdrant
            with logfire.span("Vectorizing & Indexing"):
                ensure_qdrant_collection()
                embeddings = embed_texts(chunks)
                points = [
                    models.PointStruct(
                        id=str(uuid.uuid4()),
                        vector=vector,
                        payload={
                            "text": chunk,
                            "source": filename,
                            "source_type": source_type,
                        },
                    )
                    for chunk, vector in zip(chunks, embeddings)
                ]

                qdrant_client.upsert(
                    collection_name=settings.QDRANT_COLLECTION,
                    points=points,
                )
                logfire.info(f"Indexed {len(points)} points to Qdrant from {filename}.")

        except Exception as e:
            logfire.error(f"Failed to process {filename}: {e}")



def process_directory(base_dir: str, source_type: str):
    print(f"Processing directory '{base_dir}' as '{source_type}'.")
    with logfire.span(
        "process_directory",
        base_dir=base_dir,
        source_type=source_type,
    ):
        all_texts = []
        files = [f for f in os.listdir(base_dir) if os.path.isfile(os.path.join(base_dir, f))]
        print(f"Found {len(files)} files in directory '{base_dir}':")
        for file in files:
            text = process_file(os.path.join(base_dir, file), file, source_type)
            if text:
                all_texts.append(text)
            #logfire.info(f"Found file '{file}' in directory '{base_dir}'.")
            #print(f"Found file '{file}' in directory '{base_dir}'.")
        return all_texts


def main(base_dir: str, target_dir: str):

    subdirs = [
            d for d in os.listdir(base_dir)
            if os.path.isdir(os.path.join(base_dir, d))
        ]
    print(subdirs)
    if not subdirs:
        if target_dir:
            source_type = target_dir
        else:
            base_name = os.path.basename(os.path.normpath(base_dir)).lower()
            source_type = (
                "true" if "true" in base_name
                else "noisy" if "noisy" in base_name
                else "general"
            )
        logfire.info(f"No sub-folders found — processing '{base_dir}' as '{source_type}'.")
        texts = process_directory(base_dir, source_type)
    else:
        for subdir in subdirs:
            source_type = (
                "true" if "true" in subdir.lower()
                else "noisy" if "noisy" in subdir.lower()
                else subdir
            )
            texts =  process_directory(os.path.join(base_dir, subdir), source_type)

    print(texts)
    print("Document processing completed.")


if __name__ == "__main__":
    target_dir = "data"

    if not os.path.exists(target_dir):
        print(f"Error: path '{target_dir}' does not exist.")
        sys.exit(1)
    main(target_dir, None)
