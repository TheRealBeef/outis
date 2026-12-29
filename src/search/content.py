"""Webpage fetch with caching, PDF extraction, summary helpers."""

import copy
import io
import json
import os
import re
import logging
from datetime import datetime, timedelta
from typing import List
from urllib.parse import urljoin, urlsplit, quote

import httpx
from bs4 import BeautifulSoup

from core import private_chats
from src.constants import WEB_FETCH_SOFT_MAX_BYTES, WEB_FETCH_HARD_MAX_BYTES, WEB_FETCH_USER_AGENT
from src.trust import outbound_fetch as _outbound_fetch

from .analytics import RateLimitError, error_logger
from .cache import (
    CONTENT_CACHE_DIR,
    content_cache_index,
    generate_cache_key,
    cleanup_cache,
)

logger = logging.getLogger(__name__)

def _resolve_hostname_ips(hostname):
    return _outbound_fetch._resolve_hostname_ips(hostname)


def _public_http_url(url):
    return _outbound_fetch._public_http_url(url, resolver=_resolve_hostname_ips)


def _resolve_public_ips(url):
    return _outbound_fetch._resolve_public_ips(url, resolver=_resolve_hostname_ips)


_PinnedBackend = _outbound_fetch._PinnedBackend
_PinnedTransport = _outbound_fetch._PinnedTransport
BodyTooLargeError = _outbound_fetch.BodyTooLargeError
_CappedFetch = _outbound_fetch._CappedFetch


def _get_public_url(url, headers, timeout, max_redirects=5, max_bytes=None):
    return _outbound_fetch._get_public_url(
        url,
        headers=headers,
        timeout=timeout,
        max_redirects=max_redirects,
        max_bytes=max_bytes,
        resolve_public_ips=_resolve_public_ips,
        transport_factory=_PinnedTransport,
    )


_PDF_UNSET = object()
pdf_extract_text = _PDF_UNSET  # type: ignore
PdfReader = _PDF_UNSET  # type: ignore


def _load_pdf_libs() -> None:
    global pdf_extract_text, PdfReader
    if pdf_extract_text is _PDF_UNSET:
        try:
            from pdfminer.high_level import extract_text as _extract
            pdf_extract_text = _extract
        except ImportError:
            pdf_extract_text = None  # type: ignore
    if PdfReader is _PDF_UNSET:
        try:
            from pypdf import PdfReader as _Reader
            PdfReader = _Reader
        except ImportError:
            PdfReader = None  # type: ignore


def _extract_pdf_text(pdf_bytes: bytes, url: str = "") -> str:
    """Extract PDF text via available permissive deps."""
    _load_pdf_libs()
    if PdfReader is not None:
        try:
            reader = PdfReader(io.BytesIO(pdf_bytes))
            pages: List[str] = []
            for idx, page in enumerate(reader.pages):
                try:
                    try:
                        page_text = page.extract_text(extraction_mode="layout") or ""
                    except TypeError:
                        page_text = page.extract_text() or ""
                except Exception as e:
                    logger.warning(f"pypdf extraction failed for {url} page {idx + 1}: {e}")
                    page_text = ""
                if page_text.strip():
                    pages.append(f"[Page {idx + 1}]\n{page_text.strip()}")
            if pages:
                return "\n\n".join(pages)
        except Exception as e:
            logger.warning(f"pypdf extraction failed for {url}: {e}")

    if pdf_extract_text is not None:
        try:
            text = pdf_extract_text(io.BytesIO(pdf_bytes)) or ""
            if text.strip():
                return text
        except Exception as e:
            logger.warning(f"pdfminer extraction failed for {url}: {e}")

    if PdfReader is None and pdf_extract_text is None:
        logger.error("No PDF text extractor installed; install pdfminer.six or pypdf.")
    return ""


# ── HTML extraction ───────────────────────────────────────────────────────
def _extract_meta(soup: BeautifulSoup) -> dict:
    """Meta description and keywords, if present."""
    description = ""
    keywords = ""
    desc_tag = soup.find("meta", attrs={"name": re.compile("description", re.I)})
    if desc_tag and desc_tag.get("content"):
        description = desc_tag["content"].strip()
    kw_tag = soup.find("meta", attrs={"name": re.compile("keywords", re.I)})
    if kw_tag and kw_tag.get("content"):
        keywords = kw_tag["content"].strip()
    return {"description": description, "keywords": keywords}


def _extract_og_image(soup: BeautifulSoup) -> str:
    """Best representative image URL from meta tags; absolute http(s) only."""
    candidates = []
    for prop in ("og:image", "og:image:url", "og:image:secure_url"):
        tag = soup.find("meta", attrs={"property": prop})
        if tag and tag.get("content", "").strip():
            candidates.append(tag["content"].strip())
    tag = soup.find("meta", attrs={"name": "twitter:image"})
    if tag and tag.get("content", "").strip():
        candidates.append(tag["content"].strip())
    tag = soup.find("meta", attrs={"name": "thumbnail"})
    if tag and tag.get("content", "").strip():
        candidates.append(tag["content"].strip())
    for url in candidates:
        if url.startswith(("https://", "http://")) and not url.endswith((".svg", ".ico")):
            return url
    return ""


def _linked_text(area, base_url: str) -> str:
    """Keep anchor destinations and block order; no link fetches."""
    area = copy.copy(area)
    for anchor in area.find_all('a', href=True):
        label = ' '.join(anchor.get_text(' ', strip=True).split())
        href = str(anchor.get('href') or '').strip()
        if not label or not href or href.startswith('#'):
            continue
        target = urljoin(base_url, href)
        try:
            parsed = urlsplit(target)
            if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
                continue
        except ValueError:
            continue
        label = re.sub(r'([\\\[\]])', r'\\\1', label)
        target = quote(target, safe=":/?#[]@!$&'()*+,;=%~_-.")
        anchor.replace_with(f'[{label}](<{target}>)')
    for block in area.find_all(['p', 'li', 'tr', 'h1', 'h2', 'h3', 'h4', 'article', 'br']):
        block.insert_before('\n')
        block.insert_after('\n')
    return '\n'.join(' '.join(line.split()) for line in area.get_text(' ', strip=False).splitlines() if line.strip())


def _page_entries(areas, base_url: str) -> list[dict]:
    """Repeated listing structures, DOM order (not popularity)."""
    entries = []
    seen = set()
    for area in areas:
        nodes = ([area] if area.name == 'article' else []) + area.find_all(['li', 'article', 'tr'])
        for node in nodes:
            anchor = None
            if node.name == 'tr':
                cells = node.find_all(['td', 'th'], recursive=False)
                if cells and re.fullmatch(r'\d+[.)]?', cells[0].get_text(strip=True)):
                    anchor = next((a for a in node.find_all('a', href=True)
                                   if a.get_text(strip=True)), None)
            elif node.name == 'article':
                heading = node.find(['h1', 'h2', 'h3', 'h4'])
                anchor = heading.find('a', href=True) if heading else None
            elif node.parent and node.parent.name == 'ol':
                anchor = node.find('a', href=True)
            if not anchor:
                continue
            title = ' '.join(anchor.get_text(' ', strip=True).split())
            href = str(anchor.get('href') or '').strip()
            if not title or not href or href.startswith('#'):
                continue
            url = urljoin(base_url, href)
            try:
                parsed = urlsplit(url)
                if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
                    continue
            except ValueError:
                continue
            if (title, url) not in seen:
                seen.add((title, url))
                entries.append({'title': title, 'url': url})
            if len(entries) == 100:
                return entries
    return entries if len(entries) >= 2 else []


def _extract_lists(soup: BeautifulSoup) -> List[List[str]]:
    """One list per <ul>/<ol>."""
    all_lists = []
    for lst in soup.find_all(["ul", "ol"]):
        items = [li.get_text(separator=" ", strip=True) for li in lst.find_all("li")]
        if items:
            all_lists.append(items)
    return all_lists


def _extract_tables(soup: BeautifulSoup) -> List[List[List[str]]]:
    """Tables as rows of cell texts."""
    tables_data = []
    for table in soup.find_all("table"):
        rows = []
        for tr in table.find_all("tr"):
            cells = [td.get_text(separator=" ", strip=True) for td in tr.find_all(["td", "th"])]
            if cells:
                rows.append(cells)
        if rows:
            tables_data.append(rows)
    return tables_data


def _extract_code_blocks(soup: BeautifulSoup) -> List[str]:
    """Text of <pre> / <code> blocks."""
    blocks = []
    for tag in soup.find_all(["pre", "code"]):
        txt = tag.get_text(separator=" ", strip=True)
        if txt:
            blocks.append(txt)
    return blocks


def _detect_js_frameworks(soup: BeautifulSoup) -> bool:
    """Naive JS framework detection."""
    js_indicators = [
        "react", "angular", "vue", "svelte", "next", "nuxt",
        "ember", "backbone", "jquery", "polymer", "mithril",
    ]
    for script in soup.find_all("script"):
        src = script.get("src", "").lower()
        if any(fr in src for fr in js_indicators):
            return True
        if script.string:
            content = script.string.lower()
            if any(fr in content for fr in js_indicators):
                return True
    if soup.find(attrs={"data-reactroot": True}) or soup.find(attrs={"ng-app": True}):
        return True
    return False


def _empty_result(url: str, error: str = "") -> dict:
    """Standard failure result dict."""
    return {
        "url": url,
        "title": "",
        "content": "",
        "lists": [],
        "tables": [],
        "code_blocks": [],
        "meta_description": "",
        "meta_keywords": "",
        "js_rendered": False,
        "js_message": "",
        "success": False,
        "error": error,
    }


def _feed_result(response, content_type: str, url: str, size_fields: dict):
    """Page result for feed body, else None."""
    if size_fields.get("truncated") or not any(k in content_type for k in ("xml", "json", "html", "text/")):
        return None
    from src.automations import web_watch
    body = response.text or ""
    if not web_watch.looks_like_feed(body):
        return None
    final = str(getattr(response, "url", None) or url)
    try:
        feed = web_watch.parse_feed(body, final)
    except web_watch.WatchError:
        return None
    from src.constants import WEB_WATCH_FEED_MAX_ITEMS
    total = len(feed["items"])
    feed["url"] = final
    feed["items"] = feed["items"][:WEB_WATCH_FEED_MAX_ITEMS]
    text = web_watch.render_feed(feed) + (f"\n({total - len(feed['items'])} older items not shown)"
                                          if total > len(feed["items"]) else "")
    return {
        "url": url, "title": feed.get("title") or url, "content": text, "lists": [], "tables": [],
        "code_blocks": [], "meta_description": "", "meta_keywords": "", "js_rendered": False,
        "js_message": "", "success": True, "error": "", "feed": True, **size_fields,
    }


# ── Main content fetcher ──────────────────────────────────────────────────
def fetch_webpage_content(url: str, timeout: int = 5, retry_attempt: int = 0,
                          max_bytes: int = None) -> dict:
    """Fetch and extract webpage content, cached.

    Cut bodies carry ``truncated`` / ``fetched_bytes`` / ``total_bytes``.
    """
    # Credentialed URLs refused (URL holds secret).
    from src.trust.url_safety import CREDENTIALED_URL_ERROR, has_embedded_credentials, redact_userinfo
    if has_embedded_credentials(url):
        error_logger.warning("Refused credentialed URL %s", redact_userinfo(url))
        # ``refused`` = nothing sent or read.
        return {**_empty_result(redact_userinfo(url), CREDENTIALED_URL_ERROR), "refused": True}
    effective_cap = min(max_bytes or WEB_FETCH_SOFT_MAX_BYTES, WEB_FETCH_HARD_MAX_BYTES)
    cache_key = generate_cache_key(f"{url}#cap={effective_cap}#extract=semantic-links-v9")
    cache_file = CONTENT_CACHE_DIR / f"{cache_key}.cache"

    if cache_file.exists():
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cached_data = json.load(f)
            timestamp = datetime.fromisoformat(cached_data["timestamp"])
            if datetime.now() - timestamp < timedelta(hours=2):
                logger.debug(f"Content cache hit for URL: {url}")
                return cached_data["data"]
            else:
                cache_file.unlink(missing_ok=True)
                content_cache_index.pop(cache_key, None)
        except Exception as e:
            logger.warning(f"Failed to read content cache for {url}: {e}")
            cache_file.unlink(missing_ok=True)
            content_cache_index.pop(cache_key, None)

    try:
        headers = {
            "User-Agent": WEB_FETCH_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
            "Connection": "keep-alive",
        }
        response = _get_public_url(url, headers=headers, timeout=timeout,
                                   max_bytes=effective_cap)

        if response.status_code == 429:
            raise RateLimitError(f"Rate limit hit for {url} (attempt {retry_attempt})")

        response.raise_for_status()
    except BodyTooLargeError as e:
        error_logger.warning(f"Refused oversized body for {url}: {e}")
        return _empty_result(url, f"TooLarge: {e}")
    except httpx.HTTPStatusError as e:
        error_logger.warning(f"HTTP {e.response.status_code} fetching {url}: {e}")
        return _empty_result(url, f"HTTP {e.response.status_code}: {e}")
    except _outbound_fetch.RefusedBeforeRequest as e:
        error_logger.warning(f"Refused {url}: {e}")
        return {**_empty_result(url, f"Refused: {e}"), "refused": True}
    except httpx.RequestError as e:
        error_logger.error(f"NetworkError fetching {url} (attempt {retry_attempt}): {e}")
        return _empty_result(url, f"NetworkError: {e}")
    except RateLimitError as e:
        error_logger.error(str(e))
        return _empty_result(url, str(e))

    _size_fields = {
        "truncated": getattr(response, "truncated", False),
        "fetched_bytes": len(response.content),
        "total_bytes": getattr(response, "declared_bytes", None),
    }

    content_type = response.headers.get("Content-Type", "").lower()
    if "application/pdf" in content_type or url.lower().endswith(".pdf"):
        if (
            _size_fields["truncated"]
            and effective_cap < WEB_FETCH_HARD_MAX_BYTES
            and (
                _size_fields["total_bytes"] is None
                or _size_fields["total_bytes"] <= WEB_FETCH_HARD_MAX_BYTES
            )
        ):
            try:
                response = _get_public_url(
                    url,
                    headers=headers,
                    timeout=timeout,
                    max_bytes=WEB_FETCH_HARD_MAX_BYTES,
                )
                _size_fields = {
                    "truncated": getattr(response, "truncated", False),
                    "fetched_bytes": len(response.content),
                    "total_bytes": getattr(response, "declared_bytes", None),
                }
                effective_cap = WEB_FETCH_HARD_MAX_BYTES
            except BodyTooLargeError as e:
                error_logger.warning(f"Refused oversized PDF body for {url}: {e}")
                return _empty_result(url, f"TooLarge: {e}")
            except Exception as e:
                logger.warning(f"Full-budget PDF retry failed for {url}: {e}")
        if _size_fields["truncated"]:
            _declared = _size_fields["total_bytes"]
            error = (
                f"TooLarge: PDF decoded body exceeded the {effective_cap:,}-byte fetch budget"
                + (f" (declared compressed size {_declared:,} bytes)" if _declared else "")
                + "; retry with a larger budget if it fits under the hard cap"
            )
            return {**_empty_result(url, error), **_size_fields}
        pdf_text = _extract_pdf_text(response.content, url)
        result = {
            "url": url,
            "title": os.path.basename(url),
            "content": pdf_text,
            "lists": [],
            "tables": [],
            "code_blocks": [],
            "meta_description": "",
            "meta_keywords": "",
            "js_rendered": False,
            "js_message": "",
            "success": bool(pdf_text),
            "error": "" if pdf_text else "Failed to extract PDF text",
            **_size_fields,
        }
        _cache_result(cache_file, cache_key, result, url)
        return result

    is_html = "html" in content_type
    is_json = "json" in content_type
    is_xml = "xml" in content_type
    url_path = url.lower().split("?", 1)[0].split("#", 1)[0]
    feed_result = _feed_result(response, content_type, url, _size_fields)
    if feed_result is not None:
        _cache_result(cache_file, cache_key, feed_result, url)
        return feed_result
    looks_like_text_file = url_path.endswith(
        (".md", ".markdown", ".txt", ".text", ".json", ".jsonl")
    )
    if not is_html and (
        content_type.startswith("text/") or is_json or is_xml or looks_like_text_file
    ):
        text_body = (response.text or "").strip()
        result = {
            "url": url,
            "title": os.path.basename(url_path) or url,
            "content": text_body,
            "lists": [],
            "tables": [],
            "code_blocks": [],
            "meta_description": "",
            "meta_keywords": "",
            "js_rendered": False,
            "js_message": "",
            "success": bool(text_body),
            "error": "" if text_body else "Empty response body",
            **_size_fields,
        }
        _cache_result(cache_file, cache_key, result, url)
        return result

    try:
        soup = BeautifulSoup(response.text, "html.parser")
    except Exception as e:
        error_logger.error(f"ParseError parsing HTML from {url} (attempt {retry_attempt}): {e}")
        result = _empty_result(url, f"ParseError: {e}")
        _cache_result(cache_file, cache_key, result, url)
        return result

    title_tag = soup.find("title")
    title_text = title_tag.get_text(strip=True) if title_tag else ""
    meta_info = _extract_meta(soup)
    link_base = str(getattr(response, 'url', None) or url)
    base_tag = soup.find('base', href=True)
    if base_tag:
        candidate_base = urljoin(link_base, str(base_tag['href']))
        if candidate_base.startswith(('https://', 'http://')):
            link_base = candidate_base
    og_image = _extract_og_image(soup)
    try:
        from webexplorer.figures import extract_images, page_pictures
        figures = [i for i in extract_images(response.text, link_base) if i.get("kind") == "figure"]
        pictures = page_pictures(response.text, link_base)
    except Exception:
        figures, pictures = [], []
    js_rendered = _detect_js_frameworks(soup)
    js_message = "Page appears to be rendered by a JavaScript framework; content may be incomplete." if js_rendered else ""

    text_soup = copy.copy(soup)
    for noise in text_soup.select('script, style, noscript, template, nav, footer, aside, [role="navigation"], [role="banner"], [role="contentinfo"]'):
        noise.extract()
    main_content = ""
    semantic_main = text_soup.find('main') or text_soup.find(attrs={'role': 'main'})
    articles = semantic_main.find_all('article') if semantic_main else text_soup.find_all('article')
    if semantic_main and len(articles) == 1 and len(articles[0].get_text(strip=True)) >= 200:
        content_areas = articles
    else:
        content_areas = [semantic_main] if semantic_main else articles
    if not content_areas:
        content_areas = text_soup.find_all(
            ["section", "div"],
            class_=re.compile("content|main|body|article|post|entry|text", re.I),
        )
    candidate_ids = {id(area) for area in content_areas}
    content_areas = [area for area in content_areas
                     if not any(id(parent) in candidate_ids for parent in area.parents)]
    if content_areas:
        for area in content_areas:
            main_content += area.get_text(separator=" ", strip=True) + " "
    linked_areas = content_areas
    main_content = re.sub(r"\s+", " ", main_content).strip()

    THIN_CONTENT_CHARS = 600
    if len(main_content) < THIN_CONTENT_CHARS and not semantic_main:
        body = text_soup.find("body")
        if body:
            body_copy = copy.copy(body)
            for noise in body_copy.find_all(
                ["script", "style", "noscript", "template", "nav", "header", "footer", "aside"]
            ):
                noise.extract()
            body_text = re.sub(r"\s+", " ", body_copy.get_text(separator=" ", strip=True)).strip()
            if len(body_text) > len(main_content):
                main_content = body_text
                linked_areas = [body_copy]

    challenge_title = title_text.strip().lower().rstrip('.!')
    challenge_titles = {'client challenge', 'just a moment', 'security verification', 'verify you are human'}
    if (challenge_title in challenge_titles and len(main_content) < 2000
            and re.search(r"required part of this site|verify (?:that )?you are human|checking your browser|enable javascript|security verification|performing security", main_content, re.I)):
        return {
            **_empty_result(url, 'Page access challenge: article content was not retrieved. Try another authoritative source; do not treat the challenge page as evidence.'),
            'title': title_text,
            'error_kind': 'access_challenge',
            **_size_fields,
        }

    result = {
        "url": url,
        "title": title_text,
        "content": main_content,
        "linked_content": '\n'.join(_linked_text(area, link_base) for area in linked_areas),
        "page_entries": _page_entries(linked_areas, link_base),
        "lists": _extract_lists(soup),
        "tables": _extract_tables(soup),
        "code_blocks": _extract_code_blocks(soup),
        "meta_description": meta_info.get("description", ""),
        "meta_keywords": meta_info.get("keywords", ""),
        "og_image": og_image,
        "figures": figures,
        "pictures": pictures,
        "js_rendered": js_rendered,
        "js_message": js_message,
        "success": True,
        "error": "",
        **_size_fields,
    }
    _cache_result(cache_file, cache_key, result, url)
    return result


def _cache_result(cache_file, cache_key: str, result: dict, url: str):
    """Write result to content cache."""
    if private_chats.private_work():
        return
    try:
        cache_data = {"timestamp": datetime.now().isoformat(), "data": result}
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(cache_data, f)
        content_cache_index[cache_key] = datetime.now()
        cleanup_cache(CONTENT_CACHE_DIR, content_cache_index, timedelta(hours=2))
    except Exception as e:
        logger.warning(f"Failed to write content cache for {url}: {e}")


def extract_key_points(text: str) -> List[str]:
    """Bullet-style key points from text."""
    points: List[str] = []
    bullet_pat = re.compile(r"^\s*[-*•]\s+(.*)")
    numbered_pat = re.compile(r"^\s*\d+[\.\)]\s+(.*)")
    for line in text.splitlines():
        m = bullet_pat.match(line) or numbered_pat.match(line)
        if m:
            points.append(m.group(1).strip())
    return points


def get_tldr(text: str, max_sentences: int = 3) -> str:
    """Short TL;DR: first few sentences."""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    selected = [s.strip() for s in sentences if s][:max_sentences]
    return " ".join(selected)


def extract_quotes(text: str) -> List[str]:
    """Quoted excerpts >= 15 chars."""
    return [m.group(2).strip() for m in re.finditer(r'(["\'])([^"\']{15,}?)\1', text)]


def extract_statistics(text: str) -> List[str]:
    """Numbers, percentages, dates, simple measurements."""
    pattern = re.compile(
        r"\b(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*(%|percent|‰|per cent|[a-zA-Z]+)?",
        re.IGNORECASE,
    )
    return [m.group(0).strip() for m in pattern.finditer(text)]
