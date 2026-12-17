import logfire
from unstructured.partition.auto import partition

def parse_office(file_path: str) -> str:
    try:
        with logfire.span("parse_office", filename=file_path):
            elements = partition(file_path)
            text = "\n".join([str(el) for el in elements])

            if not text.strip():
                logfire.warning(f"No text extracted from {file_path}. File may be empty or unsupported format.")
            else:
                logfire.info(f"Extracted {len(text)} characters from {file_path}.")

            return text
    except Exception as e:
        logfire.error("Failed to parse office document", filename=file_path, error=str(e))
        return ""
