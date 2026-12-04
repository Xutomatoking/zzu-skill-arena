"""通过运行镜像中的 LibreOffice 生成独立预览。"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def _text_preview(document, output):
    """无 LibreOffice 时用 python-docx + Pillow 渲染文本预览图（明确标注非排版还原）。"""
    from docx import Document as _Docx
    from PIL import Image, ImageDraw

    doc = _Docx(str(document))
    lines = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
    if not lines:
        return None, "DOCX 无文本，无法生成预览"
    width, height, margin, lead = 1240, 1754, 70, 34
    per_page = (height - 2 * margin) // lead
    pages = [lines[i:i + per_page] for i in range(0, len(lines), per_page)] or [lines]
    target = output / "previews" / document.relative_to(output / "manuscripts").parent
    target.mkdir(parents=True, exist_ok=True)
    for index, page_lines in enumerate(pages, 1):
        image = Image.new("RGB", (width, height), "white")
        draw = ImageDraw.Draw(image)
        y = margin
        for text in page_lines:
            draw.text((margin, y), text[:60], fill="black")
            y += lead
        draw.text((margin, height - 40), "text preview, not a layout-faithful render", fill="gray")
        image.save(target / f"page-{index}.png")
    return (target / "page-1.png").relative_to(output).as_posix(), None


def render_preview(document, output, work):
    configured = os.environ.get("ACADEMIC_POLISHER_SOFFICE")
    renderer = configured or shutil.which("soffice") or shutil.which("libreoffice")
    if not renderer:
        try:
            return _text_preview(document, output)
        except Exception as exc:  # 兜底失败才如实报缺预览
            return None, f"DOCX 已写出，缺少 LibreOffice 且文本预览生成失败：{exc}"
    target = output / "previews" / document.relative_to(output / "manuscripts").parent
    pdf = target / document.with_suffix(".pdf").name
    try:
        target.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work.resolve()) as temp:
            root = Path(temp)
            subprocess.run([renderer, "-env:UserInstallation=" + (root / "profile").as_uri(),
                            "--headless", "--convert-to", "pdf", "--outdir", str(root),
                            str(document.resolve())],
                           check=True, capture_output=True, timeout=60)
            preview = root / pdf.name
            if preview.read_bytes()[:5] != b"%PDF-":
                raise ValueError("渲染器未生成有效 PDF")
            shutil.copyfile(preview, pdf)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return None, f"DOCX 预览失败：{exc}"
    return pdf.relative_to(output).as_posix(), None
