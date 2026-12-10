"""Build a readable PDF from design_document.md using only Python's standard library."""

import re
import textwrap
import unicodedata
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "design_document.md"
OUTPUT = ROOT / "docs" / "design_document.pdf"
PAGE_LINE_COUNT = 57
PAGE_WIDTH = 612
PAGE_HEIGHT = 792


def _plain_markdown_lines(source: str) -> list[str]:
    result = []
    in_code = False
    for raw_line in source.splitlines():
        line = raw_line.rstrip()
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if re.fullmatch(r"\s*\|?[-:| ]+\|?\s*", line):
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            line = heading.group(2).strip()
            result.extend(["", line.upper(), ""])
        elif line.lstrip().startswith("|"):
            line = " | ".join(
                cell.strip() for cell in line.strip().strip("|").split("|")
            )
        elif line.startswith("- "):
            line = "* " + line[2:]
        line = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 <\2>", line)
        line = line.replace("**", "").replace("__", "").replace("`", "")
        if in_code:
            line = "    " + line
        if not line.strip():
            result.append("")
            continue

        prefix = ""
        body = line
        bullet = re.match(r"^(\s*(?:\*|\d+\.)\s+)(.*)$", line)
        if bullet:
            prefix, body = bullet.groups()
        wrapped = textwrap.wrap(
            body,
            width=100,
            initial_indent=prefix,
            subsequent_indent=" " * len(prefix) if prefix else "",
            break_long_words=False,
            break_on_hyphens=False,
        )
        result.extend(wrapped or [prefix])

    while result and not result[-1]:
        result.pop()
    return result


def _pdf_text(value: str) -> str:
    value = (
        value.replace("₹", "INR ")
        .replace("→", " -> ")
        .replace("≥", ">=")
        .replace("≤", "<=")
        .replace("–", "-")
        .replace("—", "-")
        .replace("×", "x")
        .replace("’", "'")
        .replace("“", '"')
        .replace("”", '"')
        .replace("−", "-")
    )
    return unicodedata.normalize("NFKD", value).encode(
        "ascii", "ignore"
    ).decode("ascii")


def _escape_pdf_literal(value: str) -> bytes:
    escaped = _pdf_text(value).replace("\\", "\\\\")
    escaped = escaped.replace("(", "\\(").replace(")", "\\)")
    return escaped.encode("ascii")


def _make_page_stream(lines: list[str], page_number: int, page_count: int) -> bytes:
    commands = [
        "BT",
        "/F1 9 Tf",
        "50 786 Td",
        "12 TL",
    ]
    for line in lines:
        commands.append(f"({_escape_pdf_literal(line).decode('ascii')}) Tj")
        commands.append("T*")
    commands.extend([
        "ET",
        "BT",
        "/F1 8 Tf",
        "520 34 Td",
        f"(Page {page_number} of {page_count}) Tj",
        "ET",
    ])
    return ("\n".join(commands) + "\n").encode("ascii")


def build_pdf(source: Path = SOURCE, output: Path = OUTPUT) -> Path:
    lines = _plain_markdown_lines(source.read_text(encoding="utf-8"))
    pages = [
        lines[index:index + PAGE_LINE_COUNT]
        for index in range(0, len(lines), PAGE_LINE_COUNT)
    ] or [[]]

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        (
            f"<< /Type /Pages /Kids "
            f"[{' '.join(f'{5 + index * 2} 0 R' for index in range(len(pages)))}] "
            f"/Count {len(pages)} >>"
        ).encode("ascii"),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
        b"/Encoding /WinAnsiEncoding >>",
        b"<< /Title (CS-084-PS-129 Design Document) "
        b"/Producer (CS-084-PS-129 standard-library PDF builder) >>",
    ]
    for index, page_lines in enumerate(pages, start=1):
        page_id = 5 + (index - 1) * 2
        content_id = page_id + 1
        stream = _make_page_stream(page_lines, index, len(pages))
        page_object = (
            f"<< /Type /Page /Parent 2 0 R "
            f"/MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] "
            f"/Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode("ascii")
        content_object = (
            f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"endstream"
        )
        if len(objects) + 1 != page_id:
            raise RuntimeError("Internal PDF object numbering error")
        objects.extend((page_object, content_object))

    document = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for object_number, body in enumerate(objects, start=1):
        offsets.append(len(document))
        document.extend(f"{object_number} 0 obj\n".encode("ascii"))
        document.extend(body)
        document.extend(b"\nendobj\n")

    xref_offset = len(document)
    document.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    document.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        document.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    document.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info 4 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(document)
    validate_pdf(output)
    return output


def validate_pdf(path: Path) -> None:
    content = path.read_bytes()
    if not content.startswith(b"%PDF-1.4\n") or not content.rstrip().endswith(b"%%EOF"):
        raise ValueError(f"Invalid PDF header or trailer: {path}")
    marker = re.search(rb"startxref\n(\d+)\n%%EOF", content)
    if marker is None:
        raise ValueError(f"PDF cross-reference table is missing: {path}")
    xref_offset = int(marker.group(1))
    if content[xref_offset:xref_offset + 5] != b"xref\n":
        raise ValueError(f"Invalid PDF cross-reference offset: {path}")
    if b"/Type /Page " not in content or b"CS-084-PS-129" not in content:
        raise ValueError(f"PDF does not contain expected document content: {path}")


if __name__ == "__main__":
    pdf_path = build_pdf()
    print(f"Generated and validated {pdf_path} ({pdf_path.stat().st_size} bytes)")
