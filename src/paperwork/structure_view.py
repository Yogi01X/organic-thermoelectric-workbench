from __future__ import annotations

import html

from .structures import depiction_for, load_registry, structure_source_label


def _text(value: object) -> str:
    return html.escape("" if value is None else str(value))


def structure_page(entity_id: str | None = None) -> str:
    registry = load_registry()
    all_records = [item for item in registry.get("structures", []) if isinstance(item, dict)]
    records = [item for item in all_records if str(item.get("entity_id", "")) == entity_id] if entity_id else all_records
    cards = []
    for record in records:
        record_id = str(record.get("entity_id", ""))
        depiction = depiction_for(record_id) or {}
        svg = depiction.get("svg") if depiction.get("valid") else ""
        visual = f"<div class='depiction' role='img' aria-label='Machine-readable structure depiction for {_text(record.get('canonical_name'))}'>{svg}</div>" if svg else "<div class='not-encoded'>Not encoded</div>"
        source_label = structure_source_label(record.get("source_type"), record.get("review_status"))
        buttons = (
            f"<button class='verify' data-id='{_text(record_id)}' data-status='verified'>Verify</button> "
            f"<button class='reject' data-id='{_text(record_id)}' data-status='rejected'>Reject</button>"
        )
        selected_class = " selected-card" if entity_id else ""
        cards.append(
            f"<article class='card{selected_class}'><div class='kind'>{_text(record.get('kind', 'structure'))}</div>"
            f"<h2>{_text(record.get('canonical_name'))}</h2><code>{_text(record_id)}</code>{visual}"
            f"<div class='badges'><span class='source'>{_text(source_label)}</span><span class='review'>{_text(record.get('review_status'))}</span></div>"
            f"<div class='smiles'>{_text(record.get('canonical_smiles') or record.get('smiles') or 'not encoded')}</div>"
            f"<p class='note'>{_text(record.get('note', ''))}</p><div class='actions'>{buttons}</div></article>"
        )
    queue = "".join(
        f"<li><code>{_text(item.get('entity_id'))}</code> · {_text(item.get('canonical_name'))} — {_text(item.get('reason'))}</li>"
        for item in registry.get("to_encode", []) if isinstance(item, dict)
    ) or "<li>Nothing queued.</li>"
    if entity_id:
        grid_class = "grid single"
        summary = f"{len(records)} of {len(all_records)} selected records"
        content = "".join(cards) or f"<p class='empty'>No exact structure record matches <code>{_text(entity_id)}</code>. <a href='/structures'>Show all structures</a>.</p>"
    else:
        grid_class = "grid"
        summary = f"{len(records)} curated records"
        content = "".join(cards)
    return f"""<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>
<title>Structure Registry · Organic Thermoelectric Database</title><style>
:root {{ color-scheme:dark; --panel:#172033; --line:#2a3850; --text:#e7edf6; --muted:#94a3b8; --accent:#7dd3fc; --green:#86efac; --amber:#fcd34d; }}
* {{ box-sizing:border-box; }} :where(a,button):focus-visible {{ outline:3px solid var(--accent); outline-offset:3px; }}
body {{ margin:0; background:linear-gradient(135deg,#0b1220,#111827); color:var(--text); font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif; }}
.wrap {{ max-width:1500px; margin:0 auto; padding:28px 24px 60px; }} nav {{ display:flex; gap:10px; flex-wrap:wrap; margin-bottom:20px; }} nav a {{ color:var(--accent); text-decoration:none; border:1px solid var(--line); border-radius:8px; padding:7px 11px; }}
h1 {{ margin:0 0 5px; }} .muted {{ color:var(--muted); }} .summary {{ display:flex; gap:10px; flex-wrap:wrap; margin:18px 0; }} .summary span {{ border:1px solid var(--line); border-radius:999px; padding:6px 10px; color:var(--muted); }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(310px,1fr)); gap:14px; }} .grid.single {{ grid-template-columns:minmax(0,820px); }} .card {{ background:rgba(23,32,51,.94); border:1px solid var(--line); border-radius:14px; padding:15px; }} .card h2 {{ margin:2px 0; font-size:17px; }} code,.smiles {{ color:#c4b5fd; font-family:ui-monospace,monospace; word-break:break-word; font-size:12px; }} .kind {{ color:var(--muted); text-transform:uppercase; letter-spacing:.08em; font-size:11px; }} .depiction {{ height:180px; background:#fff; border-radius:9px; margin:12px 0; display:flex; align-items:center; justify-content:center; overflow:auto; }} .single .depiction {{ height:240px; }} .depiction svg {{ max-width:100%; max-height:100%; }} .not-encoded {{ height:180px; margin:12px 0; border:1px dashed #53627b; border-radius:9px; display:flex; align-items:center; justify-content:center; color:var(--amber); }} .badges {{ display:flex; flex-wrap:wrap; gap:5px; margin:8px 0; }} .badges span {{ border-radius:999px; padding:4px 7px; font-size:11px; border:1px solid #475569; }} .source {{ color:#bae6fd; background:#0c3146; }} .review {{ color:#fde68a; background:#3a2a0b; }} .note {{ color:var(--muted); min-height:40px; }} .actions {{ margin-top:10px; }} button {{ border:0; border-radius:7px; padding:6px 10px; color:#082032; background:var(--green); cursor:pointer; font-weight:600; }} button.reject {{ color:var(--text); background:#475569; }} .queue {{ margin-top:20px; background:rgba(23,32,51,.94); border:1px solid var(--line); border-radius:14px; padding:15px; }} li {{ margin:6px 0; color:#cbd5e1; }} .empty {{ padding:24px; border:1px dashed var(--line); border-radius:12px; }} .empty a {{ color:var(--accent); }}
</style></head><body><main class='wrap'><nav aria-label='Workbench categories'><a href='/workbench'>Overview</a><a href='/'>Add &amp; read</a><a href='/polymers' aria-current='page'>Curate &amp; verify</a><a href='/properties'>Explore &amp; reuse</a><a href='/workbench#machine-learning'>ML outlook</a></nav>
<h1>Structure Registry</h1><div class='muted'>Single source of truth for material repeat units and dopants. SVGs are generated offline; every record retains source type and review state.</div>
<div class='summary'><span>{summary}</span><span>{sum(bool(item.get('smiles')) for item in all_records)} with SMILES</span><span>{sum(item.get('review_status') == 'pending_literature_verification' for item in all_records)} pending literature verification</span><span>{sum(1 for item in all_records if item.get('kind') == 'dopant')} dopants</span></div>
<section class='{grid_class}'>{content}</section><section class='queue'><h2>To encode</h2><ul>{queue}</ul></section></main>
<script>async function review(button) {{ const response=await fetch('/api/structure/review',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{entity_id:button.dataset.id,status:button.dataset.status}})}}); const data=await response.json(); if(!response.ok){{alert(data.error||'Update failed');return;}} location.reload(); }} document.querySelectorAll('button').forEach(button=>button.addEventListener('click',()=>review(button)));</script>
</body></html>"""
