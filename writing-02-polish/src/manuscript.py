"""按原始字节区间回写 Markdown、LaTeX、纯文本与 DOCX。"""
from base64 import b64decode
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
from xml.parsers import expat
from xml.sax.saxutils import escape
from zipfile import ZipFile

SUPPORTED = {".txt", ".md", ".tex", ".docx"}
WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
BODY_XML = "word/document.xml"
DOCX_FIXTURE_SUFFIX = ".docx.base64.txt"


def manuscript_path(root, name):
    path = root / name
    if path.suffix.lower() == ".docx" and not path.exists():
        fixture = path.with_name(path.name + ".base64.txt")
        if fixture.is_file():
            path = fixture
    return path


@dataclass(frozen=True)
class Block:
    start: int
    end: int
    text: str
    editable: bool
    reason: str = ""


def text_blocks(data, suffix):
    text = data.decode("utf-8")
    start = 0
    stopped = False
    fence = None
    environments = []
    math_block = False
    offset = 0
    active = []
    blocks = []

    def flush():
        if active:
            paragraph = "".join(active)
            blocks.append(Block(start, start + len(paragraph.encode()), paragraph, True))
            active.clear()

    for number, line in enumerate(text.splitlines(keepends=True), 1):
        clean = line.lstrip("\ufeff \t")
        delimiter = re.match(r"(\x60{3,}|~{3,})", clean) if suffix == ".md" else None
        if number == 1 and clean.strip() == "---" and suffix == ".md":
            fence = "---"
        elif fence == "---" and clean.strip() in {"---", "..."}:
            delimiter = True
            fence = None
        elif delimiter and fence and delimiter[1].startswith(fence) and not clean[len(delimiter[1]):].strip():
            fence = None
        elif delimiter and fence is None:
            fence = delimiter[1]
        if re.match(r"(?:#{1,6}\s*)?(?:references|bibliography|参考文献|参考資料)\s*[:：]?\s*$",
                    clean, re.I) or clean.startswith((r"\bibliography", r"\printbibliography")):
            stopped = True
        if suffix == ".tex":
            environments.extend(re.findall(r"\\begin\{(?!document\})([^{}]+)\}", clean))
        opens_math = (suffix == ".md" and clean.startswith("$$")) or clean.strip() == r"\["
        closes_math = clean.strip() == r"\]" or (suffix == ".md" and clean.rstrip().endswith("$$"))
        protected = stopped or fence or delimiter or environments or math_block or opens_math or closes_math
        if opens_math or closes_math:
            if clean.strip() in {"$$", r"\[", r"\]"}:
                math_block = not math_block
            elif opens_math and not closes_math:
                math_block = True
            elif closes_math:
                math_block = False
        if suffix == ".md":
            protected = protected or bool(re.match(
                r"(?:#{1,6}\s|[>|]|[-+*]\s|\d+[.)]\s|<| {4}|\[[^]]+\]:|[-=]{3,}\s*$)",
                line.lstrip("\ufeff"))) or clean.startswith(("$$", "|"))
        elif suffix == ".tex":
            protected = protected or bool(re.match(r"\\|%|\$|&", clean)) or "%" in clean
        if protected or not clean.strip():
            flush()
        else:
            if not active:
                start = offset
                if line.startswith("\ufeff"):
                    start += 3
                    line = line[1:]
            active.append(line)
        if suffix == ".tex":
            for name in re.findall(r"\\end\{(?!document\})([^{}]+)\}", clean):
                if environments and environments[-1] == name:
                    environments.pop()
        offset += len(line.encode()) + (3 if number == 1 and text[0] == "\ufeff" and not protected and clean.strip() else 0)
    flush()
    return blocks


def docx_blocks(data):
    parser = expat.ParserCreate(namespace_separator=" ")
    stack, blocks = [], []
    paragraph = None

    def tag(name):
        return name.removeprefix(WORD + " ") if name.startswith(WORD + " ") else "?"

    def begin(name, attributes):
        nonlocal paragraph
        name = tag(name)
        stack.append(name)
        if name == "p" and stack == ["document", "body", "p"]:
            paragraph = {"texts": [], "run": 0, "safe": True, "structural": False}
        if paragraph is None:
            return
        if stack[3:] == ["r"]:
            paragraph["run"] += 1
        if name == "pStyle":
            style = attributes.get(WORD + " val", "").casefold()
            if style.startswith(("heading", "title", "bibliography", "caption")):
                paragraph["safe"] = False
                paragraph["structural"] = True
        if name in {"t", "tab", "br", "instrText", "delText", "fldChar"}:
            paragraph["safe"] &= stack[3:] == ["r", "t"]
        if stack[3:] == ["r", "t"]:
            paragraph["texts"].append([data.index(b">", parser.CurrentByteIndex) + 1, None, []])

    def content(text):
        if paragraph and stack[3:] == ["r", "t"]:
            paragraph["texts"][-1][2].append(text)

    def end(name):
        nonlocal paragraph
        if paragraph and stack[3:] == ["r", "t"]:
            paragraph["texts"][-1][1] = parser.CurrentByteIndex
        if paragraph and stack == ["document", "body", "p"]:
            nodes = paragraph["texts"]
            safe = paragraph["safe"] and paragraph["run"] == len(nodes) == 1
            if nodes:
                first, last = nodes[0][0], nodes[-1][1]
                value = "".join("".join(node[2]) for node in nodes)
                if value.strip():
                    blocks.append(Block(first, last, value, safe and first <= last,
                                        "" if paragraph["structural"] else "DOCX 多格式运行、字段或复杂段落"))
            paragraph = None
        stack.pop()

    def reject_doctype(*args):
        raise ValueError("DOCX XML 包含不支持的 DTD")

    data.decode("utf-8")
    parser.StartElementHandler = begin
    parser.EndElementHandler = end
    parser.CharacterDataHandler = content
    parser.StartDoctypeDeclHandler = reject_doctype
    parser.Parse(data, True)
    return blocks


class Manuscript:
    def __init__(self, path):
        self.path = Path(path)
        encoded_docx = self.path.name.lower().endswith(DOCX_FIXTURE_SUFFIX)
        self.suffix = ".docx" if encoded_docx else self.path.suffix.lower()
        self.raw = self.path.read_bytes()
        if encoded_docx:
            self.raw = b64decode(b"".join(self.raw.split()), validate=True)
        self.docx = self.suffix == ".docx"
        if self.docx:
            with ZipFile(BytesIO(self.raw)) as archive:
                self.body = archive.read(BODY_XML)
            self.blocks = docx_blocks(self.body)
        else:
            self.body = self.raw
            self.blocks = text_blocks(self.body, self.suffix)

    def render(self, replacements):
        if not replacements:
            return self.raw
        chunks, cursor = [], 0
        for block, revised in replacements:
            chunks.extend((self.body[cursor:block.start],
                           (escape(revised) if self.docx else revised).encode("utf-8")))
            cursor = block.end
        chunks.append(self.body[cursor:])
        body = b"".join(chunks)
        if not self.docx:
            return body
        docx_blocks(body)
        output = BytesIO()
        with ZipFile(BytesIO(self.raw)) as source, ZipFile(output, "w") as target:
            target.comment = source.comment
            for info in source.infolist():
                target.writestr(info, body if info.filename == BODY_XML else source.read(info))
        return output.getvalue()

    def read_rendered_body(self, raw):
        if not self.docx:
            return raw
        with ZipFile(BytesIO(raw)) as archive:
            return archive.read(BODY_XML)
