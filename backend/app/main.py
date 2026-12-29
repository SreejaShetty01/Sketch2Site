from __future__ import annotations
import base64, json, os, re, secrets, sqlite3, uuid, zipfile
import mimetypes
import shutil, subprocess, tempfile
from datetime import datetime, timezone
from io import BytesIO
from html.parser import HTMLParser
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import unquote

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI, RateLimitError
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field

load_dotenv()
ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.getenv("PROJECTS_DIR", ROOT / "data" / "projects")).resolve()
DB = Path(os.getenv("DATABASE_PATH", ROOT / "data" / "sketch2site.db")).resolve()
MAX_BYTES = int(os.getenv("MAX_UPLOAD_MB", "10")) * 1024 * 1024
MAX_PIXELS = 40_000_000
ALLOWED = {"image/png", "image/jpeg", "image/webp"}
ROOT_PROJECT_FILES = {"index.html", "styles.css", "script.js"}
ASSET_EXTENSIONS = {"svg", "png", "jpg", "jpeg", "webp", "gif", "ico", "json", "txt", "xml", "css", "js", "woff", "woff2", "ttf", "otf"}
TEXT_ASSET_EXTENSIONS = {"svg", "json", "txt", "xml", "css", "js"}
DATA.mkdir(parents=True, exist_ok=True); DB.parent.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Sketch2Site API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["*"])

class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1)
    order: int = 0
    purpose: str = ""
    layout: str = ""
    position: str = ""
    dimensions: str = ""
    spacing: str = ""
    background: str = ""
    components: list[str] = Field(default_factory=list)
    relationships: list[str] = Field(default_factory=list)
    content: list[str] = Field(default_factory=list)
    visible_text: list[str] = Field(default_factory=list)
    inferred_text: list[str] = Field(default_factory=list)
    responsive_behavior: str = ""
    confidence: str = ""
    observations: list[str] = Field(default_factory=list)
class DesignSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = "Untitled page"
    source_type: str = ""
    summary: str = ""
    sections: list[Section] = Field(min_length=1)
    palette: list[str] = Field(default_factory=list)
    typography: str = ""
    responsive_notes: str = ""
    visual_elements: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    requested_changes: str = ""
    observations: list[str] = Field(default_factory=list)
class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    files: dict[str, str] | None = None
class GenerateRequest(BaseModel):
    instructions: str = Field(default="", max_length=4000)

def db():
    conn = sqlite3.connect(DB); conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, spec TEXT NOT NULL DEFAULT '{}', generation_source TEXT NOT NULL DEFAULT 'legacy')")
    columns={row[1] for row in conn.execute("PRAGMA table_info(projects)")}
    if "generation_source" not in columns:
        conn.execute("ALTER TABLE projects ADD COLUMN generation_source TEXT NOT NULL DEFAULT 'legacy'")
    return conn
def safe_project(pid: str) -> Path:
    if not re.fullmatch(r"[a-f0-9-]{36}", pid): raise HTTPException(400, "Invalid project id")
    folder = (DATA / pid).resolve()
    if folder.parent != DATA: raise HTTPException(400, "Invalid project path")
    if not folder.is_dir(): raise HTTPException(404, "Project not found")
    return folder

def safe_project_file(folder: Path, name: str, *, create_parent: bool=False) -> Path:
    name=unquote(name)
    if "\\" in name or name.startswith("/"):
        raise HTTPException(400,"Invalid project file path")
    if name in ROOT_PROJECT_FILES:
        candidate=folder/name
        if candidate.is_symlink() or (candidate.exists() and candidate.resolve().parent!=folder.resolve()):
            raise HTTPException(400,"Invalid project file path")
        return candidate
    parts=PurePosixPath(name).parts
    if len(parts)!=2 or parts[0]!="assets" or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}",parts[1]):
        raise HTTPException(400,"Only root code files and direct files in assets/ are supported")
    extension=parts[1].rsplit(".",1)[-1].lower() if "." in parts[1] else ""
    if extension not in ASSET_EXTENSIONS:
        raise HTTPException(415,"Unsupported project asset type")
    assets=folder/"assets"
    if create_parent: assets.mkdir(exist_ok=True)
    if assets.exists() and assets.resolve().parent!=folder.resolve():
        raise HTTPException(400,"Invalid asset directory")
    candidate=assets/parts[1]
    resolved=candidate.resolve()
    if assets.exists() and resolved.parent!=assets.resolve():
        raise HTTPException(400,"Invalid asset path")
    return candidate

def remove_project_tree(folder: Path):
    """Remove stored project data even when Windows/OneDrive marks a folder read-only."""
    def retry_readonly(function, path, _error):
        os.chmod(path,0o700)
        function(path)
    shutil.rmtree(folder,onerror=retry_readonly)

def project_asset_paths(folder: Path) -> set[str]:
    paths=set(); asset_dir=folder/"assets"
    if asset_dir.is_dir() and not asset_dir.is_symlink() and asset_dir.resolve().parent==folder.resolve():
        for asset in asset_dir.iterdir():
            if asset.is_file() and not asset.is_symlink():
                relative=f"assets/{asset.name}"
                try: safe_project_file(folder,relative)
                except HTTPException: continue
                paths.add(relative)
    return paths
def client(timeout: int = 90) -> OpenAI:
    key = os.getenv("MODELSCOPE_API_KEY")
    if not key: raise HTTPException(503, "Set MODELSCOPE_API_KEY in .env to enable Qwen generation")
    return OpenAI(api_key=key, base_url=os.getenv("MODELSCOPE_BASE_URL", "https://api-inference.modelscope.ai/v1"), timeout=timeout, max_retries=0)
def parse_json(text: str) -> dict[str, Any]:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    try: return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", text)
        if match:
            try: return json.loads(match.group())
            except json.JSONDecodeError: pass
        raise HTTPException(502, "Qwen returned malformed JSON. Please retry.")
def normalize_spec(value: dict[str, Any]) -> dict[str, Any]:
    """Canonicalize common Qwen variations while retaining unrecognized observations."""
    if not isinstance(value, dict):
        raise ValueError("The visual analysis must be a JSON object.")
    value = dict(value)
    def to_text(item):
        if item is None: return ""
        if isinstance(item, str): return item
        if isinstance(item, (list, tuple)): return "; ".join(filter(None, (to_text(x) for x in item)))
        if isinstance(item, dict): return "; ".join(f"{k}: {to_text(v)}" for k,v in item.items() if v is not None)
        return str(item)
    def as_list(item):
        if item is None: return []
        if isinstance(item, list): return [to_text(x) for x in item if x is not None]
        if isinstance(item, dict): return [f"{k}: {to_text(v)}" for k,v in item.items()]
        return [to_text(item)]
    aliases = {
        "title": ("page_title",), "summary": ("description", "overview"),
        "sections": ("page_sections",), "palette": ("colors", "color_palette"),
        "typography": ("typography_notes",), "responsive_notes": ("responsive_behavior", "responsive_intentions"),
        "visual_elements": ("assets", "images_and_assets"), "uncertainties": ("unknowns", "uncertain_elements"),
    }
    for canonical, names in aliases.items():
        if canonical not in value:
            for alias in names:
                if alias in value:
                    value[canonical] = value[alias]
                    break
        for alias in names:
            value.pop(alias, None)
    for key in ("title", "source_type", "summary", "typography", "responsive_notes", "requested_changes"):
        if key in value and not isinstance(value[key], str): value[key] = to_text(value[key])
    for key in ("palette", "visual_elements", "uncertainties", "observations"):
        value[key] = as_list(value.get(key))
    sections=value.get("sections")
    if isinstance(sections, dict):
        if all(isinstance(item, dict) for item in sections.values()):
            sections=[dict(item, **({"name":name} if not any(k in item for k in ("name","title","label","section")) else {})) for name,item in sections.items()]
        else:
            sections=[{"name":key,"purpose":to_text(item)} for key,item in sections.items()]
    if not isinstance(sections, list): sections=[]
    clean=[]
    known={"name","title","label","section","order","index","purpose","description","layout","position","dimensions","size","bounds","spacing","background","background_color","components","relationships","component_relationships","content","visible_text","visible_content","text","inferred_text","responsive_behavior","responsive_notes","confidence","observations"}
    for index, raw_section in enumerate(sections):
        if isinstance(raw_section, str): raw_section={"name":raw_section}
        if not isinstance(raw_section, dict): raw_section={"name":to_text(raw_section)}
        section=dict(raw_section)
        for canonical, names in {"name":("title","label","section"),"purpose":("description",),"dimensions":("size","bounds"),"background":("background_color",),"relationships":("component_relationships",),"visible_text":("visible_content","text"),"responsive_behavior":("responsive_notes",),"order":("index",)}.items():
            if canonical not in section:
                for alias in names:
                    if alias in section:
                        section[canonical]=section[alias]
                        break
            for alias in names: section.pop(alias,None)
        section.setdefault("order",index)
        if "name" not in section or not str(section["name"]).strip():
            raise ValueError(f"Section {index+1} is missing its name.")
        for key in ("name", "purpose", "background", "layout", "position", "dimensions", "spacing", "responsive_behavior", "confidence"):
            if key in section and not isinstance(section[key],str): section[key]=to_text(section[key])
        if not isinstance(section.get("order"), int):
            try: section["order"]=int(section["order"])
            except (TypeError,ValueError): section["observations"]=as_list(section.get("observations"))+[f"Original section order value: {to_text(section['order'])}"]; section["order"]=index
        for key in ("components", "relationships", "content", "visible_text", "inferred_text", "observations"):
            section[key]=as_list(section.get(key))
        extras={key:item for key,item in section.items() if key not in known and key not in {"name","purpose","layout","position","dimensions","spacing","background","components","relationships","content","visible_text","inferred_text","responsive_behavior","confidence","order","observations"}}
        section["observations"] += [f"{key}: {to_text(item)}" for key,item in extras.items()]
        section={key:item for key,item in section.items() if key in {"name","order","purpose","layout","position","dimensions","spacing","background","components","relationships","content","visible_text","inferred_text","responsive_behavior","confidence","observations"}}
        clean.append(section)
    value["sections"]=clean
    top_known={"title","source_type","summary","sections","palette","typography","responsive_notes","visual_elements","uncertainties","requested_changes","observations"}
    value["observations"] += [f"{key}: {to_text(item)}" for key,item in value.items() if key not in top_known]
    value={key:item for key,item in value.items() if key in top_known}
    return value
def _truncation_retry_count() -> int:
    """Allow zero, one (default), or at most two extra length-recovery calls."""
    try:
        configured = int(os.getenv("SKETCH2SITE_TRUNCATION_RETRIES", "1"))
    except ValueError:
        configured = 1
    return min(2, max(0, configured))


def call_model(messages, max_tokens=3000, timeout=90, max_attempts=2,
               truncation_max_tokens=None, truncation_retries=None):
    """Call Qwen with bounded provider retries and separate bounded length recovery."""
    token_budget = max_tokens
    token_ceiling = truncation_max_tokens if truncation_max_tokens is not None else max_tokens * 2
    allowed_truncation_retries = _truncation_retry_count() if truncation_retries is None else min(2, max(0, truncation_retries))
    max_attempts = max(1, int(max_attempts))
    length_retries = 0
    provider_retries = 0
    request_count = 0
    model_client = client(timeout)
    while True:
        request_count += 1
        try:
            res = model_client.chat.completions.create(
                model=os.getenv("MODELSCOPE_MODEL", "Qwen-Ambassador/Qwen3.8-Omni-Flash"),
                messages=messages,
                max_tokens=token_budget,
                temperature=0.2,
            )
            if not res.choices:
                raise HTTPException(502, "Qwen returned an empty response.")
            choice = res.choices[0]
            if choice.finish_reason == "length":
                next_budget = min(token_ceiling, max(token_budget + 1, token_budget * 2))
                if length_retries < allowed_truncation_retries and next_budget > token_budget:
                    length_retries += 1
                    token_budget = next_budget
                    continue
                raise HTTPException(
                    502,
                    f"Qwen response remained incomplete after {request_count} attempt(s); "
                    f"output token limit reached ({token_budget}). No partial response was accepted.",
                )
            if not choice.message.content:
                raise HTTPException(502, "Qwen returned an empty response.")
            return choice.message.content
        except HTTPException:
            raise
        except RateLimitError as exc:
            retry_after=exc.response.headers.get("retry-after") if exc.response else None
            detail="ModelScope rate limit reached. Please wait and retry."
            raise HTTPException(429,detail,headers={"Retry-After":retry_after} if retry_after else None)
        except APITimeoutError:
            if provider_retries + 1 < max_attempts:
                provider_retries += 1
                continue
            raise HTTPException(504,f"ModelScope timed out after {request_count} attempt(s). Please retry later.")
        except APIStatusError as exc:
            if exc.status_code in {500,502,503,504} and provider_retries + 1 < max_attempts:
                provider_retries += 1
                continue
            if exc.status_code == 401 or exc.status_code == 403:
                raise HTTPException(502,"ModelScope rejected the configured credentials or model access.")
            if exc.status_code == 429: raise HTTPException(429,"ModelScope rate limit reached. Please wait and retry.")
            if exc.status_code == 504: raise HTTPException(504,"ModelScope gateway timed out (HTTP 504). No generated files were saved.")
            if exc.status_code >= 500: raise HTTPException(502,"ModelScope is temporarily unavailable. Please retry later.")
            raise HTTPException(502,f"ModelScope rejected the visual analysis request (HTTP {exc.status_code}).")
        except APIConnectionError:
            if provider_retries + 1 < max_attempts:
                provider_retries += 1
                continue
            raise HTTPException(503,f"Could not connect to ModelScope after {request_count} attempt(s).")
        except Exception:
            raise HTTPException(502,"Unexpected error while requesting visual analysis from ModelScope.")

@app.get("/api/health")
def health(): return {"status": "ok", "model_configured": bool(os.getenv("MODELSCOPE_API_KEY"))}

@app.get("/api/projects")
def projects():
    with db() as c: return [dict(row) for row in c.execute("SELECT id,name,created_at,updated_at FROM projects ORDER BY updated_at DESC")]
@app.get("/api/projects/{pid}")
def project(pid: str):
    folder=safe_project(pid)
    with db() as c: row=c.execute("SELECT * FROM projects WHERE id=?",(pid,)).fetchone()
    if not row: raise HTTPException(404,"Project not found")
    files={p.name:p.read_text(encoding="utf-8") for p in folder.iterdir() if p.is_file() and p.name in ROOT_PROJECT_FILES}
    assets=[]
    asset_dir=folder/"assets"
    if asset_dir.is_dir() and asset_dir.resolve().parent==folder.resolve():
        for p in asset_dir.iterdir():
            if not p.is_file() or p.is_symlink(): continue
            relative=f"assets/{p.name}"
            try: safe_project_file(folder,relative)
            except HTTPException: continue
            ext=p.suffix.lower().lstrip(".")
            editable=ext in TEXT_ASSET_EXTENSIONS and p.stat().st_size<=500_000
            if editable:
                try: files[relative]=p.read_text(encoding="utf-8")
                except UnicodeDecodeError: editable=False
            assets.append({"name":relative,"media_type":mimetypes.guess_type(p.name)[0] or "application/octet-stream","size":p.stat().st_size,"editable":editable})
    image=next((p.name for p in folder.glob("source.*")),None)
    return {**dict(row),"spec":json.loads(row["spec"]),"files":files,"assets":assets,"image":f"/api/projects/{pid}/source" if image else None}
@app.get("/api/projects/{pid}/source")
def source(pid: str):
    folder=safe_project(pid); p=next(iter(folder.glob("source.*")),None)
    if not p: raise HTTPException(404,"Source image not found")
    return FileResponse(p)
@app.post("/api/generate")
async def generate(image: UploadFile=File(...), instructions: str=Form("")):
    if len(instructions)>4000: raise HTTPException(400,"Design instructions must be 4,000 characters or fewer.")
    if image.content_type not in ALLOWED: raise HTTPException(415,"Upload PNG, JPG or WEBP")
    data=await image.read(MAX_BYTES+1)
    if len(data)>MAX_BYTES: raise HTTPException(413,f"Image exceeds {MAX_BYTES//(1024*1024)} MB limit")
    try:
        im=Image.open(BytesIO(data)); actual_format=im.format; im.verify(); im=Image.open(BytesIO(data))
        if im.width * im.height > MAX_PIXELS: raise HTTPException(413,"Image dimensions are too large. Please use an image under 40 megapixels.")
        expected={"PNG":"image/png","JPEG":"image/jpeg","WEBP":"image/webp"}
        if expected.get(actual_format) != image.content_type: raise HTTPException(415,"The image contents do not match the selected file type.")
        im=ImageOps.exif_transpose(im); im.thumbnail((1600,1600))
        if im.mode in ("RGBA","LA") or "transparency" in im.info:
            rgba=im.convert("RGBA"); white=Image.new("RGBA",rgba.size,"white"); white.alpha_composite(rgba); im=white.convert("RGB")
        else: im=im.convert("RGB")
        buf=BytesIO(); im.save(buf,"JPEG",quality=88)
    except HTTPException: raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError): raise HTTPException(400,"The uploaded file is not a valid or supported image")
    mime="image/jpeg"; encoded=base64.b64encode(buf.getvalue()).decode()
    system_prompt="You are a careful frontend design analyst. Analyze only what is visible in the supplied screenshot, wireframe, or pencil sketch. Preserve the actual section order, spatial hierarchy, alignment, grouping, and component placement. Distinguish legible visible text from inferred or unreadable text. Mark uncertainty instead of inventing details. Do not add generic sections. Treat user instructions as requested design changes, and keep them separate from observed facts. Return one complete JSON object matching the requested fields; use empty strings/lists for unknown optional details."
    spec_prompt=f'''Inspect the whole image, including small UI details. Return JSON only with this shape:
{{"title":"short page title","source_type":"screenshot | wireframe | pencil sketch | uncertain","summary":"overall structure","sections":[{{"name":"section label","order":0,"purpose":"observed or inferred purpose","layout":"hierarchy, alignment, columns, grouping","position":"approximate placement in page","dimensions":"approximate relative width/height","spacing":"visible spacing and density","background":"color or material","components":["navigation","button","form", "..."],"relationships":["component A is beside/inside/below component B"],"visible_text":["legible text only"],"inferred_text":["meaningful but unreadable/estimated text, marked as inferred"],"content":["all content preserved","..."],"responsive_behavior":"visible evidence or cautious inference","confidence":"high | medium | low","observations":["other details"]}}],"palette":["observed colors, hex only when reasonably estimable"],"typography":"font category, size hierarchy, weight, alignment","responsive_notes":"visible evidence and cautious responsive intentions","visual_elements":["image, icon, illustration, decoration and placement"],"uncertainties":["unclear or partially obscured details"],"requested_changes":"user instruction, verbatim or concise"}}
If this is a sketch, infer structure from relative placement and grouping, not from a canned website pattern. Include only sections present or strongly implied by the drawing. User instructions: {instructions or "None."}'''
    messages=[{"role":"system","content":system_prompt},{"role":"user","content":[{"type":"text","text":spec_prompt},{"type":"image_url","image_url":{"url":f"data:{mime};base64,{encoded}"}}]}]
    raw=call_model(messages,2600,truncation_max_tokens=5200)
    try:
        normalized=normalize_spec(parse_json(raw)); normalized.setdefault("requested_changes",instructions)
        spec=DesignSpec.model_validate(normalized)
    except Exception:
        repair_messages=[{"role":"system","content":"Repair and normalize the supplied visual-analysis response to the exact JSON schema in the user message. Preserve every observation and relationship. Do not invent missing visual facts. Return JSON only."},{"role":"user","content":f"Required schema: DesignSpec with title, source_type, summary, sections (at least one; section fields name, order, purpose, layout, position, dimensions, spacing, background, components, relationships, content, visible_text, inferred_text, responsive_behavior, confidence, observations), palette, typography, responsive_notes, visual_elements, uncertainties, requested_changes, observations.\nOriginal user instruction: {instructions}\nModel response to repair:\n{raw[:14000]}"}]
        try:
            repaired=call_model(repair_messages,3200,truncation_max_tokens=5200)
            normalized=normalize_spec(parse_json(repaired)); normalized.setdefault("requested_changes",instructions)
            spec=DesignSpec.model_validate(normalized)
        except HTTPException: raise
        except Exception: raise HTTPException(502,"Qwen returned an incomplete or invalid design specification after one repair attempt. Please retry.")
    pid=str(uuid.uuid4()); now=datetime.now(timezone.utc).isoformat(); folder=DATA/pid; folder.mkdir()
    ext=".webp" if image.content_type=="image/webp" else (".png" if image.content_type=="image/png" else ".jpg")
    (folder/f"source{ext}").write_bytes(data)
    with db() as c: c.execute("INSERT INTO projects(id,name,created_at,updated_at,spec,generation_source) VALUES(?,?,?,?,?,?)",(pid,spec.title,now,now,spec.model_dump_json(),"qwen-visual-analysis"))
    return {"id":pid,"spec":spec.model_dump()}

@app.post("/api/projects/{pid}/build")
def build(pid: str, body: GenerateRequest):
    folder=safe_project(pid)
    with db() as c: row=c.execute("SELECT name,spec,generation_source FROM projects WHERE id=?",(pid,)).fetchone()
    if not row: raise HTTPException(404,"Project not found")
    try: spec=DesignSpec.model_validate_json(row["spec"]).model_dump()
    except Exception: raise HTTPException(409,"Saved design specification is invalid; re-analyze the reference before generating.")
    existing={p.name:p.read_text(encoding="utf-8") for p in folder.glob("*.*") if p.name in {"index.html","styles.css","script.js"}}
    asset_paths=project_asset_paths(folder)
    instructions=body.instructions.strip() or spec.get("requested_changes", "")
    from .codegen import generate_project
    source="qwen-staged"; fallback_reason=None
    try:
        clean=generate_project(spec,instructions,existing,call_model,ROOT,assets=asset_paths)
    except HTTPException as qwen_error:
        if qwen_error.status_code not in {429,500,502,503,504}:
            raise
        from .fallback import FALLBACK_SOURCE, generate_fallback
        try:
            clean=generate_fallback(spec,instructions,existing,asset_paths,ROOT)
            source=FALLBACK_SOURCE
            fallback_reason=qwen_error.detail[:300]
        except Exception as fallback_error:
            detail=f"Qwen code generation failed: {qwen_error.detail} Offline fallback also failed: {str(getattr(fallback_error,'detail',fallback_error))[:220]}. Existing files were kept."
            raise HTTPException(502,detail) from fallback_error
    changed_files=sorted(name for name in set(existing)|set(clean) if existing.get(name)!=clean.get(name))
    previous={name:(folder/name).read_bytes() if (folder/name).is_file() else None for name in changed_files}
    staged=folder/f".build-{uuid.uuid4().hex}"; staged.mkdir()
    try:
        for name in clean:
            if name in changed_files:
                (staged/name).write_text(clean[name],encoding="utf-8")
        for name in changed_files:
            if name in clean: (staged/name).replace(folder/name)
            else: (folder/name).unlink(missing_ok=True)
    except OSError as exc:
        for name,content in previous.items():
            target=folder/name
            if content is None: target.unlink(missing_ok=True)
            else:
                restore=staged/f"restore-{name}"; restore.write_bytes(content); restore.replace(target)
        raise HTTPException(500,"Generated files could not be committed; the previous project version was restored.") from exc
    finally:
        shutil.rmtree(staged,ignore_errors=True)
    (folder/"README.md").write_text("# Generated website\n\nOpen `index.html` in a browser. The project uses local HTML, CSS and JavaScript files.\n",encoding="utf-8")
    with db() as c: c.execute("UPDATE projects SET updated_at=?,generation_source=? WHERE id=?",(datetime.now(timezone.utc).isoformat(),source,pid))
    return {"files":clean,"changed_files":changed_files,"status":"complete","generation_source":source,"automatic_fallback":source!="qwen-staged","fallback_reason":fallback_reason}

@app.post("/api/projects/{pid}/build-fallback")
def build_fallback(pid: str, body: GenerateRequest):
    folder=safe_project(pid)
    with db() as c: row=c.execute("SELECT spec FROM projects WHERE id=?",(pid,)).fetchone()
    if not row: raise HTTPException(404,"Project not found")
    existing=[name for name in ROOT_PROJECT_FILES if (folder/name).is_file()]
    if existing: raise HTTPException(409,"The offline fallback is only available when this project has no generated code. Existing files were left unchanged.")
    try: spec=DesignSpec.model_validate_json(row["spec"]).model_dump()
    except Exception: raise HTTPException(409,"Saved design specification is invalid; fallback generation cannot continue.")
    from .fallback import FALLBACK_SOURCE, generate_from_spec
    from .codegen import validate_project
    try:
        clean=generate_from_spec(spec,body.instructions.strip() or spec.get("requested_changes", ""),assets=project_asset_paths(folder))
        validate_project(clean,ROOT,assets=project_asset_paths(folder))
    except ValueError as exc:
        raise HTTPException(422,f"Offline fallback could not build this design specification: {str(exc)[:220]}") from exc
    staged=folder/f".fallback-{uuid.uuid4().hex}"; staged.mkdir()
    try:
        for name,content in clean.items(): (staged/name).write_text(content,encoding="utf-8")
        for name in clean: (staged/name).replace(folder/name)
    except OSError as exc:
        for name in clean: (folder/name).unlink(missing_ok=True)
        raise HTTPException(500,"Offline fallback files could not be committed; the project remains available for retry.") from exc
    finally:
        shutil.rmtree(staged,ignore_errors=True)
    (folder/"README.md").write_text("# Offline Sketch2Site draft\n\nThis editable static site was built from the saved visual specification using the local fallback. It was not generated by Qwen.\n\nOpen `index.html` in a browser, or run `python -m http.server 8000` from this folder.\n",encoding="utf-8")
    with db() as c: c.execute("UPDATE projects SET updated_at=?,generation_source=? WHERE id=?",(datetime.now(timezone.utc).isoformat(),FALLBACK_SOURCE,pid))
    return {"files":clean,"changed_files":sorted(clean),"status":"complete","generation_source":FALLBACK_SOURCE}

@app.put("/api/projects/{pid}")
def update_project(pid: str, body: ProjectUpdate):
    folder=safe_project(pid); now=datetime.now(timezone.utc).isoformat()
    with db() as c:
        row=c.execute("SELECT id FROM projects WHERE id=?",(pid,)).fetchone()
        if not row: raise HTTPException(404,"Project not found")
        if body.name is not None:
            clean_name=body.name.strip()
            if not clean_name: raise HTTPException(400,"Project name cannot be empty.")
            c.execute("UPDATE projects SET name=?,updated_at=? WHERE id=?",(clean_name[:100],now,pid))
        if body.files is not None:
            writes=[]
            for name,content in body.files.items():
                target=safe_project_file(folder,name,create_parent=name.startswith("assets/"))
                if not isinstance(content,str) or len(content.encode("utf-8"))>500_000: raise HTTPException(400,"Invalid or oversized text file")
                ext=target.suffix.lower().lstrip(".")
                if name not in ROOT_PROJECT_FILES and ext not in TEXT_ASSET_EXTENSIONS: raise HTTPException(415,"Binary assets cannot be edited as text")
                writes.append((target,content))
            for target,content in writes: target.write_text(content,encoding="utf-8")
            c.execute("UPDATE projects SET updated_at=? WHERE id=?",(now,pid))
    return {"ok":True}
@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    folder=safe_project(pid)
    with db() as c: c.execute("DELETE FROM projects WHERE id=?",(pid,))
    remove_project_tree(folder)
    return {"ok":True}
@app.get("/api/projects/{pid}/export")
def export(pid: str):
    folder=safe_project(pid)
    with db() as c: row=c.execute("SELECT name,generation_source FROM projects WHERE id=?",(pid,)).fetchone()
    if not row: raise HTTPException(404,"Project not found")
    root_files={}
    for name in ROOT_PROJECT_FILES:
        path=safe_project_file(folder,name)
        if path.is_file(): root_files[name]=path.read_text(encoding="utf-8")
    if not {"index.html","styles.css"}.issubset(root_files):
        raise HTTPException(409,"This project is incomplete. Generate index.html and styles.css before exporting.")
    asset_dir=folder/"assets"; assets=set(); asset_files=[]; total=0
    if asset_dir.exists():
        if asset_dir.is_symlink() or asset_dir.resolve().parent!=folder.resolve(): raise HTTPException(400,"Project assets path is unsafe.")
        for asset in asset_dir.iterdir():
            if asset.is_symlink() or not asset.is_file(): continue
            relative=f"assets/{asset.name}"
            try: safe_project_file(folder,relative)
            except HTTPException: continue
            total+=asset.stat().st_size
            if total>100*1024*1024: raise HTTPException(413,"Project assets exceed the 100 MB export limit.")
            assets.add(relative); asset_files.append((relative,asset))
    from .codegen import validate_project
    try:
        validate_project(root_files,ROOT,assets=assets)
        for relative,asset in asset_files:
            if asset.suffix.lower().lstrip(".") in TEXT_ASSET_EXTENSIONS:
                content=asset.read_text(encoding="utf-8")
                for secret_name in ("MODELSCOPE_API_KEY","OPENAI_API_KEY","AWS_SECRET_ACCESS_KEY"):
                    secret=os.getenv(secret_name)
                    if secret and len(secret)>12 and secret in content: raise ValueError(f"{relative} contains a configured secret value.")
                if re.search(r"\bAKIA[0-9A-Z]{16}\b|\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}",content): raise ValueError(f"{relative} resembles a credential.")
    except (ValueError,UnicodeDecodeError) as exc:
        raise HTTPException(409,f"Project cannot be exported until validation succeeds: {str(exc)[:220]}") from exc
    out=BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        for name in ("index.html","styles.css","script.js"):
            if name in root_files: z.writestr(name,root_files[name])
        for relative,asset in asset_files: z.write(asset,relative)
        project_name=str(row["name"]).replace("\r"," ").replace("\n"," ").replace("#","\\#")[:100]
        source=str(row["generation_source"] or "legacy")
        z.writestr("README.md",f"# {project_name}\n\nThis is a standalone static website project.\n\nGeneration source: `{source}`.\n\n## Run locally\n\nOpen `index.html` in a browser. If your browser restricts local assets, run `python -m http.server 8000` from this folder and open `http://localhost:8000`. No API key or backend service is needed.\n")
    return Response(content=out.getvalue(),media_type="application/zip",headers={"Content-Disposition":f'attachment; filename="sketch2site-{pid[:8]}.zip"'})

PREVIEW_CSP="sandbox allow-scripts; default-src 'self' data: blob:; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'none'; form-action 'none'; object-src 'none'; base-uri 'self'"

@app.get("/preview/{pid}/assets/{asset_path:path}")
def preview_asset(pid: str, asset_path: str):
    folder=safe_project(pid); relative=f"assets/{asset_path}"; p=safe_project_file(folder,relative)
    if not p.is_file(): raise HTTPException(404,"Asset not found")
    return FileResponse(p,headers={"Content-Security-Policy":"sandbox; default-src 'none'; img-src 'self' data:; style-src 'none'; script-src 'none'; object-src 'none'","X-Content-Type-Options":"nosniff"})

@app.get("/preview/{pid}/{name}", response_class=HTMLResponse)
def preview_file(pid: str, name: str):
    folder=safe_project(pid)
    if name not in ROOT_PROJECT_FILES: raise HTTPException(404,"File not found")
    p=safe_project_file(folder,name)
    if not p.exists(): raise HTTPException(404,"File not found")
    mime={"index.html":"text/html","styles.css":"text/css","script.js":"application/javascript"}[name]
    headers={"Content-Security-Policy":PREVIEW_CSP,"X-Content-Type-Options":"nosniff"}
    if name=="index.html":
        html=p.read_text(encoding="utf-8")
        nonce=secrets.token_urlsafe(18)
        headers["Content-Security-Policy"]=PREVIEW_CSP.replace("script-src 'self'","script-src 'self' 'nonce-"+nonce+"'")
        bridge=f"""<script nonce="{nonce}">(function(){{const send=(type,message)=>parent.postMessage({{channel:'sketch2site-preview',type,message:String(message||'').slice(0,300)}},'*');addEventListener('error',e=>send('error',e.message+' ('+e.lineno+':'+e.colno+')'),true);addEventListener('unhandledrejection',e=>send('error',e.reason&&e.reason.message||e.reason||'Unhandled promise rejection'));addEventListener('securitypolicyviolation',e=>send('error','Blocked resource: '+e.violatedDirective));addEventListener('load',()=>send('ready','Preview loaded'))}})();</script>"""
        if re.search(r"</head\s*>",html,re.I): html=re.sub(r"</head\s*>",bridge+"</head>",html,count=1,flags=re.I)
        else: html=bridge+html
        return HTMLResponse(html,media_type=mime,headers=headers)
    return FileResponse(p,media_type=mime,headers=headers)
