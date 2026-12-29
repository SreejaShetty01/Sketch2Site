# Sketch2Site

Sketch2Site turns a screenshot or hand-drawn wireframe into an editable, responsive website project. It pairs a React/Vite workspace with a FastAPI service. ModelScope credentials stay on the backend; SQLite stores project metadata and generated files live in a local project directory.

## Architecture and stack

- React, Vite, Monaco Editor, Lucide
- Python, FastAPI, Pydantic, Pillow
- Qwen through the OpenAI-compatible ModelScope API
- SQLite metadata, local filesystem projects, Python ZIP export

## Prerequisites

- Node.js 20 or newer and npm
- Python 3.10 or newer
- A ModelScope API key with access to a model and endpoint that accepts image input

## Install and configure

From the repository root:

```powershell
Copy-Item .env.example .env
```

Add your ModelScope key to `.env` (never put it in frontend variables):

```env
MODELSCOPE_API_KEY=your_key
MODELSCOPE_BASE_URL=https://api-inference.modelscope.ai/v1
MODELSCOPE_MODEL=Qwen-Ambassador/Qwen3.8-Omni-Flash
```

Install the frontend and backend dependencies:

```powershell
npm install
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```

Run the two development servers in separate terminals:

```powershell
npm run dev
```

```powershell
uvicorn backend.app.main:app --reload --port 8000
```

Open http://localhost:5173. The API health endpoint is http://localhost:8000/api/health.

## Use

Upload a PNG, JPG, or WEBP reference image (up to 10 MB), describe the desired changes, then generate. Projects are saved locally. The workspace allows code edits, saves, preview, follow-up generation, renaming, deletion, and ZIP download. Extract a ZIP and open `index.html` to run the generated static project.

## Security and limitations

The preview runs on the separate backend origin in a sandboxed iframe. The iframe does not receive same-origin access, and its response policy blocks network connections and form submissions. Generated code is still untrusted; inspect it before publishing. This is a local development setup, not a hardened public deployment.

Image understanding uses a live multimodal request to the configured ModelScope model. The API validates file size, MIME and actual image format, pixel dimensions, corrects orientation, composites transparency, resizes with Pillow, and validates the normalized interpretation against Pydantic models. The health endpoint reports only whether a key is present; it does not expose provider model or endpoint settings.

Projects persist the original reference image, structured design specification, generated files, and generation source. The home screen lists recent projects with updated dates and supports reopening, renaming, and confirmed deletion. The editing workspace has a three-panel desktop layout with switchable mobile panels, Monaco editing, per-file dirty indicators, explicit save, refresh, and desktop/mobile viewport controls. Root HTML, CSS, JavaScript, supported text assets, and project assets are listed from the stored project. Binary assets are previewable and downloadable; supported text assets are editable.

Regeneration uses the saved design specification, existing code, local asset paths, and the latest natural-language instruction. Requests limited to visual styling regenerate CSS only. Structural/content changes use the staged HTML/CSS/JavaScript pipeline. Every returned bundle is validated before staged file replacement; failed provider or validation calls leave the previous files in place. The response lists changed file names and identifies the generation source. ZIP export validates the project, includes only supported root files and safe direct assets, checks for credential-like content, and writes a standalone README with local run instructions.

If visual analysis succeeds but ModelScope code generation returns a provider error or timeout, the normal **Generate Website** and regeneration workflow automatically attempts the deterministic local renderer after Qwen fails. It consumes the validated saved specification and instruction, maps its ordered sections, content, component clues, positioning, palette, typography, and available local assets into separate editable HTML/CSS and optional JavaScript files, then validates the complete result before saving. A styling-only request updates CSS while retaining HTML and JavaScript; supported explicit add/remove section instructions are applied to the rendered structure. The workspace and project metadata label this source as `Fallback-generated from design spec` (`fallback-structured-spec`). The provider failure reason is returned to the UI. Existing files remain untouched if both generation and fallback fail. Invalid specifications and unsafe file operations do not trigger fallback. This renderer handles common landing-page structures but is deterministic and cannot infer visual details absent from the saved specification; it does not replace Qwen visual analysis when no valid specification exists.

The preview is served from the FastAPI origin, separate from the Vite application origin. Its iframe uses `sandbox="allow-scripts"` without same-origin, form, popup, or navigation permissions. A response Content Security Policy further blocks network connections, forms, objects, and unapproved inline scripts. A nonce-protected bridge reports preview readiness, JavaScript errors, unhandled rejections, and policy violations to the workspace. Preview execution remains untrusted; review code before publishing. This local development setup is not a hardened public deployment.

### Provider verification (20 Nov 2026)

Using the configured ModelScope endpoint and model, live multimodal calls accepted both a synthetic website screenshot and a synthetic rough pencil sketch. The screenshot was interpreted as “Common Ground — minimal home goods landing” with navigation, hero copy, and a side-by-side collection feature block. The sketch was interpreted as a landing page with a header, two-column hero (text left, image right), and a three-card row. Specs included visible and inferred copy, relative placement/dimensions, spacing, component relationships, responsive intentions, confidence, and uncertain details. Natural-language instructions were included with both uploads; the returned spec retained those requests separately from observations. No user-supplied reference image was present, so verification used synthetic examples only.

Error checks: invalid image bytes returned HTTP 400; a real ModelScope request using an intentionally invalid credential returned a sanitized HTTP 502. The client maps provider rate limits to 429 and timeouts to 504; those image-analysis branches were not separately exercised in this verification.

### Frontend code generation check (20 Nov 2026)

Generation now requests HTML first, CSS against that exact HTML and the same validated spec second, and JavaScript only when custom interactions are needed. Each stage has a bounded output budget, one provider attempt, and at most one targeted repair for malformed or invalid file output. Nothing is written to the project until the full bundle passes validation. HTML structure, local references, CSS (PostCSS), JavaScript (`node --check`), file names/size, and likely credentials are checked before commit.

Provider checks: a small 600-token code request returned ModelScope HTTP 502 `InternalServerError`; the staged screenshot and pencil-spec requests each timed out at the 60-second client limit during HTML generation. An earlier full-project request returned ModelScope/Tengine HTTP 504 after the 150-second client timeout. These failures also occurred with a small request, so request size alone does not explain them. The exact upstream cause is not established. No generated project passed end-to-end validation in this provider session; the screenshot, pencil-sketch, and instruction-based code-generation cases remain blocked by provider failures. Local validator checks passed for valid HTML/CSS/JS and rejection of unsafe paths and malformed CSS/JS.

## Hackathon demo sequence (about 3–5 minutes)

1. Start the frontend and backend in separate terminals using the commands above; confirm `http://localhost:8000/api/health` reports `status: ok`.
2. Upload a screenshot or sketch and enter one specific visual instruction. Run Qwen analysis and confirm the saved reference and section specification appear in the workspace.
3. Generate the website once. If ModelScope code generation fails, confirm the automatic fallback completes and the workspace labels the result as `Fallback-generated from design spec`.
4. Edit a heading in `index.html`, adjust a rule in `styles.css`, save, and refresh the isolated preview. Ask for a small styling regeneration to demonstrate changed-file reporting when Qwen is available.
5. Download the ZIP, extract it, and open `index.html` or run `python -m http.server 8000` in the extracted folder.

The fallback makes code generation demonstrable after successful visual analysis without another paid code-generation retry. If ModelScope visual analysis itself is unavailable, the application reports that error; no offline image-to-spec behavior is claimed. A provider outage is disclosed in the generation result and fallback output is never labeled as Qwen-generated.
