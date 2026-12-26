"""Document processing: PDF/OCR, text files, image VL, user content."""

import os
import logging
import mimetypes
import base64
import shutil
import subprocess
import tempfile
from typing import List, Dict, Any

from src.constants import PDF_INLINE_MAX_CHARS
from src.documents.text_extract import pdf_page_text
from src.models.llm_core import llm_call
from src.models.text_helpers import strip_think

logger = logging.getLogger(__name__)

MAX_INLINE_ATTACHMENT_CHARS = 24000
MIN_INLINE_ATTACHMENT_SLICE = 500


def _is_text_file(path: str) -> bool:
    return os.path.splitext(path.lower())[1] in {
        ".bash", ".c", ".cpp", ".css", ".csv", ".go", ".h", ".htm",
        ".html", ".java", ".js", ".json", ".jsx", ".log", ".md",
        ".markdown", ".nix", ".php", ".py", ".rb", ".rs", ".sh",
        ".sql", ".ts", ".tsx", ".txt", ".xml", ".yaml", ".yml",
    }


def _process_text_file(path: str) -> str:
    """Text file with formatting and metadata."""
    language_map = {
        ".py": "python", ".js": "javascript", ".html": "html", ".css": "css",
        ".json": "json", ".md": "markdown", ".txt": "text", ".csv": "csv",
        ".log": "log", ".sh": "bash", ".bash": "bash", ".nix": "nix",
        ".yml": "yaml", ".yaml": "yaml",
        ".xml": "xml", ".sql": "sql", ".cpp": "cpp", ".c": "c",
        ".java": "java", ".go": "go", ".rs": "rust", ".php": "php",
        ".rb": "ruby", ".ts": "typescript", ".jsx": "javascript", ".tsx": "typescript",
    }

    filename = os.path.basename(path)
    _, ext = os.path.splitext(path.lower())
    language = language_map.get(ext, "text")
    max_len = 30000 if ext != ".log" else 10000

    try:
        from src.documents.text_extract import read_text_file
        content = read_text_file(path)
    except Exception:
        try:
            with open(path, "rb") as f:
                raw_data = f.read()
            try:
                content = raw_data.decode("utf-8")
            except UnicodeDecodeError:
                from charset_normalizer import detect
                encoding = (detect(raw_data) or {}).get("encoding") or "utf-8"
                content = raw_data.decode(encoding, errors="replace")
        except Exception as e:
            logger.error(f"Failed to read file {path}: {e}")
            return "\n\n[Failed to read attached file]"

    try:
        file_size = os.path.getsize(path)
        size_str = f"{file_size:,}"
    except OSError:
        size_str = "unknown"

    lines = content.split("\n")
    line_count = len(lines)
    content_length = len(content)
    truncated = False

    if content_length > max_len:
        truncation_point = max_len
        search_range = min(100, content_length - max_len)
        for i in range(search_range):
            if truncation_point + i >= content_length:
                break
            if content[truncation_point + i] == "\n":
                truncation_point += i
                truncated = True
                break
        else:
            for i in range(min(100, truncation_point)):
                if content[truncation_point - i] == "\n":
                    truncation_point -= i
                    truncated = True
                    break
        content = content[:truncation_point]
        truncated = True

    header = f"\n=== File: {filename} ===\n"
    header += f"[Type: {language}, Lines: {line_count}, Size: {size_str} bytes]"

    code_extensions = {
        ".py", ".js", ".html", ".css", ".json", ".md", ".sh", ".bash", ".nix",
        ".yml", ".yaml", ".xml", ".sql", ".cpp", ".c", ".java", ".go", ".rs", ".php", ".rb",
        ".ts", ".jsx", ".tsx",
    }
    if ext in code_extensions:
        code_block = f"```{language}\n{content}"
        if truncated:
            code_block += "\n[Truncated]"
        code_block += "\n```"
        return header + "\n\n" + code_block
    else:
        result = header + "\n\n" + content
        if truncated:
            result += "\n[Truncated]"
        return result


_PNG_MODES = frozenset({"1", "L", "LA", "I", "I;16", "P", "RGB", "RGBA"})


def _process_pdf(
    path: str,
    owner: str | None = None,
    *,
    analyze_embedded_images: bool = True,
) -> str:
    """PDF text via pypdf; VL model for image-heavy pages."""
    try:
        from pypdf import PdfReader
        pdf_text = ""
        unread_images = 0
        reader = PdfReader(path)

        for page_num, page in enumerate(reader.pages):
            if len(pdf_text) > PDF_INLINE_MAX_CHARS:
                break
            page_text = pdf_page_text(page)
            if page_text is None:
                pdf_text += f"\n\n[Page {page_num + 1} could not be read]"
            page_text = (page_text or "").strip()
            if page_text:
                pdf_text += f"\n\n[Page {page_num + 1} text]:\n{page_text}"

            images = []
            if analyze_embedded_images and len(page_text) < 50:
                try:
                    images = list(page.images)[:3]
                except Exception as e:
                    logger.warning("PDF page %s: images not read: %s", page_num + 1, e)
            if images:
                for img_index, img in enumerate(images):
                    try:
                        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                            temp_img_path = tmp.name
                        try:
                            image = img.image
                            if image.mode not in _PNG_MODES:
                                image = image.convert("RGB")
                            image.save(temp_img_path, "PNG")
                            ocr_text = analyze_image_with_vl(temp_img_path, owner=owner)
                            if ocr_text and "unavailable" not in ocr_text.lower():
                                pdf_text += f"\n\n[Page {page_num + 1} image {img_index + 1} text]: {ocr_text}"
                            else:
                                unread_images += 1
                        finally:
                            try:
                                os.unlink(temp_img_path)
                            except OSError:
                                pass
                    except Exception as e:
                        logger.warning(f"Failed to analyze image in PDF: {e}")
                        unread_images += 1
                        continue

        unread = (f"\n[{unread_images} page image(s) could not be read (image model unavailable or failed); "
                  "their text is unknown, not absent]") if unread_images else ""
        if pdf_text:
            if len(pdf_text) > PDF_INLINE_MAX_CHARS:
                pdf_text = pdf_text[:PDF_INLINE_MAX_CHARS] + "\n[PDF content truncated]"
            return f"\n\n[PDF content]:{pdf_text}{unread}"
        elif unread_images:
            return f"\n\n[PDF has no text layer]{unread}"
        else:
            return "\n\n[PDF processed but no readable content found]"

    except Exception as e:
        return f"\n\n[PDF processing failed: {str(e)}]"


def _pdf_cut_marker(doc_id: str) -> str:
    """Inline cut names where the agent reads the rest (was: the user-only viewer)."""
    return (f"\n[…cut for inline context; full text: manage_documents action=read "
            f"document_id={doc_id}]")


def _truncate_inline(text: str, limit: int = 15000) -> tuple[str, str]:
    """Cap inline doc text to protect model context."""
    text = (text or "").strip()
    if len(text) > limit:
        return text[:limit], "\n[…truncated for inline context.]"
    return text, ""


def _fit_inline_attachment_text(
    text: str,
    remaining: int,
    display_name: str,
) -> tuple[str, int]:
    """Fit attachment texts into shared inline budget; cut point marked."""
    text = text or ""
    if len(text) <= remaining:
        return text, remaining - len(text)

    name = os.path.basename(display_name or "attachment")
    if remaining < MIN_INLINE_ATTACHMENT_SLICE:
        return (
            f"\n\n[Attachment omitted from inline context: {name}. "
            f"The {MAX_INLINE_ATTACHMENT_CHARS:,}-character shared inline "
            "attachment budget was already used by earlier attachments. Ask "
            "to inspect this file specifically if more detail is needed.]",
            0,
        )
    marker = (
        f"\n\n[Attachment content truncated: {name}. "
        f"Only {remaining:,} characters of this attachment fit within "
        f"the {MAX_INLINE_ATTACHMENT_CHARS:,}-character shared inline "
        "attachment budget. Ask to inspect this file specifically if more "
        "detail is needed.]"
    )
    return text[:remaining] + marker, 0


def _process_office_document(
    path: str,
    display_name: str,
    session_id: str | None = None,
    auto_opened_docs: list[Dict[str, Any]] | None = None,
    owner: str | None = None,
) -> str:
    """Office/EPUB to Markdown via optional markitdown; full text saved as Document."""
    from src.documents.markitdown_runtime import is_markitdown_format, convert_to_markdown, load_markitdown

    if not is_markitdown_format(path):
        return "\n\n[Attached document file]"

    markdown = convert_to_markdown(path)
    if markdown and markdown.strip():
        title = os.path.splitext(os.path.basename(path))[0]
        body, marker = _truncate_inline(markdown)

        doc_id = None
        if session_id:
            try:
                from src.documents.office_doc import create_office_document
                is_docx = str(path).lower().endswith(".docx")
                stored_body = markdown
                if is_docx:
                    stored_body = (
                        f'<!-- docx_source upload_id="{os.path.basename(path)}" -->\n'
                        f'{markdown}'
                    )
                doc_id = create_office_document(
                    session_id=session_id,
                    upload_id=os.path.basename(path),
                    title=title,
                    body_text=stored_body,
                    language="docx" if is_docx else "markdown",
                )
                if doc_id and auto_opened_docs is not None:
                    from core.database import SessionLocal, Document
                    with SessionLocal() as _db:
                        _d = _db.query(Document).filter(Document.id == doc_id).first()
                        if _d:
                            auto_opened_docs.append({
                                "doc_id": _d.id,
                                "title": _d.title,
                                "language": _d.language,
                                "content": _d.current_content,
                                "version": _d.version_count,
                            })
            except Exception as e:
                logger.warning("Office auto-doc creation failed for %s: %s", path, e)

        if doc_id and marker:
            marker = (
                f"\n[…truncated for inline context — full {len(markdown):,} chars "
                f"saved as document `{doc_id}`. Use `manage_documents` with "
                f"action=read, document_id={doc_id}, offset=<N> to page through.]"
            )

        return f"\n\n[Document content — {title}]:\n{body}{marker}"

    try:
        load_markitdown()
        return f"\n\n[Attached document: {display_name} — no extractable text found.]"
    except RuntimeError as exc:
        return f"\n\n[Attached document: {display_name} — {exc}]"


def _process_legacy_word_document(path: str, display_name: str) -> str:
    """Text from legacy binary Word ``.doc``."""
    commands: list[tuple[str, list[str]]] = []
    if shutil.which("antiword"):
        commands.append(("antiword", ["antiword", path]))
    if shutil.which("catdoc"):
        commands.append(("catdoc", ["catdoc", path]))
    if shutil.which("strings"):
        commands.extend((
            ("strings", ["strings", "-n", "4", path]),
            ("strings (UTF-16LE)", ["strings", "-e", "l", "-n", "4", path]),
        ))

    collected: list[str] = []
    seen: set[str] = set()
    used: list[str] = []
    for label, command in commands:
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            logger.warning("Legacy Word extraction via %s failed for %s: %s", label, path, exc)
            continue
        text = (result.stdout or "").strip()
        if not text:
            continue
        used.append(label)
        for line in text.splitlines():
            line = line.strip()
            if line and line not in seen:
                seen.add(line)
                collected.append(line)
        if label in {"antiword", "catdoc"} and collected:
            break

    title = os.path.splitext(os.path.basename(display_name or path))[0]
    body, marker = _truncate_inline("\n".join(collected))
    if body:
        method = used[0] if used else "best-effort extraction"
        return (
            f"\n\n[Legacy Word content — {title}; formatting omitted; "
            f"extracted with {method}]:\n{body}{marker}"
        )
    return (
        f"\n\n[Attached legacy Word document: {display_name} — no readable text "
        "could be extracted. Install antiword or LibreOffice for fuller support.]"
    )


def extract_local_document(
    path: str,
    *,
    display_name: str | None = None,
    owner: str | None = None,
    analyze_embedded_images: bool = False,
) -> str:
    """Local document to bounded model-readable text; side-effect free."""

    name = display_name or os.path.basename(path)
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    if path.lower().endswith(".doc") or name.lower().endswith(".doc"):
        return _process_legacy_word_document(path, name)
    if mime == "application/pdf" or path.lower().endswith(".pdf"):
        return _process_pdf(
            path,
            owner=owner,
            analyze_embedded_images=analyze_embedded_images,
        )
    if mime.startswith("text/") or _is_text_file(path):
        return _process_text_file(path)
    return _process_office_document(path, name, owner=owner)


_PDF_CONTENT_MARKER = "\n\n[PDF content]:"


def strip_pdf_content_marker(text: str) -> str:
    """Drop leading ``[PDF content]:`` wrapper (removeprefix, not lstrip)."""
    return (text or "").removeprefix(_PDF_CONTENT_MARKER).strip()


def _load_vl_settings() -> dict:
    try:
        from src.settings.store import load_settings
        return load_settings()
    except Exception:
        return {}


def _resolve_vl_model(configured: str, owner: str | None = None) -> tuple:
    """Vision model as (url, model_id, headers)."""
    from src.models.resolve import resolve_model
    from src.models.endpoints import resolve_role_route

    routed = resolve_role_route("vision", owner=owner)
    if routed and (not configured or routed[1] == configured):
        return routed
    if configured:
        return resolve_model(configured, owner=owner)

    candidates = [
        "gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini",
        "claude-sonnet-4-5-20250929", "claude-opus-4-20250514",
        "gemini-2.0-flash", "gemini-2.5-pro",
        "llava", "pixtral", "qwen2-vl",
    ]
    for candidate in candidates:
        try:
            return resolve_model(candidate, owner=owner)
        except (ValueError, Exception):
            continue

    raise ValueError("No vision model available")


def analyze_image_with_vl_result(image_path: str, owner: str | None = None) -> dict:
    logger.info(f"Analyzing image with VL model: {image_path}")
    try:
        settings = _load_vl_settings()
        if not settings.get("vision_enabled", True):
            from src.constants import VISION_SETTINGS_HINT
            return {"text": f"[Vision is disabled — enable it in {VISION_SETTINGS_HINT}]", "model": ""}
        vl_model = settings.get("vision_model", "")

        try:
            url, model_id, headers = _resolve_vl_model(vl_model, owner=owner)
        except ValueError:
            from src.constants import VISION_SETTINGS_HINT
            return {"text": f"[No vision model configured — set one in {VISION_SETTINGS_HINT}]", "model": vl_model or ""}

        with open(image_path, "rb") as f:
            img_data = base64.b64encode(f.read()).decode("utf-8")

        ext = os.path.splitext(image_path)[1].lower()
        mime_map = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".gif": "gif", ".webp": "webp"}
        img_format = mime_map.get(ext, "jpeg")

        vl_messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Describe this image in detail"},
                    {"type": "image_url", "image_url": {"url": f"data:image/{img_format};base64,{img_data}"}},
                ],
            }
        ]
        try:
            from src.models.endpoints import resolve_vision_fallback_candidates
            _vl_candidates = [(url, model_id, headers)] + resolve_vision_fallback_candidates(owner=owner)
        except Exception:
            _vl_candidates = [(url, model_id, headers)]

        last_err = None
        for i, (_url, _model, _headers) in enumerate([c for c in _vl_candidates if c and c[0] and c[1]]):
            try:
                # answer only: reasoning fields and think blocks are never a caption
                description = strip_think(str(llm_call(_url, _model, vl_messages, headers=_headers, timeout=120,
                                                       reasoning_fallback=False) or ""))
                if not description:
                    raise ValueError("empty caption")
                logger.info("VL analysis complete with model %s", _model)
                return {"text": description, "model": _model}
            except Exception as e:
                last_err = e
                tag = "primary" if i == 0 else "candidate"
                logger.warning(f"[vision fallback] {tag} {_model} failed ({type(e).__name__}); trying next")
                continue
        raise last_err if last_err else RuntimeError("No vision model endpoint configured")

    except Exception as e:
        logger.error(f"VL model unavailable: {e}")
        return {"text": "[VL model unavailable - image not analyzed]", "model": ""}


def analyze_image_with_vl(image_path: str, owner: str | None = None) -> str:
    """Analyze image with admin-configured VL model."""
    return analyze_image_with_vl_result(image_path, owner=owner).get("text", "")


def build_user_content(
    text: str,
    attachment_ids: list[str] | None,
    upload_dir: str,
    upload_handler,
    session_id: str | None = None,
    auto_opened_docs: list[Dict[str, Any]] | None = None,
    owner: str | None = None,
    resolved_uploads: dict[str, Dict[str, Any]] | None = None,
) -> str | List[Dict[str, Any]]:
    """User content with attachments (text, images, audio, documents)."""
    content = [{"type": "text", "text": text}]
    inline_attachment_remaining = MAX_INLINE_ATTACHMENT_CHARS
    not_attached: list[str] = []

    for fid in attachment_ids or []:
        upload_info = (resolved_uploads or {}).get(fid)
        if upload_info is None and hasattr(upload_handler, "resolve_upload"):
            upload_info = upload_handler.resolve_upload(fid, owner=owner)
        if upload_info is None:
            logger.warning(f"Attachment {fid} not found or not authorized")
            not_attached.append(f"{fid} (not found)")
            continue

        path = upload_info.get("path")
        shown_name = os.path.basename(str(upload_info.get("name") or upload_info.get("original_name") or fid))
        if not path or not os.path.exists(path):
            logger.warning(f"Attachment {fid} path is missing")
            not_attached.append(f"{shown_name} (file missing)")
            continue
        _allowed = getattr(upload_handler, "_path_allowed", None) or getattr(upload_handler, "_inside_upload_dir", None)
        if _allowed is not None and not _allowed(path):
            logger.warning(f"Attachment {fid} path is outside upload directory: {path}")
            not_attached.append(f"{shown_name} (outside the upload folder)")
            continue
        if not hasattr(upload_handler, "_inside_upload_dir") and not upload_handler.inside_base_dir(path):
            logger.warning(f"Attachment {fid} path is outside base directory: {path}")
            not_attached.append(f"{shown_name} (outside the upload folder)")
            continue

        _, ext = os.path.splitext(path.lower())
        mime = upload_info.get("mime") or mimetypes.guess_type(path)[0] or "application/octet-stream"
        display_name = upload_info.get("name") or upload_info.get("original_name") or path

        if upload_handler.is_image_file(display_name, mime):
            try:
                with open(path, "rb") as image_file:
                    raw_image = image_file.read()
                image_format = ext[1:] or (mime.split("/", 1)[1] if mime.startswith("image/") else "png")
                from src.models.vision_images import chat_image_data_url
                content.append({
                    "type": "image_url",
                    "image_url": {"url": chat_image_data_url(raw_image, f"image/{image_format}", fid)},
                })
            except Exception as e:
                logger.error(f"Failed to encode image {fid}: {e}")
                if content and content[0]["type"] == "text":
                    content[0]["text"] += "\n\n[Image attached but could not be processed]"
                else:
                    content.insert(0, {"type": "text", "text": "[Image attached but could not be processed]"})

        elif upload_handler.is_audio_file(display_name, mime):
            try:
                with open(path, "rb") as audio_file:
                    encoded_string = base64.b64encode(audio_file.read()).decode("utf-8")
                audio_format = ext[1:] or (mime.split("/", 1)[1] if mime.startswith("audio/") else "mpeg")
                content.append({
                    "type": "audio",
                    "audio": {"url": f"data:audio/{audio_format};base64,{encoded_string}"},
                })
            except Exception as e:
                logger.error(f"Failed to encode audio {fid}: {e}")
                if content and content[0]["type"] == "text":
                    content[0]["text"] += "\n\n[Audio attached but could not be processed]"
                else:
                    content.insert(0, {"type": "text", "text": "[Audio attached but could not be processed]"})

        elif upload_handler.is_document_file(display_name, mime):
            if mime == "application/pdf":
                extracted_text = None
                if session_id:
                    try:
                        from src.documents.pdf_forms import has_form_fields, extract_fields
                        from src.documents.pdf_form_doc import (
                            save_field_schema, create_form_markdown_document, create_plain_pdf_document,
                        )
                        title = os.path.splitext(os.path.basename(display_name))[0]
                        try:
                            pdf_body_text = strip_pdf_content_marker(_process_pdf(path, owner=owner))
                        except Exception:
                            pdf_body_text = None

                        is_form = False
                        try:
                            is_form = has_form_fields(path)
                        except Exception as e:
                            logger.warning(f"PDF form detection failed for {path}: {e}")

                        _MAX_INLINE_CHARS = 15000
                        body_for_chat = (pdf_body_text or "").strip()
                        truncated_marker = ""
                        cut_inline = bool(body_for_chat and len(body_for_chat) > _MAX_INLINE_CHARS)
                        if cut_inline:
                            body_for_chat = body_for_chat[:_MAX_INLINE_CHARS]

                        if is_form:
                            fields = extract_fields(path)
                            save_field_schema(path, fields)
                            doc_id = create_form_markdown_document(
                                session_id=session_id,
                                fields=fields,
                                upload_id=os.path.basename(path),
                                title=title,
                                intro_text=pdf_body_text,
                            )
                            if doc_id and cut_inline:
                                truncated_marker = _pdf_cut_marker(doc_id)
                            if doc_id:
                                extracted_text = (
                                    f"\n\n[Form attached: {title} — {len(fields)} fields. "
                                    f"Opened in editor — edit the values there and use "
                                    f"the Export PDF button when done.]"
                                )
                                if body_for_chat:
                                    extracted_text += (
                                        f"\n\n[PDF content — {title}]:\n{body_for_chat}{truncated_marker}"
                                    )
                        else:
                            doc_id = create_plain_pdf_document(
                                session_id=session_id,
                                upload_id=os.path.basename(path),
                                title=title,
                                body_text=pdf_body_text,
                            )
                            if doc_id and cut_inline:
                                truncated_marker = _pdf_cut_marker(doc_id)
                            if doc_id:
                                extracted_text = (
                                    f"\n\n[PDF attached: {title} — opened in document viewer.]"
                                )
                                if body_for_chat:
                                    extracted_text += (
                                        f"\n\n[PDF content — {title}]:\n{body_for_chat}{truncated_marker}"
                                    )

                        if doc_id and auto_opened_docs is not None:
                            from core.database import SessionLocal, Document
                            with SessionLocal() as _db:
                                _d = _db.query(Document).filter(
                                    Document.id == doc_id
                                ).first()
                                if _d:
                                    auto_opened_docs.append({
                                        "doc_id": _d.id,
                                        "title": _d.title,
                                        "language": _d.language,
                                        "content": _d.current_content,
                                        "version": _d.version_count,
                                    })
                    except Exception as e:
                        logger.warning(f"PDF auto-doc creation failed for {path}: {e}")
                if extracted_text is None:
                    extracted_text = _process_pdf(path, owner=owner)
            elif path.lower().endswith(".doc") or display_name.lower().endswith(".doc"):
                extracted_text = _process_legacy_word_document(path, display_name)
            elif mime.startswith("text/") or _is_text_file(path):
                extracted_text = _process_text_file(path)
            else:
                extracted_text = _process_office_document(
                    path,
                    display_name,
                    session_id=session_id,
                    auto_opened_docs=auto_opened_docs,
                    owner=owner,
                )

            extracted_text, inline_attachment_remaining = _fit_inline_attachment_text(
                extracted_text,
                inline_attachment_remaining,
                display_name,
            )
            if content and content[0]["type"] == "text":
                content[0]["text"] += extracted_text
            else:
                content.insert(0, {"type": "text", "text": extracted_text.lstrip()})
        else:
            if content and content[0]["type"] == "text":
                content[0]["text"] += "\n\n[Attached non-text file]"
            else:
                content.insert(0, {"type": "text", "text": "[Attached non-text file]"})

    if not_attached:
        missing = (f"\n\n[{len(not_attached)} attachment(s) could not be attached and were not read: "
                   + "; ".join(not_attached) + "]")
        if content and content[0]["type"] == "text":
            content[0]["text"] += missing
        else:
            content.insert(0, {"type": "text", "text": missing.lstrip()})
    has_media = any(item.get("type") in ["image_url", "audio"] for item in content if isinstance(item, dict))
    if not has_media and content:
        combined_text = ""
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                combined_text += item.get("text", "")
        return combined_text.strip()

    return content
