import re
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = PROJECT_ROOT / "docs" / "gimp-api"
TOKEN_RE = re.compile(r"[a-zA-Z0-9_+-]+")
STOP_WORDS = {
    "a", "an", "and", "are", "as", "for", "from", "how", "in", "is", "it",
    "image", "make", "of", "on", "or", "picture", "photo", "the", "this",
    "to", "with",
}
ALIASES = {
    "black": ["grayscale", "desaturate"],
    "blur": ["blurred", "gaussian", "soften"],
    "blurred": ["blur", "gaussian", "soften"],
    "blurry": ["blur", "gaussian", "soften"],
    "delete": ["remove", "remove_selection", "selected"],
    "brighten": ["brightness", "bright"],
    "brighter": ["brightness", "bright"],
    "cooler": ["cool", "coolness", "blue", "cyan", "recolor"],
    "carpet": ["recolor", "target"],
    "change": ["recolor"],
    "color": ["recolor"],
    "green": ["recolor"],
    "red": ["recolor", "warm", "warmer"],
    "contrast": ["contrast", "brightness_contrast"],
    "darker": ["brightness", "dark"],
    "desaturate": ["grayscale", "black"],
    "grayscale": ["desaturate", "black"],
    "delete": ["remove", "remove_object", "remove_selection"],
    "erase": ["remove", "remove_object"],
    "remove": ["delete", "erase", "remove_object", "remove_selection"],
    "selected": ["remove_selection"],
    "selection": ["remove_selection"],
    "soften": ["blur", "gaussian"],
    "softer": ["blur", "gaussian", "soften"],
    "warmer": ["warm", "warmth", "red", "yellow", "recolor"],
}


def tokenize(text):
    tokens = [
        token.lower()
        for token in TOKEN_RE.findall(text)
        if token.lower() not in STOP_WORDS
    ]
    expanded = []
    for token in tokens:
        expanded.append(token)
        expanded.extend(ALIASES.get(token, []))
    return expanded


def split_chunks(text, source):
    chunks = []
    current_heading = source
    current_lines = []

    for line in text.splitlines():
        if line.startswith("#") and current_lines:
            chunks.append((current_heading, "\n".join(current_lines).strip()))
            current_lines = []
            current_heading = f"{source}: {line.lstrip('#').strip()}"
        else:
            if line.startswith("#"):
                current_heading = f"{source}: {line.lstrip('#').strip()}"
            current_lines.append(line)

    if current_lines:
        chunks.append((current_heading, "\n".join(current_lines).strip()))

    filtered = []
    for heading, body in chunks:
        non_empty_lines = [line for line in body.splitlines() if line.strip()]
        is_source_header = "Source:" in body and len(non_empty_lines) <= 4
        if not is_source_header and len(tokenize(body)) >= 8:
            filtered.append((heading, body))
    return filtered


def load_chunks(docs_dir=DOCS_DIR):
    if not docs_dir.exists():
        return []

    chunks = []
    for path in sorted(docs_dir.rglob("*.md")):
        text = path.read_text(encoding="utf-8")
        source = path.relative_to(docs_dir).as_posix()
        chunks.extend(split_chunks(text, source))
    return chunks


def score_chunk(query_tokens, heading, body):
    if not query_tokens:
        return 0

    heading_tokens = tokenize(heading)
    body_tokens = tokenize(body)
    heading_matches = sum(2 for token in query_tokens if token in heading_tokens)
    body_matches = sum(1 for token in query_tokens if token in body_tokens)
    supported_op_bonus = sum(
        4
        for token in set(query_tokens)
        if f"supported operation: `{token}`" in body.lower()
    )
    phrase_bonus = 3 if " ".join(query_tokens) in body.lower() else 0
    return heading_matches + body_matches + supported_op_bonus + phrase_bonus


def retrieve_gimp_api_context(query, top_k=3, docs_dir=DOCS_DIR):
    query_tokens = tokenize(query)
    scored = []

    for heading, body in load_chunks(docs_dir):
        score = score_chunk(query_tokens, heading, body)
        if score > 0:
            scored.append((score, heading, body))

    scored.sort(key=lambda item: item[0], reverse=True)
    selected = scored[:top_k]

    if not selected:
        return "No matching GIMP API notes found. Use only currently supported operations."

    parts = []
    for score, heading, body in selected:
        parts.append(f"Source: {heading}\nScore: {score}\n{body}")
    return "\n\n---\n\n".join(parts)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    query = " ".join(sys.argv[1:]).strip()
    if not query:
        raise SystemExit("Usage: python agent/rag.py <query>")
    print(retrieve_gimp_api_context(query))
