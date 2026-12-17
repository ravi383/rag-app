from bs4 import BeautifulSoup 
import logfire

def parse_text(filename: str) -> str:
    try:
        with logfire.span("parse_text", filename=filename):
            with open(filename, "r", encoding="utf-8") as f:
                content = f.read()
            soup = BeautifulSoup(content, "html.parser")

            #Extract text from the HTML content
            text = soup.get_text()

            #Clean white space and extra lines
            lines = (line.strip() for line in text.splitlines())
            chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
            clean_text = "\n".join(chunk for chunk in chunks if chunk)
            logfire.info(f"Successfully parsed text from {filename}")
            return clean_text
    except Exception as e:
        logfire.error("Failed to parse text", filename=filename, error=str(e))
        return ""