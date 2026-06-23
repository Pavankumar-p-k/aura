"""Phase 6G — SVG Diagram Engine

Generates deterministic SVG diagrams for concepts.
No LLM dependency — pure Python SVG generation.

Diagram types:
  - workflow:     step-by-step process flow
  - lifecycle:    state transitions (circular/stepped)
  - hierarchy:    tree structure of related concepts
  - architecture: layered system stack

Classification is rule-based on concept name/description keywords.
"""
import uuid, math
from typing import Optional

from database import SessionLocal
from models import Concept, GraphVersion, ConceptDependency

SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")

# ── Diagram type classification keywords ──────────────────────────
WORKFLOW_KW = {"process", "flow", "pipeline", "stage", "step", "authentication",
               "gateway", "request", "response", "pipeline", "workflow"}
LIFECYCLE_KW = {"state", "lifecycle", "transition", "scheduling", "switch",
                "ready", "running", "waiting", "blocked", "terminated"}
HIERARCHY_KW = {"hierarchy", "structure", "tree", "classification", "type",
                "kind", "category", "component"}
ARCHITECTURE_KW = {"architecture", "memory", "layer", "level", "cache",
                   "stack", "tier", "physical", "virtual"}

# ── Color palette (dark theme, matching AURA UI) ──────────────────
COLORS = {
    "bg": "#0f172a",
    "node": "#1e293b",
    "node_border": "#334155",
    "text": "#e2e8f0",
    "muted": "#64748b",
    "accent": "#6366f1",
    "accent2": "#8b5cf6",
    "green": "#10b981",
    "yellow": "#f59e0b",
    "red": "#ef4444",
    "cyan": "#06b6d4",
    "arrow": "#475569",
}

# ── Diagram type classification ───────────────────────────────────

def _classify(concept_name: str, description: str = "") -> str:
    name_lower = concept_name.lower()
    desc_lower = description.lower()
    if any(kw in name_lower or kw in desc_lower for kw in LIFECYCLE_KW):
        return "lifecycle"
    if any(kw in name_lower or kw in desc_lower for kw in WORKFLOW_KW):
        return "workflow"
    if any(kw in name_lower or kw in desc_lower for kw in ARCHITECTURE_KW):
        return "architecture"
    if any(kw in name_lower or kw in desc_lower for kw in HIERARCHY_KW):
        return "hierarchy"
    return "hierarchy"  # default


# ── SVG helpers ───────────────────────────────────────────────────

def _arrow_def() -> str:
    return '''<defs>
    <marker id="arrow" markerWidth="10" markerHeight="7" refX="10" refY="3.5" orient="auto">
      <polygon points="0 0, 10 3.5, 0 7" fill="#475569" />
    </marker>
  </defs>'''


def _box(x: float, y: float, w: float, h: float, label: str,
         color: str = "accent", sub: str = "") -> str:
    fill = COLORS.get(color, COLORS["accent"])
    lines = _wrap_text(label, int(w / 7.5))
    line_h = 16
    total_text_h = len(lines) * line_h
    text_y = y + (h - total_text_h) / 2 + 12
    sub_line = ""
    if sub:
        sub_line = f'<text x="{x + w/2}" y="{y + h - 8}" fill="{COLORS["muted"]}" font-size="10" text-anchor="middle">{sub}</text>'
    text_lines = ""
    for i, line in enumerate(lines):
        text_lines += f'<text x="{x + w/2}" y="{text_y + i * line_h}" fill="{COLORS["text"]}" font-size="13" text-anchor="middle" font-family="system-ui">{line}</text>'
    return f'''<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{COLORS["node"]}" stroke="{fill}" stroke-width="1.5" />
    {text_lines}
    {sub_line}'''


def _arrow(x1: float, y1: float, x2: float, y2: float) -> str:
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{COLORS["arrow"]}" stroke-width="2" marker-end="url(#arrow)" />'


def _wrap_text(text: str, max_chars: int) -> list:
    words = text.split()
    lines = []
    current = ""
    for w in words:
        if len(current) + len(w) + 1 <= max_chars:
            current += (" " + w) if current else w
        else:
            if current:
                lines.append(current)
            current = w
    if current:
        lines.append(current)
    return lines if lines else [text]


# ── Diagram generators ────────────────────────────────────────────

def _gen_workflow(concept_name: str, neighbors: list, description: str) -> str:
    """Left-to-right workflow diagram."""
    steps = neighbors[:6]
    if len(steps) < 2:
        steps = [f"Input", concept_name, f"Output"]
    n = len(steps)
    bw, bh = 140, 60
    gap = 40
    total_w = n * bw + (n - 1) * gap + 80
    total_h = bh + 80
    svg_w = max(total_w, 600)
    svg_h = max(total_h, 200)
    start_x = (svg_w - total_w) / 2 + 40

    elements = [_arrow_def()]
    for i, s in enumerate(steps):
        x = start_x + i * (bw + gap)
        y = 40
        elements.append(_box(x, y, bw, bh, s))
        if i < n - 1:
            x2 = start_x + (i + 1) * (bw + gap)
            elements.append(_arrow(x + bw, y + bh / 2, x2, y + bh / 2))

    return _svg(svg_w, svg_h, elements, f"{concept_name} — Workflow")


def _gen_lifecycle(concept_name: str, neighbors: list, description: str) -> str:
    """Circular lifecycle diagram."""
    states = [concept_name] + neighbors[:5]
    states = states[:6]
    n = len(states)
    cx, cy = 280, 200
    radius = 120
    bw, bh = 130, 50

    elements = [_arrow_def()]
    for i, s in enumerate(states):
        angle = 2 * math.pi * i / n - math.pi / 2
        x = cx + radius * math.cos(angle) - bw / 2
        y = cy + radius * math.sin(angle) - bh / 2
        ac = "accent" if i == 0 else "cyan" if i == 1 else "green" if i == 2 else "yellow" if i == 3 else "muted"
        elements.append(_box(x, y, bw, bh, s, color=ac))
        if i < n - 1:
            next_angle = 2 * math.pi * (i + 1) / n - math.pi / 2
            x1 = cx + radius * math.cos(angle) + bw / 2
            y1 = cy + radius * math.sin(angle) + bh / 2
            x2 = cx + radius * math.cos(next_angle) - bw / 2
            y2 = cy + radius * math.sin(next_angle) - bh / 2
            elements.append(_arrow(x1, y1, x2, y2))

    return _svg(560, 400, elements, f"{concept_name} — Lifecycle")


def _gen_hierarchy(concept_name: str, neighbors: list, description: str) -> str:
    """Top-down tree diagram."""
    children = neighbors[:6]
    n = len(children)
    bw, bh = 130, 50
    level_h = 120
    root_y = 40

    total_w = max(n * (bw + 20) + 40, 500)
    svg_w = total_w
    svg_h = root_y + level_h * 2 + 40

    elements = [_arrow_def()]

    # Root
    root_x = (svg_w - bw) / 2
    elements.append(_box(root_x, root_y, bw, bh, concept_name, color="accent"))

    if n == 0:
        child_x = (svg_w - bw) / 2
        elements.append(_box(child_x, root_y + level_h, bw, bh, "Related concepts", color="muted"))
        elements.append(_arrow(root_x + bw / 2, root_y + bh, child_x + bw / 2, root_y + level_h))
    else:
        col_width = svg_w / (n + 1)
        for i, child in enumerate(children):
            cx = col_width * (i + 1) - bw / 2
            cy = root_y + level_h
            elements.append(_box(cx, cy, bw, bh, child, color="cyan"))
            elements.append(_arrow(root_x + bw / 2, root_y + bh, cx + bw / 2, cy))

    return _svg(svg_w, svg_h, elements, f"{concept_name} — Concept Map")


def _gen_architecture(concept_name: str, neighbors: list, description: str) -> str:
    """Stacked layers diagram."""
    layers = [concept_name] + neighbors[:5]
    layers = layers[:6]
    n = len(layers)
    bw, bh = 300, 55
    gap = 4
    total_h = n * (bh + gap) + 80
    svg_w = 540
    svg_h = max(total_h, 300)
    start_x = (svg_w - bw) / 2
    start_y = 40

    colors_cycle = ["accent", "cyan", "green", "yellow", "muted", "accent2"]

    elements = [_arrow_def()]
    for i, layer in enumerate(layers):
        y = start_y + i * (bh + gap)
        ac = colors_cycle[i % len(colors_cycle)]
        elements.append(_box(start_x, y, bw, bh, layer, color=ac))
        if i < n - 1:
            elements.append(_arrow(start_x + bw / 2, y + bh, start_x + bw / 2, y + bh + gap))

    return _svg(svg_w, svg_h, elements, f"{concept_name} — Architecture")


def _svg(w: float, h: float, elements: list, title: str) -> str:
    inner = "\n    ".join(elements)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" height="100%">
  <rect width="{w}" height="{h}" fill="{COLORS["bg"]}" rx="12" />
  <text x="{w / 2}" y="20" fill="{COLORS["text"]}" font-size="14" font-weight="600" text-anchor="middle" font-family="system-ui">{title}</text>
  {inner}
</svg>'''


# ── Main service ──────────────────────────────────────────────────

DIAGRAM_GENERATORS = {
    "workflow": _gen_workflow,
    "lifecycle": _gen_lifecycle,
    "hierarchy": _gen_hierarchy,
    "architecture": _gen_architecture,
}


class DiagramEngine:
    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def generate(self, concept_id: str) -> dict:
        cid = uuid.UUID(concept_id)
        concept = self.db.query(Concept).filter(Concept.id == cid).first()
        if not concept:
            return {"error": "Concept not found"}

        # Get neighbors from graph
        gv = self.db.query(GraphVersion).filter(
            GraphVersion.subject_id == SUBJECT_ID
        ).order_by(GraphVersion.version_number.desc()).first()

        neighbors = []
        seen = set()
        if gv:
            edges = self.db.query(ConceptDependency).filter(
                ConceptDependency.graph_version_id == gv.id,
                ConceptDependency.from_concept_id == cid,
            ).order_by(ConceptDependency.confidence.desc()).limit(12).all()
            for e in edges:
                c = self.db.query(Concept).filter(Concept.id == e.to_concept_id).first()
                if c and c.name not in seen:
                    seen.add(c.name)
                    neighbors.append(c.name)
            if len(neighbors) < 6:
                rev_edges = self.db.query(ConceptDependency).filter(
                    ConceptDependency.graph_version_id == gv.id,
                    ConceptDependency.to_concept_id == cid,
                ).order_by(ConceptDependency.confidence.desc()).limit(12).all()
                for e in rev_edges:
                    c = self.db.query(Concept).filter(Concept.id == e.from_concept_id).first()
                    if c and c.name not in seen:
                        seen.add(c.name)
                        neighbors.append(c.name)
                        if len(neighbors) >= 12:
                            break

        dtype = _classify(concept.name, concept.description or "")

        generator = DIAGRAM_GENERATORS.get(dtype, _gen_hierarchy)
        svg = generator(concept.name, neighbors, concept.description or "")

        return {
            "concept_id": concept_id,
            "concept_name": concept.name,
            "diagram_type": dtype,
            "node_count": 1 + len(neighbors[:6]),
            "edge_count": len(neighbors[:6]),
            "neighbors": neighbors[:12],
            "svg": svg,
        }

    def generate_by_type(self, concept_id: str, diagram_type: str) -> dict:
        cid = uuid.UUID(concept_id)
        concept = self.db.query(Concept).filter(Concept.id == cid).first()
        if not concept:
            return {"error": "Concept not found"}

        if diagram_type not in DIAGRAM_GENERATORS:
            return {"error": f"Unknown diagram type: {diagram_type}. Use: {', '.join(DIAGRAM_GENERATORS.keys())}"}

        gv = self.db.query(GraphVersion).filter(
            GraphVersion.subject_id == SUBJECT_ID
        ).order_by(GraphVersion.version_number.desc()).first()

        neighbors = []
        seen = set()
        if gv:
            edges = self.db.query(ConceptDependency).filter(
                ConceptDependency.graph_version_id == gv.id,
                ConceptDependency.from_concept_id == cid,
            ).order_by(ConceptDependency.confidence.desc()).limit(12).all()
            for e in edges:
                c = self.db.query(Concept).filter(Concept.id == e.to_concept_id).first()
                if c and c.name not in seen:
                    seen.add(c.name)
                    neighbors.append(c.name)
            if len(neighbors) < 6:
                rev_edges = self.db.query(ConceptDependency).filter(
                    ConceptDependency.graph_version_id == gv.id,
                    ConceptDependency.to_concept_id == cid,
                ).order_by(ConceptDependency.confidence.desc()).limit(12).all()
                for e in rev_edges:
                    c = self.db.query(Concept).filter(Concept.id == e.from_concept_id).first()
                    if c and c.name not in seen:
                        seen.add(c.name)
                        neighbors.append(c.name)
                        if len(neighbors) >= 12:
                            break

        generator = DIAGRAM_GENERATORS[diagram_type]
        svg = generator(concept.name, neighbors, concept.description or "")

        return {
            "concept_id": concept_id,
            "concept_name": concept.name,
            "diagram_type": diagram_type,
            "neighbors": neighbors[:12],
            "svg": svg,
        }
