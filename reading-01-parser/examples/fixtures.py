"""用标准库生成小型异常夹具；真实论文由 fetch_sample.py 单独取得。"""

from pathlib import Path


def write_pdf(path, contents):
    pages = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(contents)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Count {len(contents)} /Kids [{pages}] >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, stream in enumerate(contents):
        objects.extend([
            (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
             f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>").encode(),
            f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
        ])
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    start = len(data)
    data.extend(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
    path.write_bytes(data)


def make_fixtures(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    image = (b"q 24 0 0 24 80 700 cm BI /W 1 /H 1 /CS /RGB /BPC 8 ID "
             b"\xff\xff\xff EI Q")
    text = b"BT /F1 14 Tf 70 710 Td (A visible text layer for the mixed document.) Tj ET"
    write_pdf(folder / "blank_notext.pdf", [image])
    write_pdf(folder / "mixed_pages.pdf", [text, image])
    (folder / "malformed_trunc.pdf").write_bytes(b"%PDF-1.4\n1 0 obj << /Type /Catalog >>")
    (folder / "encrypted_synth.pdf").write_bytes(
        b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog /Pages 3 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Filter /Standard /V 2 /R 3 /O <00> /U <00> /P -4 >>\nendobj\n"
        b"trailer\n<< /Root 1 0 R /Encrypt 2 0 R /Size 4 >>\n%%EOF\n")
