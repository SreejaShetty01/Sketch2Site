# Sketch2Site — AI-Powered Website Generator

> Transforming screenshots and hand-drawn wireframes into editable, responsive website projects using AI.

Sketch2Site is an AI-powered website generation workspace that converts visual references into frontend code. Users can upload an existing website screenshot or a hand-drawn wireframe, describe their desired changes and generate an editable website project.

The application combines multimodal AI using Qwen through the ModelScope API with a React-based development workspace and a FastAPI backend. It supports structured design interpretation, HTML/CSS/JavaScript generation, code editing, live preview, natural-language regeneration and ZIP export.

---

##  Problem

Turning a visual website reference into a working frontend project requires considerable development effort.

Developers often need to manually:

- Analyse website screenshots and identify their layout.
- Interpret hand-drawn wireframes.
- Identify page sections and component relationships.
- Recreate typography, colours, spacing and positioning.
- Write HTML, CSS, and JavaScript.
- Make the generated design responsive.
- Modify the implementation whenever the original design changes.

This process becomes more time-consuming when developers work with rough sketches or incomplete visual references.

Traditional frontend development tools also do not automatically translate visual ideas into editable source code.

Sketch2Site aims to simplify this process by allowing developers to:

- Upload website screenshots or hand-drawn wireframes.
- Convert visual references into structured design specifications.
- Generate editable frontend code.
- Preview generated websites.
- Modify existing projects using natural-language instructions.
- Save and export complete website projects.

The goal is to reduce the effort between visual inspiration and frontend implementation.

---

##  Solution

Sketch2Site combines:

- React and Vite for the interactive frontend workspace.
- FastAPI for backend API development.
- Qwen for multimodal visual understanding and AI-assisted generation.
- ModelScope for accessing the Qwen inference API.
- Pillow for image preprocessing and validation.
- Pydantic for structured data validation.
- Monaco Editor for editing generated source code.
- SQLite for project metadata persistence.
- Local filesystem storage for generated projects.
- Python ZIP utilities for project export.

The application separates visual analysis from frontend code generation using a structured design specification.

This makes the generation process more manageable and allows previously interpreted designs to be reused during regeneration.

---

##  Features

### Screenshot-to-Website

Users can upload an existing website screenshot and use it as a visual reference for generating a frontend implementation.

The system analyses:

- Page structure and sections.
- Navigation and header elements.
- Text and headings.
- Images and content blocks.
- Colour palettes and typography.
- Relative positioning and spacing.
- Component relationships.

### Sketch-to-Website

Sketch2Site also supports rough hand-drawn wireframes.

The multimodal model interprets the visual structure and identifies possible website sections and component relationships.

This allows developers to start with an early design idea instead of requiring a completed website screenshot.

### AI-Powered Design Understanding

Qwen analyses the uploaded reference image through the ModelScope API.

The application converts the model's interpretation into a structured design specification containing:

- Ordered page sections.
- Visible and inferred content.
- Layout and positioning information.
- Component clues.
- Colour and typography information.
- Responsive design intentions.
- Confidence and uncertain details.

Pydantic validation ensures that the normalized interpretation follows the expected structure before it moves into code generation.

### AI Website Code Generation

The validated design specification is used to generate an editable frontend project.

The generation pipeline follows a staged approach:

1. Generate HTML structure.
2. Generate CSS against the generated HTML and validated specification.
3. Generate JavaScript only when custom interactions are required.

The generated files are validated before being saved to the project.

### Integrated Code Editor

Sketch2Site integrates Monaco Editor to provide an editable development environment.

Users can:

- Edit HTML files.
- Modify CSS styles.
- Update JavaScript.
- Edit supported text assets.
- Switch between project files.
- Identify unsaved changes through dirty indicators.
- Save changes explicitly.

### Live Website Preview

Generated websites can be previewed inside the workspace.

The preview supports:

- Desktop viewport.
- Mobile viewport.
- Preview refresh.
- JavaScript error reporting.
- Preview readiness monitoring.
- Content Security Policy violation reporting.

The preview runs in an isolated sandboxed iframe served from the separate FastAPI backend origin.

### Natural-Language Regeneration

Users can describe changes using ordinary language instead of manually modifying every part of the generated website.

Examples:

- Change the primary colour to blue.
- Increase spacing between sections.
- Add a testimonials section.
- Remove the pricing section.
- Modify the hero layout.
- Update the website content.

The regeneration process uses the saved design specification, existing code, available local assets and the latest natural-language instruction.

Styling-only requests regenerate CSS while retaining the existing HTML and JavaScript.

Structural or content changes use the staged HTML/CSS/JavaScript pipeline.

### Automatic Fallback Generation

One of the important features of Sketch2Site is its deterministic local fallback renderer.

If visual analysis succeeds but ModelScope code generation fails because of a provider error or timeout, the application automatically attempts local code generation using the validated saved design specification.

The fallback renderer maps:

- Ordered sections.
- Content and headings.
- Component clues.
- Positioning.
- Colour palettes.
- Typography.
- Available local assets.

It generates editable HTML and CSS, with optional JavaScript.

The workspace identifies this output as:

`Fallback-generated from design spec`

The fallback is not labelled as Qwen-generated code.

It supports common landing-page structures but cannot infer visual details that are absent from the saved specification.

### Project Management

Projects are maintained locally using SQLite metadata and filesystem storage.

The workspace supports:

- Viewing recent projects.
- Reopening saved projects.
- Renaming projects.
- Deleting projects with confirmation.
- Saving generated files.
- Preserving the original reference image.
- Maintaining the structured design specification.
- Tracking the generation source.

### ZIP Export

Users can download their generated website projects as ZIP archives.

The export process validates the project and includes supported root files and safe direct assets.

It also checks for credential-like content and generates a standalone README containing local execution instructions.

---

##  Architecture

Sketch2Site follows a frontend-backend architecture that separates user interaction, image processing, AI communication, code generation, validation and project persistence.

```text
                ┌──────────────────────────┐
                │          USER            │
                │ Screenshot / Wireframe   │
                └────────────┬─────────────┘
                             │
                             ▼
                ┌──────────────────────────┐
                │       React + Vite       │
                │      Frontend UI         │
                └────────────┬─────────────┘
                             │
                             ▼
                ┌──────────────────────────┐
                │         FastAPI          │
                │       Backend API        │
                └────────────┬─────────────┘
                             │
                             ▼
                ┌──────────────────────────┐
                │    Image Validation      │
                │    Pillow Processing     │
                └────────────┬─────────────┘
                             │
                             ▼
                ┌──────────────────────────┐
                │     Qwen Multimodal      │
                │      ModelScope API      │
                └────────────┬─────────────┘
                             │
                             ▼
                ┌──────────────────────────┐
                │   Design Specification   │
                │   Pydantic Validation    │
                └────────────┬─────────────┘
                             │
                             ▼
                ┌──────────────────────────┐
                │     Code Generation      │
                │       HTML / CSS         │
                │       JavaScript         │
                └────────────┬─────────────┘
                             │
                    ┌────────┴────────┐
                    │                 │
                    ▼                 ▼
             ┌────────────┐   ┌──────────────┐
             │    Qwen    │   │ Deterministic│
             │ Generation │   │   Fallback   │
             └──────┬─────┘   └──────┬───────┘
                    │                │
                    └────────┬───────┘
                             │
                             ▼
                ┌──────────────────────────┐
                │    Project Validation    │
                └────────────┬─────────────┘
                             │
                             ▼
                ┌──────────────────────────┐
                │     Project Storage      │
                │    SQLite + Filesystem   │
                └────────────┬─────────────┘
                             │
                    ┌────────┴────────┐
                    │                 │
                    ▼                 ▼
               Live Preview        ZIP Export
```

---

##  SQLite Database and Project Storage

Sketch2Site uses SQLite as its local persistence layer for project metadata.

Generated project files are maintained separately in the local filesystem.

### Database Responsibilities

The persistence layer supports:

- Project metadata.
- Project identifiers.
- Project names.
- Creation and update timestamps.
- Saved design specifications.
- Generation source information.

### Filesystem Responsibilities

Each project maintains its own local directory containing supported project files and associated assets.

Depending on the project, stored information includes:

- Original reference image.
- Structured design specification.
- Generated HTML.
- Generated CSS.
- Generated JavaScript, when applicable.
- Other supported local assets.

### Project Workflow

```text
1. User uploads a reference image
                ↓
2. Image is validated and processed
                ↓
3. Qwen analyses the reference
                ↓
4. Design specification is validated
                ↓
5. Project information is maintained
                ↓
6. Frontend files are generated
                ↓
7. Complete project bundle is validated
                ↓
8. Files are saved to the project directory
                ↓
9. Project metadata is updated in SQLite
                ↓
10. Project can be reopened and edited
```

---

##  How the Sketch2Site Workflow Works

The complete website-generation workflow follows these steps:

```text
1. User uploads a screenshot or wireframe
                    ↓
2. User provides natural-language instructions
                    ↓
3. FastAPI validates the uploaded image
                    ↓
4. Pillow normalizes the image
                    ↓
5. Qwen analyses the visual reference
                    ↓
6. Structured design specification is created
                    ↓
7. Pydantic validates the specification
                    ↓
8. HTML structure is generated
                    ↓
9. CSS is generated against the HTML
                    ↓
10. JavaScript is generated when required
                    ↓
11. Complete bundle undergoes validation
                    ↓
12. Generated project is saved
                    ↓
13. User edits and previews the website
                    ↓
14. User can regenerate or export the project
```

### Regeneration Workflow

```text
1. User opens an existing project
                    ↓
2. User enters a natural-language instruction
                    ↓
3. Saved specification and existing code
   are loaded
                    ↓
4. Request type is identified
                    ↓
          ┌─────────┴──────────┐
          │                    │
          ▼                    ▼
     Styling Change       Structural Change
          │                    │
          ▼                    ▼
      CSS Only          HTML / CSS / JS
          │                    │
          └─────────┬──────────┘
                    │
                    ▼
             Bundle Validation
                    │
                    ▼
              Staged Commit
                    │
                    ▼
             Updated Project
```

If Qwen code generation fails with a supported provider error or timeout, the deterministic fallback renderer attempts generation using the saved validated specification.

Existing project files remain untouched if both generation and fallback fail.

---

## 🛠️ Tech Stack

| Technology | Purpose |
|---|---|
| React | Frontend application |
| Vite | Frontend development and build |
| Monaco Editor | Integrated code editor |
| Lucide | Interface icons |
| Python | Backend application development |
| FastAPI | Backend API development |
| Pydantic | Data validation |
| Pillow | Image processing and normalization |
| Qwen | Multimodal AI and code generation |
| ModelScope API | Qwen model inference |
| SQLite | Project metadata persistence |
| Local Filesystem | Project and asset storage |
| PostCSS | CSS validation |
| Node.js | JavaScript syntax validation |
| Python ZIP | Project export |
| Git & GitHub | Version control |

---

## 📂 Project Structure

```text
Sketch2Site/
│
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── codegen.py
│   │   └── fallback.py
│   │
│   ├── tests/
│   │   └── test_generation.py
│   │
│   └── requirements.txt
│
├── src/
│   ├── App.jsx
│   ├── Workspace.jsx
│   ├── main.jsx
│   ├── styles.css
│   └── workspace.css
│
├── index.html
├── vite.config.js
├── package.json
├── package-lock.json
├── .env.example
├── .gitignore
└── README.md
```

**Note:** The `data/` directory is created locally for application data and generated projects. It is intentionally excluded from the GitHub repository.

---

##  Getting Started

### Prerequisites

Make sure you have installed:

- Node.js 20 or later
- npm
- Python 3.10 or later
- Git
- A ModelScope account with API access to a multimodal model and compatible inference endpoint

### Clone the Repository

```powershell
git clone https://github.com/SreejaShetty01/Sketch2Site.git
```

Move into the project directory:

```powershell
cd Sketch2Site
```

### Environment Configuration

Create your environment file from the example:

```powershell
Copy-Item .env.example .env
```

Open `.env` and add your ModelScope credentials:

```env
MODELSCOPE_API_KEY=your_modelscope_api_key
MODELSCOPE_BASE_URL=https://api-inference.modelscope.ai/v1
MODELSCOPE_MODEL=Qwen-Ambassador/Qwen3.8-Omni-Flash
```

Replace the API key with your own ModelScope credentials.

**Important:** Never commit `.env` or expose API credentials through frontend environment variables.

### Install Frontend Dependencies

```powershell
npm install
```

### Create a Python Virtual Environment

```powershell
python -m venv .venv
```

Activate the virtual environment.

**Windows:**

```powershell
.venv\Scripts\Activate.ps1
```

**macOS / Linux:**

```bash
source .venv/bin/activate
```

### Install Backend Dependencies

```powershell
pip install -r backend/requirements.txt
```

### Run the Application

Sketch2Site requires two development servers.

Open two separate terminals from the repository root.

**Terminal 1 – Frontend**

```powershell
npm run dev
```

**Terminal 2 – Backend**

```powershell
uvicorn backend.app.main:app --reload --port 8000
```

### Access the Application

Frontend:

http://localhost:5173

Backend health endpoint:

http://localhost:8000/api/health

The health endpoint reports whether the required API key is configured. It does not expose the actual credentials or provider configuration.

---

##  Testing and Verification

Sketch2Site was tested across image processing, multimodal interpretation, provider error handling and local code validation.

### Provider Verification

**20 November 2026**

Using the configured ModelScope endpoint and Qwen model, live multimodal requests accepted two synthetic examples:

- A synthetic website screenshot.
- A synthetic rough pencil sketch.

The screenshot was interpreted as a minimal home-goods landing page with navigation, hero content and a collection feature section.

The pencil sketch was interpreted as a landing page with a header, two-column hero and three-card row.

The returned specifications included visible and inferred content, positioning, spacing, component relationships, responsive intentions, confidence and uncertain details.

Natural-language instructions were also included with both uploads.

These checks verified the visual-analysis stage. They did not establish successful end-to-end website generation.

### Error Handling Verification

The following checks were performed:

- Invalid image bytes returned HTTP 400.
- An intentionally invalid ModelScope credential produced a sanitized HTTP 502.
- Provider rate-limit errors are mapped to HTTP 429.
- Provider timeouts are mapped to HTTP 504.

The image-analysis rate-limit and timeout branches were not separately exercised in this verification.

### Frontend Code Generation Check

**20 November 2026**

The generation pipeline was designed to:

1. Request HTML first.
2. Generate CSS against the exact HTML and validated specification.
3. Request JavaScript only when custom interactions are required.

Each generation stage has a bounded output budget, one provider attempt and at most one targeted repair for malformed or invalid output.

Before project files are committed, the complete bundle undergoes validation.

Validation includes:

- HTML structure.
- Local file references.
- CSS validation using PostCSS.
- JavaScript syntax using `node --check`.
- File naming and size checks.
- Credential-like content detection.

### Provider Limitations

During code-generation testing, ModelScope returned HTTP 502 errors and multiple requests timed out.

A small 600-token request returned an HTTP 502 `InternalServerError`.

Screenshot-based and pencil-sketch-based code-generation requests timed out at the 60-second client limit during HTML generation.

An earlier full-project request also encountered a ModelScope/Tengine HTTP 504 after the 150-second client timeout.

The exact upstream cause was not established.

No generated project passed end-to-end validation in that provider session.

Local validator checks passed for valid HTML, CSS and JavaScript, and rejected malformed CSS/JavaScript and unsafe paths.

The deterministic fallback renderer was designed to provide a local generation path after successful visual analysis, without another paid code-generation retry.

---

##  Deployment

Sketch2Site is currently configured as a local development application using separate React/Vite and FastAPI development servers.

The current setup requires:

- A running frontend development server.
- A running backend server.
- ModelScope API credentials.
- Local filesystem access for project storage.

A production deployment would require additional work around hosting, persistent storage, authentication, API security, resource isolation and operational monitoring.

The current local preview security measures should not be treated as a hardened public deployment configuration.

---

##  Security

Sketch2Site handles uploaded images, external model requests and generated source code.

Security practices include:

- Keeping ModelScope API credentials on the backend.
- Storing secrets in environment variables.
- Validating uploaded image size and actual file format.
- Correcting image orientation and normalizing image content.
- Validating design specifications using Pydantic.
- Validating generated HTML, CSS and JavaScript.
- Checking file paths and supported assets.
- Detecting credential-like content during ZIP export.
- Preserving existing project files when generation fails.
- Running previews inside a separate-origin sandboxed iframe.
- Using Content Security Policy restrictions to block network connections and form submissions.

The preview iframe uses `sandbox="allow-scripts"` without same-origin, form, popup or navigation permissions.

A nonce-protected bridge reports preview errors and policy violations to the workspace.

Generated code remains untrusted and should be inspected before publishing.

This is a local development setup, not a hardened public deployment.

---

##  What I Learned

Building Sketch2Site helped me understand:

- Integrating multimodal AI models into real-world applications.
- Working with Qwen through the ModelScope API.
- Building AI-powered image-to-code workflows.
- Processing and validating images using Pillow.
- Designing structured intermediate representations for AI applications.
- Validating model responses using Pydantic.
- Building backend services using FastAPI.
- Integrating React with Python backend services.
- Implementing code editing using Monaco Editor.
- Building isolated website preview environments.
- Designing natural-language regeneration workflows.
- Implementing deterministic fallback generation.
- Validating generated HTML, CSS and JavaScript.
- Managing application projects using SQLite and filesystem storage.
- Handling external API errors and timeouts.
- Building safer project export workflows.
- Separating AI responsibilities from traditional application logic.

---

##  Future Improvements

Possible future improvements include:

- Improved visual similarity between reference images and generated websites.
- Better interpretation of complex website layouts.
- More accurate responsive design generation.
- Support for additional frontend frameworks.
- Improved image and asset extraction.
- Reusable component generation.
- More advanced natural-language editing.
- Better consistency across repeated regeneration requests.
- Automated visual comparison between reference and generated websites.
- More comprehensive end-to-end testing.
- Production-grade deployment and security.
- Improved provider reliability and generation performance.

---

## 🔗 Links

### GitHub Repository

[Sketch2Site – GitHub](https://github.com/SreejaShetty01/Sketch2Site)

### Medium Article

[https://medium.com/@SreejaShetty/from-qwen-vision-to-sketch2site-engineering-an-ai-powered-website-generator-d59da7fcad27]


If you find Sketch2Site interesting, feel free to explore the repository and learn more about the implementation.

*From a visual idea to an editable website — making frontend development more accessible with AI.*
