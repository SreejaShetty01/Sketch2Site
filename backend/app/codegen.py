"""Bounded, staged generation and validation for static website projects."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import Any, Callable
from urllib.parse import unquote

from fastapi import HTTPException

MAX_FILE_BYTES = 200_000
ALLOWED_FILES = {"index.html", "styles.css", "script.js"}
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


class MarkupInspector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.tags: set[str] = set()
        self.ids: set[str] = set()
        self.duplicate_ids: list[str] = []
        self.resources: list[tuple[str, str]] = []
        self.anchors: list[str] = []
        self.local_links: list[str] = []
        self.errors: list[str] = []
        self.has_doctype = False
        self.has_css_ref = False
        self.has_script_ref = False
        self.requires_script = False

    def handle_decl(self, decl):
        self.has_doctype |= decl.strip().lower() == "doctype html"

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        self.tags.add(tag)
        if tag == "style" or "style" in values:
            self.errors.append("Inline CSS is not allowed; use styles.css.")
        ident = values.get("id")
        if ident:
            if ident in self.ids:
                self.duplicate_ids.append(ident)
            self.ids.add(ident)
        if tag in {"img", "script", "link", "source", "video", "audio", "iframe"}:
            ref = values.get("src") or (values.get("href") if tag == "link" else None)
            if ref:
                self.resources.append((tag, ref))
            elif tag in {"script", "img", "iframe", "source"}:
                self.errors.append(f"<{tag}> is missing its local source.")
        if tag == "img" and "alt" not in values:
            self.errors.append("Images must include alt text, including empty alt for decorative images.")
        if tag == "script":
            if not values.get("src"):
                self.errors.append("Inline scripts are not allowed; use script.js.")
            elif values.get("src") == "script.js":
                self.has_script_ref = True
        if tag == "link" and values.get("rel", "").lower() == "stylesheet" and values.get("href") == "styles.css":
            self.has_css_ref = True
        if tag == "a":
            href=values.get("href", "").strip()
            if href.startswith("#"):
                self.anchors.append(href[1:])
            elif re.match(r"^(?:https?://|mailto:|tel:)",href,re.I):
                pass
            elif href.lower().startswith("javascript:"):
                self.errors.append("javascript: links are not allowed.")
            elif href:
                self.local_links.append(href)
        if any(name.lower().startswith("on") for name in values):
            self.errors.append("Inline event handlers are not allowed.")
        if tag in {"button", "form"} or values.get("role") in {"tab", "switch", "dialog"}:
            self.requires_script = True
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"Misnested or unexpected closing tag </{tag}>.")
            return
        self.stack.pop()


def validate_html(source: str, require_css=True, require_script=False, available: set[str] | None = None) -> MarkupInspector:
    parser = MarkupInspector()
    try:
        parser.feed(source)
        parser.close()
    except Exception as exc:
        raise ValueError(f"HTML parser error: {exc}") from exc
    if not parser.has_doctype or not {"html", "head", "body"}.issubset(parser.tags):
        raise ValueError("HTML must contain <!doctype html>, html, head, and body elements.")
    if parser.stack:
        raise ValueError(f"HTML has unclosed tags: {', '.join(parser.stack[-8:])}.")
    if parser.duplicate_ids:
        raise ValueError("HTML contains duplicate IDs.")
    if parser.errors:
        raise ValueError(" ".join(parser.errors))
    if require_css and not parser.has_css_ref:
        raise ValueError("HTML must link to styles.css.")
    if require_script and not parser.has_script_ref:
        raise ValueError("Interactive HTML must link to script.js.")
    available = ALLOWED_FILES | (available or set())
    for tag, ref in parser.resources:
        validate_local_reference(ref, available, "image" if tag == "img" else "resource")
    for ref in parser.local_links:
        validate_local_reference(ref, available, "link")
    missing = [anchor for anchor in parser.anchors if anchor and anchor not in parser.ids]
    if missing:
        raise ValueError(f"HTML has unresolved in-page links: {', '.join(missing[:5])}.")
    return parser


def validate_local_reference(reference: str, available: set[str], context: str):
    ref = reference.strip().strip("\"'")
    ref = unquote(ref)
    if not ref or ref.startswith("#"):
        return
    if ref.lower().startswith("data:"):
        raise ValueError(f"Data URI is not allowed for {context} references; use a project-local file.")
    if re.match(r"^(?:[a-z][a-z0-9+.-]*:|//|[/\\])", ref, re.I) or "\\" in ref:
        raise ValueError(f"External or absolute {context} reference is not allowed: {ref[:80]}")
    path = PurePosixPath(ref.split("?", 1)[0].split("#", 1)[0])
    if path.is_absolute() or any(part in {"..", "."} for part in path.parts) or path.as_posix() not in available:
        raise ValueError(f"Unresolved or unsafe local {context} reference: {ref[:80]}")


def validate_css(source: str, root: Path, available: set[str] | None = None):
    script = "const fs=require('fs');let s='';process.stdin.on('data',d=>s+=d);process.stdin.on('end',()=>{try{require('postcss').parse(s);process.stdout.write('ok')}catch(e){console.error(e.reason||e.message);process.exit(2)}});"
    if not shutil.which("node"):
        raise ValueError("Node.js is required to validate CSS syntax.")
    try:
        result = subprocess.run(["node", "-e", script], input=source, text=True, capture_output=True, cwd=root, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"CSS syntax validation could not run: {exc}") from exc
    if result.returncode:
        raise ValueError(f"CSS syntax error: {result.stderr.strip()[:180]}")
    css_without_comments = re.sub(r"/\*[\s\S]*?\*/", "", source)
    for _, ref in re.findall(r"url\(\s*(['\"]?)(.*?)\1\s*\)", css_without_comments, re.I):
        validate_local_reference(ref, ALLOWED_FILES | (available or set()), "css")
    if re.search(r"@import\s", css_without_comments, re.I):
        raise ValueError("External CSS imports are not allowed.")


def validate_javascript(source: str):
    node = shutil.which("node")
    if not node:
        raise ValueError("Node.js is required to validate JavaScript syntax.")
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".js", delete=False) as stream:
            stream.write(source)
            temp = Path(stream.name)
        result = subprocess.run([node, "--check", str(temp)], text=True, capture_output=True, timeout=10)
        if result.returncode:
            raise ValueError(f"JavaScript syntax error: {result.stderr.strip()[:180]}")
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"JavaScript syntax validation could not run: {exc}") from exc
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def validate_project(files: dict[str, str], root: Path, assets: set[str] | None = None):
    if not {"index.html", "styles.css"}.issubset(files):
        raise ValueError("Project must contain index.html and styles.css.")
    if set(files) - ALLOWED_FILES:
        raise ValueError("Project contains an unexpected file path.")
    for name, content in files.items():
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise ValueError(f"{name} exceeds the {MAX_FILE_BYTES // 1000} KB limit.")
        for secret_name in ("MODELSCOPE_API_KEY", "OPENAI_API_KEY", "AWS_SECRET_ACCESS_KEY"):
            secret = os.getenv(secret_name)
            if secret and len(secret) > 12 and secret in content:
                raise ValueError(f"Generated {name} contains a configured secret value.")
        if re.search(r"\bAKIA[0-9A-Z]{16}\b|\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}", content):
            raise ValueError(f"Generated {name} resembles a credential.")
    markup = validate_html(files["index.html"], require_css=True, require_script="script.js" in files, available=assets)
    if markup.requires_script and "script.js" not in files:
        raise ValueError("Interactive controls require script.js.")
    validate_css(files["styles.css"], root, available=assets)
    if "script.js" in files:
        validate_javascript(files["script.js"])


def parse_file_json(raw: str) -> dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", cleaned)
        if not match:
            raise ValueError("Response was not a complete JSON object.")
        try:
            value = json.loads(match.group())
        except json.JSONDecodeError as exc:
            raise ValueError("Response contained malformed or incomplete JSON.") from exc
    if not isinstance(value, dict):
        raise ValueError("Response must be a JSON object.")
    return value


def generate_stage(filename: str, system: str, prompt: str, expected: set[str], max_tokens: int,
                   model_call: Callable[..., str], root: Path, assets: set[str] | None = None,
                   truncation_max_tokens: int | None = None,
                   repair_max_tokens: int | None = None) -> dict[str, Any]:
    messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    for repair in range(2):
        try:
            output_budget = max_tokens if repair == 0 else (repair_max_tokens or max_tokens)
            raw = model_call(messages, max_tokens=output_budget, timeout=60, max_attempts=1,
                             truncation_max_tokens=truncation_max_tokens or max_tokens * 2)
        except HTTPException as exc:
            raise HTTPException(exc.status_code, f"{filename} generation failed: {exc.detail}") from exc
        try:
            response = parse_file_json(raw)
            if set(response) != expected:
                raise ValueError(f"Response must contain exactly: {', '.join(sorted(expected))}.")
            files = {key: response[key] for key in expected if key != "script_required"}
            if any(not isinstance(value, str) or not value.strip() for value in files.values()):
                raise ValueError("Generated file content is empty or not text.")
            if any(len(value.encode("utf-8")) > MAX_FILE_BYTES for value in files.values()):
                raise ValueError(f"Generated files may not exceed {MAX_FILE_BYTES // 1000} KB.")
            if "script_required" in expected and not isinstance(response["script_required"], bool):
                raise ValueError("script_required must be a JSON boolean.")
            if filename == "index.html":
                validate_html(files[filename], require_css=True, available=assets)
            elif filename == "styles.css":
                validate_css(files[filename], root, available=assets)
            elif filename == "script.js":
                validate_javascript(files[filename])
            files["script_required"] = response.get("script_required", False)
            return files
        except (ValueError, HTTPException) as exc:
            if repair:
                raise HTTPException(502, f"{filename} failed validation after one targeted repair: {str(exc)[:220]}") from exc
            messages = [
                {"role": "system", "content": system + " Repair only the requested file. Follow the exact JSON output contract. Do not change the design or add files."},
                {"role": "user", "content": prompt + f"\n\nYour previous response failed validation: {str(exc)[:260]}. Repair only this file. Previous response:\n{raw[:12000]}"},
            ]
    raise HTTPException(502, f"{filename} generation failed.")


def generate_project(spec: dict[str, Any], instructions: str, existing: dict[str, str],
                     model_call: Callable[..., str], root: Path, assets: set[str] | None = None) -> dict[str, str]:
    context = {name: value[:6000] for name, value in existing.items() if name in ALLOWED_FILES}
    assets = assets or set()
    shared = f"Validated design specification (primary input):\n{json.dumps(spec, ensure_ascii=False)}\n\nUser instructions:\n{instructions[:4000]}\n\nExisting local assets (preserve paths when appropriate):\n{json.dumps(sorted(assets))}\n\nRelevant existing code context, capped at 6,000 characters per file:\n{json.dumps(context, ensure_ascii=False)}"
    system = "Generate a faithful static frontend from the design specification. Preserve section order, hierarchy, spatial relationships, visible text and proportions. Apply user instructions while retaining the visual reference. Use semantic accessible markup, responsive behavior, the supplied palette, and no unnecessary dependencies. Do not invent sections or remote image placeholders. Return only the exact JSON object requested for this file."

    # Re-style existing projects with one focused CSS call when the request does not
    # ask to change structure or content. This keeps the existing HTML/JS untouched.
    style_only = bool(existing.get("index.html") and existing.get("styles.css") and instructions.strip())
    if style_only:
        style_terms = r"\b(colou?r|palette|minimal|spacing|typography|fonts?|responsive|mobile|padding|margin|theme|style|styles|background|contrast|visual polish)\b"
        structure_terms = r"\b(section|hero|content|copy|headline|title|add|remove|delete|insert|reorder|layout|column|component|button|navigation|nav|text|interaction|form)\b"
        style_only = bool(re.search(style_terms, instructions, re.I)) and not re.search(structure_terms, instructions, re.I)
    if style_only:
        try:
            validate_project(existing, root, assets=assets)
        except (ValueError, KeyError):
            style_only = False
    if style_only:
        css_prompt = f'''{shared}
Restyle the current website according to the user's instructions. Keep its HTML structure and all existing interactions intact. Generate styles.css only. Preserve the site's recognizable hierarchy and any referenced local asset paths. Use responsive CSS and no remote URLs, @import, or dependencies. Return JSON with exactly one key: {{"styles.css":"complete stylesheet"}}.
Current HTML:\n{existing['index.html']}\nCurrent CSS:\n{existing['styles.css']}'''
        css = generate_stage("styles.css", system, css_prompt, {"styles.css"}, 2200, model_call, root,
                             assets=assets, truncation_max_tokens=4400, repair_max_tokens=2600)["styles.css"]
        result = {"index.html": existing["index.html"], "styles.css": css}
        if existing.get("script.js"):
            result["script.js"] = existing["script.js"]
        try:
            validate_project(result, root, assets=assets)
        except ValueError as exc:
            raise HTTPException(502, f"Generated project validation failed: {str(exc)[:240]}") from exc
        return result

    html_prompt = f'''{shared}
Generate index.html only. Return JSON with exactly these keys: {{"index.html":"complete HTML document","script_required":false}}.
Include <!doctype html>, html/head/body, a meaningful title, meta viewport, and a local styles.css link. Use semantic landmarks. Do not include inline CSS, inline event handlers, inline scripts, remote resources, or placeholder image URLs. Prefer native anchors for navigation and calls to action. Set script_required true only for custom interactions required by this design.'''
    html_result = generate_stage("index.html", system, html_prompt, {"index.html", "script_required"}, 1800,
                                 model_call, root, assets=assets, truncation_max_tokens=3600,
                                 repair_max_tokens=2200)
    html = html_result["index.html"]
    inspected = validate_html(html, require_css=True, available=assets)
    needs_script = html_result["script_required"] or inspected.requires_script
    if needs_script and not inspected.has_script_ref:
        if not re.search(r"</body\s*>", html, re.I):
            raise HTTPException(502, "index.html generation failed: no closing body tag for the required script reference.")
        html = re.sub(r"</body\s*>", '<script src="script.js" defer></script></body>', html, flags=re.I)
    if not needs_script and inspected.has_script_ref:
        raise HTTPException(502, "index.html generation failed: script.js is referenced but script_required is false.")

    css_prompt = f'''{shared}
Generate styles.css only for the following exact HTML. Match the analyzed layout and palette, use responsive breakpoints, readable contrast and restrained motion. Do not use @import, remote URLs, data images or assets that are not in the project. Return JSON with exactly one key: {{"styles.css":"complete stylesheet"}}.
HTML:\n{html}'''
    css = generate_stage("styles.css", system, css_prompt, {"styles.css"}, 2200, model_call, root,
                         assets=assets, truncation_max_tokens=4400, repair_max_tokens=2600)["styles.css"]
    files = {"index.html": html, "styles.css": css}
    if needs_script:
        js_prompt = f'''{shared}
Generate script.js only for custom interactions represented in this HTML. Make the controls keyboard-accessible, avoid network requests and dependencies, and use no inline handlers. Return JSON with exactly one key: {{"script.js":"complete JavaScript file"}}.
HTML:\n{html}\nStylesheet:\n{css}'''
        files["script.js"] = generate_stage("script.js", system, js_prompt, {"script.js"}, 1200,
                                             model_call, root, truncation_max_tokens=2400,
                                             repair_max_tokens=1500)["script.js"]
    try:
        validate_project(files, root, assets=assets)
    except ValueError as exc:
        raise HTTPException(502, f"Generated project validation failed: {str(exc)[:240]}") from exc
    return files
