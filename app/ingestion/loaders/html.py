from bs4 import BeautifulSoup 
import logfire

def parse_html(filename: str) -> str:
    try:
        with logfire.span("parse_html", filename=filename):
            with open(filename, "r", encoding="utf-8") as f:
                content = f.read()
            soup = BeautifulSoup(content, "html.parser")

            #Remove unwanted tags like script, style, noscript, and meta
            for script in soup(["script", "style", "noscript", "meta"]):
                script.decompose()

            #Extract text from the HTML content
            text = soup.get_text()

            #Clean white space and extra lines
            lines = (line.strip() for line in text.splitlines())
            chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
            clean_text = "\n".join(chunk for chunk in chunks if chunk)
            logfire.info(f"Successfully parsed HTML from {filename}")
            return clean_text
    except Exception as e:
        logfire.error("Failed to parse HTML", filename=filename, error=str(e))
        return ""
