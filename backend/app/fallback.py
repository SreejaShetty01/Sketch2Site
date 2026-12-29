"""Deterministic, spec-driven frontend renderer used when Qwen codegen is unavailable."""
from __future__ import annotations

from copy import deepcopy
from html import escape
import re
from pathlib import Path

from .codegen import validate_project

FALLBACK_SOURCE = "fallback-structured-spec"
DEFAULT_PALETTE = ["#EEF2ED", "#DCE6DA", "#A6B9A5", "#34443A", "#66756B", "#FFFFFF"]
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{3}(?:[0-9a-fA-F]|[0-9a-fA-F]{3}|[0-9a-fA-F]{5})?$")
ADDABLE_SECTIONS = {
    "about": ("About", "text"), "contact": ("Contact", "form"), "faq": ("FAQ", "faq"),
    "feature": ("Features", "cards"), "features": ("Features", "cards"),
    "gallery": ("Gallery", "gallery"), "newsletter": ("Newsletter", "form"),
    "pricing": ("Pricing", "cards"), "portfolio": ("Portfolio", "cards"),
    "process": ("Process", "steps"), "review": ("Testimonials", "cards"),
    "reviews": ("Testimonials", "cards"), "team": ("Team", "cards"),
    "testimonial": ("Testimonials", "cards"), "testimonials": ("Testimonials", "cards"),
}


def safe_color(value: str) -> str | None:
    value = value.strip()
    return value if HEX_COLOR.fullmatch(value) else None


def slug(value: str, index: int) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:48]
    return f"{value or 'section'}-{index + 1}"


def _plain(value) -> str:
    return str(value or "").strip()


def _terms(section: dict) -> str:
    return " ".join(_plain(section.get(key)) for key in ("name", "purpose", "layout", "position", "dimensions", "spacing", "background")) + " " + " ".join(_plain(x) for key in ("components", "relationships", "observations") for x in section.get(key, []))


def _is_header(section: dict) -> bool:
    return bool(re.search(r"\b(nav|navigation|header)\b", _terms(section), re.I))


def _is_footer(section: dict) -> bool:
    return bool(re.search(r"\bfooter\b", _terms(section), re.I))


def _is_decorative(section: dict) -> bool:
    return bool(re.search(r"\b(decorative|watermark|background wordmark|background text)\b", _terms(section), re.I))


def _is_card_grid(section: dict) -> bool:
    return bool(re.search(r"\b(card grid|cards|three-card|grid of cards|tiles|testimonials|gallery|portfolio)\b", _terms(section), re.I))


def _palette(spec: dict, instructions: str) -> list[str]:
    colors = [safe_color(_plain(color)) for color in spec.get("palette", [])]
    colors = [color for color in colors if color]
    colors += [color for color in DEFAULT_PALETTE if color not in colors]
    notes = instructions.lower()
    if re.search(r"\b(sage|green|olive)\b", notes):
        return DEFAULT_PALETTE.copy()
    if re.search(r"\b(warm|earthy|terracotta|earth tones?)\b", notes):
        return ["#F5EEE6", "#E9D8C5", "#C9826C", "#3B332D", "#78695C", "#FFFFFF"]
    if re.search(r"\b(blue|cool tones?|ocean)\b", notes):
        return ["#EEF3F7", "#D9E4EC", "#8BAFC3", "#243B53", "#5B7182", "#FFFFFF"]
    if re.search(r"\b(monochrome|grayscale|black and white)\b", notes):
        return ["#F4F4F2", "#E4E4E0", "#A6A6A1", "#252522", "#666660", "#FFFFFF"]
    return colors[:6]


def _text_items(section: dict) -> list[str]:
    values = section.get("visible_text") or section.get("content") or section.get("inferred_text") or []
    return [_plain(value) for value in values if _plain(value)]


def _image_asset(section: dict, assets: set[str]) -> str | None:
    terms = _terms(section)
    if not re.search(r"\b(image|photo|photograph|illustration|visual|artwork|picture)\b", terms, re.I):
        return None
    images = [path for path in sorted(assets) if path.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"))]
    if not images:
        return None
    mentioned = re.findall(r"(?:assets/)?[A-Za-z0-9._-]+\.(?:png|jpe?g|webp|gif|svg)", terms, re.I)
    for reference in mentioned:
        candidate = reference if reference.startswith("assets/") else f"assets/{reference}"
        if candidate in assets:
            return candidate
    for path in images:
        stem = Path(path).stem.lower()
        if len(stem) > 2 and re.search(rf"\b{re.escape(stem)}\b", terms, re.I):
            return path
    return images[0] if len(images) == 1 else None


def _apply_structural_instruction(spec: dict, instructions: str) -> dict:
    """Apply only explicit add/remove section requests; leave ambiguous copy alone."""
    result = deepcopy(spec)
    sections = result.get("sections") or []
    notes = instructions.lower()
    if re.search(r"\b(remove|delete|hide)\b", notes):
        kept = []
        for section in sections:
            name = _plain(section.get("name"))
            norm = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
            match = bool(norm and norm in re.sub(r"[^a-z0-9]+", " ", notes))
            if not match and re.search(r"\bhero\b", notes):
                match = bool(re.search(r"\bhero\b", name, re.I))
            if not match and re.search(r"\bfooter\b", notes):
                match = _is_footer(section)
            if not match:
                kept.append(section)
        if kept:
            sections = kept
    if re.search(r"\b(add|include|insert)\b", notes):
        for keyword, (label, kind) in ADDABLE_SECTIONS.items():
            if re.search(rf"\b{re.escape(keyword)}\b", notes) and not any(keyword.rstrip("s") in _plain(s.get("name")).lower() for s in sections):
                components = ["form", "input", "button"] if kind == "form" else ["cards"] if kind == "cards" else [kind]
                sections.append({"name": label, "order": len(sections), "purpose": "Section requested by the user.", "layout": "Responsive content area", "components": components, "visible_text": [], "inferred_text": [], "content": []})
                break
    for order, section in enumerate(sections):
        section["order"] = order
    result["sections"] = sections
    return result


def _form_markup(section: dict, items: list[str], section_id: str) -> str:
    fields = []
    lower = " ".join(items).lower()
    if "name" in lower:
        fields.append('<label>Name<input name="name" autocomplete="name" required></label>')
    if "phone" in lower:
        fields.append('<label>Phone<input name="phone" type="tel" autocomplete="tel"></label>')
    email_label = next((x for x in items if "email" in x.lower()), "Email address")
    fields.append(f'<label>{escape(email_label)}<input name="email" type="email" autocomplete="email" required></label>')
    button = next((x for x in reversed(items) if re.search(r"\b(send|submit|join|subscribe|apply|contact)\b", x, re.I)), "Submit")
    return f'<form class="spec-form" id="form-{escape(section_id, quote=True)}">{"".join(fields)}<button type="submit">{escape(button)}</button><p class="form-status" role="status" aria-live="polite"></p></form>'


def _section_markup(section: dict, index: int, section_id: str, assets: set[str], colors: list[str]) -> tuple[str, str, bool]:
    name = _plain(section.get("name")) or f"Section {index + 1}"
    name_html = escape(name)
    terms = _terms(section).lower()
    items = _text_items(section)
    image_asset = _image_asset(section, assets)
    classes = ["design-section", f"section-{index + 1}"]
    card_like = bool(re.search(r"\b(card|panel)\b", name + " " + terms, re.I))
    if (index == 0 or re.search(r"\bhero|headline\b", name + " " + terms, re.I)) and not card_like:
        classes.append("hero-section")
    if _is_card_grid(section):
        classes.append("card-grid-section")
    elif re.search(r"\b(card|info card|panel)\b", terms):
        classes.append("info-card-section")
    if image_asset:
        classes.append("has-image")
    if image_asset and re.search(r"\b(two[- ]column|columns?|beside|side[- ]by[- ]side|left|right)\b", terms):
        classes.append("two-column")
    position_notes = " ".join((_plain(section.get("position")), _plain(section.get("layout")), name)).lower()
    if re.search(r"\b(right|right-aligned|right half)\b", position_notes):
        classes.append("align-right")
    elif re.search(r"\b(center|centered|center-align)\b", position_notes):
        classes.append("align-center")
    if re.search(r"\b(tall|full[- ]height|viewport)\b", terms):
        classes.append("section-tall")
    bg = safe_color(_plain(section.get("background")))
    if not bg and re.search(r"yellow|neon", name + " " + terms, re.I):
        bg = "#F1E975"
    color_rule = f"#{section_id} {{ --section-background: {bg}; }}" if bg else ""
    component_names = " ".join(_plain(c) for c in section.get("components", [])).lower()
    is_form = bool(re.search(r"\b(form|newsletter|contact form|signup)\b", component_names + " " + name.lower()))
    heading_tag = "h1" if "hero-section" in classes else "h2"
    uses_script = False
    image = f'<img class="section-image" src="{escape(image_asset, quote=True)}" alt="{escape(next((x for x in section.get("observations", []) if x), name), quote=True)}">' if image_asset else ""

    if _is_decorative(section):
        text = " ".join(items) or name
        return f'<div class="spec-wordmark" aria-hidden="true">{escape(text)}</div>', color_rule, False

    if is_form:
        heading = items[0] if items else name
        form = _form_markup(section, items, section_id)
        content = f'<div class="section-copy"><p class="section-kicker">{name_html}</p><{heading_tag}>{escape(heading)}</{heading_tag}>{form}</div>'
        uses_script = True
    elif _is_card_grid(section) and items:
        heading = name
        cards = "".join(f'<article class="content-card"><h3>{escape(item)}</h3></article>' for item in items[:12])
        content = f'<div class="section-copy"><p class="section-kicker">{name_html}</p><{heading_tag}>{escape(heading)}</{heading_tag}><div class="content-card-grid">{cards}</div></div>'
    else:
        if not items:
            heading, remaining = name, []
        elif "hero-section" in classes and re.search(r"\bheading\b", component_names) and len(items) > 2:
            cta_index = next((i for i, value in enumerate(items) if re.search(r"(?:→|↗|\b(?:pitch|apply|details|contact|learn more|read more)\b)", value, re.I)), len(items))
            headline_tokens = items[:cta_index]
            heading = " ".join(headline_tokens[:8]) or items[0]
            remaining = items[cta_index:]
        else:
            heading, remaining = items[0], items[1:]
        brand = next((v for v in remaining if re.fullmatch(r".+(?:®|™)", v)), None)
        if brand and re.search(r"\blogo\b", component_names):
            remaining = [v for v in remaining if v != brand]
        paragraphs = "".join(f"<p>{escape(text)}</p>" for text in remaining[:10] if not re.search(r"(?:→|↗)$", text))
        purpose = _plain(section.get("purpose"))
        if not paragraphs and purpose:
            paragraphs = f'<p class="section-purpose">{escape(purpose)}</p>'
        cta = next((v for v in reversed(items) if re.search(r"(?:→|↗|\b(?:pitch|apply|details|contact|learn more|read more)\b)", v, re.I)), None)
        cta_markup = f'<a class="spec-cta" href="#main">{escape(cta)}</a>' if cta else ""
        brand_markup = f'<span class="card-brand">{escape(brand)}</span>' if brand else ""
        copy = f'<div class="section-copy"><p class="section-kicker">{name_html}</p>{brand_markup}<{heading_tag}>{escape(heading)}</{heading_tag}>{paragraphs}{cta_markup}</div>'
        content = copy + image

    return f'<section class="{" ".join(classes)}" id="{escape(section_id, quote=True)}">{content}</section>', color_rule, uses_script


def generate_from_spec(spec: dict, instructions: str = "", assets: set[str] | None = None) -> dict[str, str]:
    """Build section-specific semantic markup from a validated Qwen design specification."""
    sections = spec.get("sections") or []
    if not sections:
        raise ValueError("The saved visual specification has no sections to build.")
    title = _plain(spec.get("title"))[:160] or "Untitled page"
    assets = assets or set()
    colors = _palette(spec, instructions)
    page, surface, accent, ink, muted, white = colors
    notes = (instructions or spec.get("requested_changes") or "").lower()
    density = "compact" if re.search(r"\b(minimal|compact|tight|less spacing)\b", notes) else "spacious" if re.search(r"\b(spacious|more spacing|roomy|generous)\b", notes) else "balanced"
    typography = (str(spec.get("typography", "")) + " " + instructions).lower()
    font = "Georgia, 'Times New Roman', serif" if re.search(r"\b(serif|editorial)\b", typography) else "'Courier New', monospace" if "mono" in typography else "Arial, Helvetica, sans-serif"
    ids = [slug(_plain(section.get("name")) or "section", i) for i, section in enumerate(sections)]
    headers = [(i, section) for i, section in enumerate(sections) if _is_header(section)]
    footers = [(i, section) for i, section in enumerate(sections) if _is_footer(section)]
    nav_html = ""
    if headers:
        section = headers[0][1]
        nav_text = _text_items(section)
        title_lower = title.lower().replace("®", "").strip()
        brand = next((value for value in nav_text if title_lower.split()[0] in value.lower()), title)
        short = [value for value in nav_text if len(value) <= 40 and value != brand]
        long = [value for value in nav_text if len(value) > 40]
        links = []
        targets = [(i, s) for i, s in enumerate(sections) if i not in {j for j, _ in headers} and not _is_decorative(s)]
        for n, label in enumerate(short):
            lower = label.lower()
            match = next((i for i, target in targets if lower in _plain(target.get("name")).lower() or _plain(target.get("name")).lower() in lower), None)
            href = f"#{ids[match]}" if match is not None else "#main"
            cta_class = ' class="nav-cta"' if re.search(r"\b(pitch|apply|contact|start)\b", label, re.I) else ""
            links.append(f'<a{cta_class} href="{escape(href, quote=True)}">{escape(label)}</a>')
        aside = f'<p class="header-note">{escape(" ".join(long))}</p>' if long else ""
        nav_html = f'<header class="site-header" id="{escape(ids[headers[0][0]], quote=True)}"><span class="nav-leading">{escape(short[0]) if short else ""}</span><a class="brand" href="#main">{escape(brand)}</a><nav aria-label="Main navigation">{"".join(links[1:] if len(links) > 1 and short and links[0].find(escape(short[0])) >= 0 else links)}</nav>{aside}</header>'

    blocks, color_rules, needs_script = [], [], False
    visible_ids = {i for i in range(len(sections)) if i not in {j for j, _ in headers + footers}}
    heading_index = next((i for i in visible_ids if not _is_decorative(sections[i])), None)
    for i, section in enumerate(sections):
        if i in {j for j, _ in headers + footers}:
            continue
        if _is_decorative(section):
            blocks.append(f'<div class="spec-wordmark" aria-hidden="true">{escape(" ".join(_text_items(section)) or _plain(section.get("name")))}</div>')
            continue
        html, rule, script = _section_markup(section, i, ids[i], assets, colors)
        # Only the first real content section owns the page-level heading.
        if i == heading_index:
            html = html.replace("<h2>", "<h1>", 1).replace("</h2>", "</h1>", 1)
        blocks.append(html)
        if rule:
            color_rules.append(rule)
        needs_script |= script
    if not blocks:
        raise ValueError("The saved visual specification contains no renderable content sections.")

    footer_html = ""
    if footers:
        idx, footer_section = footers[0]
        items = _text_items(footer_section)
        if items:
            midpoint = max(1, (len(items) + 1) // 2)
            left = " ".join(items[:midpoint]); right = " ".join(items[midpoint:])
            footer_html = f'<footer id="{escape(ids[idx], quote=True)}"><span>{escape(left)}</span><span>{escape(right)}</span></footer>'
        else:
            footer_html = f'<footer id="{escape(ids[idx], quote=True)}">{escape(_plain(footer_section.get("purpose") or title))}</footer>'

    script_tag = '<script src="script.js" defer></script>' if needs_script else ""
    html = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{escape(_plain(spec.get('summary') or title), quote=True)}"><title>{escape(title)}</title>
<link rel="stylesheet" href="styles.css">{script_tag}</head>
<body data-density="{density}"><main id="main">{nav_html}{" ".join(blocks)}</main>{footer_html}</body></html>'''
    css = f'''/* Offline fallback rendered from the saved visual specification. */
:root{{--page:{page};--surface:{surface};--accent:{accent};--ink:{ink};--muted:{muted};--white:{white};--space:{'clamp(1.25rem,4vw,2.5rem)' if density=='compact' else 'clamp(2rem,7vw,5.5rem)'};font-family:{font};color:var(--ink);background:var(--page)}}
*{{box-sizing:border-box}}html{{scroll-behavior:smooth}}body{{margin:0;min-width:320px;background:var(--page);color:var(--ink)}}
.site-header{{min-height:5rem;padding:1rem var(--space);display:grid;grid-template-columns:auto auto 1fr auto;align-items:center;gap:clamp(.7rem,2vw,2rem);background:var(--white)}}
.nav-leading,.header-note{{font-size:.78rem;color:var(--muted)}}.header-note{{max-width:18rem;margin:0;text-align:right;line-height:1.45}}
.brand{{color:var(--ink);font-weight:750;text-decoration:none;white-space:nowrap}}nav{{display:flex;flex-wrap:wrap;justify-content:center;gap:clamp(.5rem,1.8vw,1.4rem)}}nav a,.spec-cta{{color:var(--ink);font-size:.9rem;text-decoration:none}}.nav-cta,.spec-cta{{display:inline-flex;align-items:center;justify-content:center;border-radius:999px;background:var(--ink);color:var(--white);padding:.65rem 1rem}}
.design-section{{position:relative;min-height:15rem;padding:var(--space);display:flex;align-items:center;gap:var(--space);background:var(--section-background,var(--surface));border-bottom:1px solid color-mix(in srgb,var(--ink) 10%,transparent)}}
.hero-section{{min-height:min(72vh,44rem)}}.section-copy{{width:min(100%,58rem)}}.hero-section .section-copy{{max-width:60rem}}.hero-section h1{{font-size:clamp(3rem,9vw,8.5rem);line-height:.92;letter-spacing:-.065em}}
h1,h2{{max-width:18ch;margin:.3em 0;font-size:clamp(1.8rem,4vw,4rem);line-height:1.06;letter-spacing:-.04em}}h3{{font-size:1.15rem;line-height:1.25}}
.section-kicker{{color:var(--muted);text-transform:uppercase;letter-spacing:.12em;font-size:.75rem}}.section-copy p:not(.section-kicker){{max-width:64ch;color:var(--muted);line-height:1.7}}
.align-right{{justify-content:flex-end;text-align:right}}.align-right .section-copy{{margin-left:auto}}.align-center{{justify-content:center;text-align:center}}.section-tall{{min-height:75vh}}
.info-card-section{{width:min(42rem,calc(100% - 2*var(--space)));min-height:26rem;margin:clamp(1rem,5vh,4rem) var(--space);padding:clamp(1.5rem,4vw,3.5rem);border-radius:.2rem;background:var(--section-background,var(--accent));align-items:stretch}}
.card-brand{{display:block;margin-bottom:1rem;font-size:.9rem;font-weight:700}}.card-grid-section{{display:block}}.content-card-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,13rem),1fr));gap:1rem;margin-top:2rem}}
.content-card{{min-height:10rem;padding:1.25rem;background:var(--white);border:1px solid color-mix(in srgb,var(--ink) 12%,transparent);border-radius:.25rem}}.content-card h3{{margin:0}}
.two-column{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}}.two-column .section-copy{{width:auto}}.section-image{{width:min(45%,34rem);max-height:30rem;object-fit:cover;border-radius:.25rem}}
.spec-wordmark{{position:absolute;z-index:0;left:50%;bottom:1rem;transform:translateX(-50%);width:max-content;max-width:100%;overflow:hidden;color:color-mix(in srgb,var(--ink) 8%,transparent);font-size:clamp(6rem,24vw,24rem);font-weight:800;line-height:.7;letter-spacing:-.09em;white-space:nowrap;pointer-events:none}}
.design-section,.site-header,footer{{isolation:isolate}}footer{{display:flex;justify-content:space-between;gap:2rem;padding:1.5rem var(--space);color:var(--muted);font-size:.85rem}}
body[data-density="compact"] .design-section{{min-height:10rem}}.spec-form{{display:grid;gap:1rem;max-width:34rem;margin-top:1.5rem}}.spec-form label{{display:grid;gap:.4rem;color:var(--muted);font-size:.9rem}}.spec-form input{{min-height:2.8rem;padding:.6rem;border:1px solid color-mix(in srgb,var(--ink) 25%,transparent);border-radius:.25rem;background:var(--white);color:var(--ink)}}.spec-form button{{justify-self:start;border:0;border-radius:999px;background:var(--ink);color:var(--white);padding:.7rem 1.2rem;cursor:pointer}}.form-status{{min-height:1.5em}}
@media(max-width:760px){{.site-header{{grid-template-columns:1fr auto;gap:.75rem}}.site-header nav{{grid-column:1/-1;justify-content:flex-start}}.header-note{{grid-column:1/-1;text-align:left}}.design-section,.two-column{{display:flex;flex-direction:column;align-items:stretch}}.hero-section{{min-height:60vh}}.hero-section h1{{font-size:clamp(3rem,15vw,6rem)}}.section-image{{width:100%;max-height:22rem}}.info-card-section{{width:auto;margin:1.25rem;padding:1.5rem}}footer{{flex-direction:column;gap:.5rem}}}}
{chr(10).join(color_rules)}
'''
    files = {"index.html": html, "styles.css": css}
    if needs_script:
        files["script.js"] = """document.querySelectorAll('.spec-form').forEach((form) => {\n  form.addEventListener('submit', (event) => {\n    event.preventDefault();\n    const status = form.querySelector('.form-status');\n    if (status) status.textContent = 'The form is ready to connect to a submission service.';\n  });\n});\n"""
    return files


def _is_style_change(instructions: str) -> bool:
    style = re.search(r"\b(color|colour|palette|background|spacing|spacious|minimal|compact|typography|font|serif|responsive|mobile|contrast|alignment|center|centered|padding|margin|theme|style|styles)\b", instructions, re.I)
    structural = re.search(r"\b(add|include|insert|remove|delete|hide|reorder|rewrite|replace|change the text|change copy|new section|two columns|three columns|grid layout|form fields)\b", instructions, re.I)
    return bool(style and not structural)


def _style_override(spec: dict, instructions: str) -> str:
    page, surface, accent, ink, muted, white = _palette(spec, instructions)
    notes = instructions.lower()
    pad = "clamp(1.5rem, 6vw, 5rem)" if re.search(r"spacious|generous|roomy", notes) else "clamp(1rem, 3vw, 2.25rem)" if re.search(r"minimal|compact|tight", notes) else "clamp(1.25rem, 4vw, 3.5rem)"
    font = "Georgia, 'Times New Roman', serif" if re.search(r"\b(serif|editorial)\b", notes) else "'Courier New', monospace" if "mono" in notes else "Arial, Helvetica, sans-serif"
    text_align = "center" if re.search(r"\b(center|centered|center-align)\b", notes) else "inherit"
    extra = "body, main { box-shadow: none; }\n" if "minimal" in notes else ""
    return f"\n/* Deterministic style update from the saved visual spec and user request. */\n:root {{ --page:{page}; --surface:{surface}; --accent:{accent}; --ink:{ink}; --muted:{muted}; --white:{white}; font-family:{font}; }}\nbody {{ background-color:var(--page); color:var(--ink); }}\nheader, main, section, footer {{ gap:{pad}; }}\nmain {{ padding-block:{pad}; }}\nsection {{ padding-block:{pad}; }}\n.hero-section {{ text-align:{text_align}; }}\nbutton, .button, .btn {{ border-color:var(--accent); }}\n{extra}"


def generate_fallback(spec: dict, instructions: str = "", existing: dict[str, str] | None = None,
                      assets: set[str] | None = None, root: Path | None = None) -> dict[str, str]:
    """Regenerate deterministically; style-only requests retain existing HTML and JS."""
    existing = existing or {}
    assets = assets or set()
    if existing and _is_style_change(instructions):
        if root is None:
            raise ValueError("A project root is required to validate style regeneration.")
        validate_project(existing, root, assets=assets)
        result = dict(existing)
        result["styles.css"] = existing["styles.css"] + _style_override(spec, instructions)
        validate_project(result, root, assets=assets)
        return result
    adjusted = _apply_structural_instruction(spec, instructions)
    result = generate_from_spec(adjusted, instructions, assets)
    if root is not None:
        validate_project(result, root, assets=assets)
    return result
