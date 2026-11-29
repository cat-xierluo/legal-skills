"""提取 Markdown 中的完整内联 SVG，保留原始 XML。"""

from html.parser import HTMLParser
from itertools import accumulate
from pathlib import Path


class InlineSvgParser(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=False)
        self.text = text
        self.line_starts = list(accumulate((len(line) + 1 for line in text.split("\n")), initial=0))
        self.figures = []
        self.depth = 0
        self.start = 0

    def absolute_index(self):
        line, column = self.getpos()
        return self.line_starts[line - 1] + column

    def handle_starttag(self, tag, attrs):
        if tag == "svg":
            if self.depth == 0:
                self.start = self.absolute_index()
            self.depth += 1

    def handle_startendtag(self, tag, attrs):
        if tag == "svg" and self.depth == 0:
            self.figures.append(self.get_starttag_text())

    def handle_endtag(self, tag):
        if tag == "svg" and self.depth:
            self.depth -= 1
            if self.depth == 0:
                end = self.text.index(">", self.absolute_index()) + 1
                self.figures.append(self.text[self.start:end])


def figures_of(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".svg":
        return [text]
    parser = InlineSvgParser(text)
    parser.feed(text)
    parser.close()
    return parser.figures
