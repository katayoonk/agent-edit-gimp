import argparse
import re
import textwrap
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "docs" / "gimp-api" / "website"
DEFAULT_URLS = [
    "https://developer.gimp.org/api/3.0/libgimp/class.ProcedureConfig.html",
    "https://developer.gimp.org/api/3.0/libgimp/method.Procedure.create_config.html",
    "https://developer.gimp.org/api/3.0/libgimp/method.Drawable.brightness_contrast.html",
    "https://developer.gimp.org/api/3.0/libgimp/method.Drawable.color_balance.html",
    "https://developer.gimp.org/api/3.0/libgimp/method.Drawable.curves_explicit.html",
    "https://developer.gimp.org/api/3.0/libgimp/method.Drawable.desaturate.html",
    "https://developer.gimp.org/api/3.0/libgimp/method.Drawable.edit_fill.html",
    "https://developer.gimp.org/api/3.0/libgimp/method.Drawable.hue_saturation.html",
    "https://developer.gimp.org/api/3.0/libgimp/method.Drawable.mask_bounds.html",
    "https://developer.gimp.org/api/3.0/libgimp/enum.FillType.html",
    "https://developer.gimp.org/api/3.0/libgimp/ctor.DrawableFilter.new.html",
    "https://developer.gimp.org/api/3.0/libgimp/method.Drawable.merge_filter.html",
    "https://developer.gimp.org/api/3.0/libgimp/method.Image.flip.html",
    "https://developer.gimp.org/api/3.0/libgimp/method.Image.rotate.html",
    "https://developer.gimp.org/resource/writing-a-plug-in/tutorial-gegl-ops/",
    "https://www.gegl.org/operations/gegl-gaussian-blur.html",
]


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip_depth = 0
        self.in_pre = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "nav", "footer"}:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            level = min(int(tag[1]), 6)
            self.parts.append("\n" + ("#" * level) + " ")
        elif tag in {"p", "div", "section", "article", "tr"}:
            self.parts.append("\n")
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag == "pre":
            self.in_pre = True
            self.parts.append("\n```\n")
        elif tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "nav", "footer"} and self.skip_depth:
            self.skip_depth -= 1
            return
        if self.skip_depth:
            return
        if tag == "pre":
            self.in_pre = False
            self.parts.append("\n```\n")
        elif tag in {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.skip_depth:
            return
        text = data if self.in_pre else " ".join(data.split())
        if text:
            self.parts.append(text)

    def text(self):
        return "".join(self.parts)


def clean_text(text):
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def slug_from_url(url):
    path = urlparse(url).path.strip("/")
    if not path:
        return "gimp-api-index"
    name = path.split("/")[-1] or path.split("/")[-2]
    name = name.removesuffix(".html")
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", name).strip("-").lower()


def fetch_url(url):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "AgentEdit-doc-ingester/1.0"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def html_to_markdown(url, html):
    parser = TextExtractor()
    parser.feed(html)
    body = clean_text(parser.text())
    title = body.splitlines()[0].lstrip("# ").strip() if body else slug_from_url(url)
    return textwrap.dedent(
        f"""\
        # {title}

        Source: {url}

        {body}
        """
    ).strip() + "\n"


def ingest(urls, output_dir=OUTPUT_DIR):
    output_dir.mkdir(parents=True, exist_ok=True)
    written = []

    for url in urls:
        print(f"Fetching {url}")
        html = fetch_url(url)
        markdown = html_to_markdown(url, html)
        path = output_dir / f"{slug_from_url(url)}.md"
        path.write_text(markdown, encoding="utf-8")
        written.append(path)
        print(f"Wrote {path}")

    return written


def main():
    parser = argparse.ArgumentParser(description="Fetch selected GIMP API docs for AgentEdit RAG.")
    parser.add_argument("urls", nargs="*", help="Optional extra URLs to ingest.")
    args = parser.parse_args()
    urls = args.urls or DEFAULT_URLS
    ingest(urls)


if __name__ == "__main__":
    main()
