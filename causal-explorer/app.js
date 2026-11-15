const $ = (id) => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";
const subsystemColors = ["#5eead4", "#71a7ff", "#fbbf24", "#5dc4e8", "#f59e73", "#c9a3ff", "#84d68f", "#f19ac2", "#d6bb74", "#8db6ad"];

const state = {
  atlas: null,
  nodes: new Map(),
  relations: new Map(),
  subsystems: new Map(),
  expanded: new Set(),
  selected: null,
  view: "context",
  pathNodes: null,
  scale: 1,
  tx: 24,
  ty: 24,
  dragging: false,
  dragOrigin: null,
  positions: new Map(),
  visibleRelations: [],
};

const esc = (value = "") => String(value).replace(/[&<>'"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"}[c]));
const human = (value = "") => String(value).replaceAll("_", " ").replace(/\b\w/g, c => c.toUpperCase());
const unique = (items) => [...new Set(items.filter(Boolean))].sort((a, b) => String(a).localeCompare(String(b)));
const statusClass = status => status === "behaviorally_tested" ? "good" : status === "omitted" || status === "planned" ? "omitted" : status === "provisional" || status === "unverified" ? "warn" : "";

async function init() {
  try {
    if (window.MODEL_ATLAS) {
      state.atlas = window.MODEL_ATLAS;
    } else {
      let response;
      for (const url of ["./model_atlas.json", "../output/model_atlas.json"]) {
        response = await fetch(url, {cache: "no-store"});
        if (response.ok) break;
      }
      if (!response?.ok) throw new Error(`Atlas request failed (${response?.status || "unavailable"})`);
      state.atlas = await response.json();
    }
    state.atlas.nodes.forEach(n => state.nodes.set(n.id, n));
    state.atlas.relations.forEach(r => state.relations.set(r.id, r));
    state.atlas.subsystems.forEach((s, index) => {
      s.color = subsystemColors[index % subsystemColors.length];
      state.subsystems.set(s.id, s);
    });
    buildNavigation();
    buildFilters();
    bindControls();
    $("schemaVersion").textContent = `schema ${state.atlas.schema_version || state.atlas.version}`;
    $("atlasCounts").textContent = `${state.atlas.subsystems.length} systems · ${state.atlas.nodes.length} nodes · ${state.atlas.relations.filter(r => r.implementation_status === "implemented").length} contract-checked · ${state.atlas.relations.filter(r => r.implementation_status === "declared").length} declared relations · ${(state.atlas.coverage.known_gaps || []).length} known gaps`;
    render();
  } catch (error) {
    $("graphEmpty").hidden = false;
    $("graphEmpty").innerHTML = `<strong>Could not load the standalone atlas.</strong><span>${esc(error.message)}. Run <code>python -m backend.export_model_atlas</code>, then serve the repository root.</span>`;
    $("graphSummary").textContent = "Atlas unavailable";
  }
}

function buildNavigation() {
  const counts = new Map(state.atlas.subsystems.map(s => [s.id, 0]));
  state.atlas.nodes.forEach(n => counts.set(n.subsystem, (counts.get(n.subsystem) || 0) + 1));
  $("subsystemNav").innerHTML = state.atlas.subsystems.map(s => `
    <button class="subsystem-button" data-subsystem="${esc(s.id)}" style="--subsystem-color:${s.color}" aria-pressed="false">
      <span class="dot"></span><strong>${esc(s.label)}</strong><small>${counts.get(s.id)}</small>
    </button>`).join("");
  $("subsystemNav").addEventListener("click", event => {
    const button = event.target.closest("[data-subsystem]");
    if (!button) return;
    const id = button.dataset.subsystem;
    if (event.shiftKey) {
      state.expanded.has(id) ? state.expanded.delete(id) : state.expanded.add(id);
    } else {
      state.expanded = state.expanded.size === 1 && state.expanded.has(id) ? new Set() : new Set([id]);
    }
    state.selected = {type: "subsystem", id};
    state.pathNodes = null;
    state.view = "context";
    syncViewButtons();
    render();
    inspectSubsystem(id);
  });
}

function fillSelect(id, values) {
  const select = $(id);
  values.forEach(value => select.insertAdjacentHTML("beforeend", `<option value="${esc(value)}">${esc(human(value))}</option>`));
}

function buildFilters() {
  fillSelect("semanticFilter", unique(state.atlas.nodes.map(n => n.semantic_type)));
  fillSelect("relationFilter", unique(state.atlas.relations.map(r => r.relation_type)));
  fillSelect("timescaleFilter", unique(state.atlas.relations.map(r => r.timing?.timescale)));
  $("nodeOptions").innerHTML = state.atlas.nodes.map(n => `<option value="${esc(n.id)}">${esc(n.name || n.label)}</option>`).join("");
}

function bindControls() {
  $("collapseAll").addEventListener("click", () => {
    state.expanded.clear(); state.selected = null; state.pathNodes = null; state.view = "context";
    syncViewButtons(); render(); clearInspector();
  });
  document.querySelectorAll(".view-button[data-view]").forEach(button => button.addEventListener("click", () => {
    state.view = button.dataset.view; state.pathNodes = null; syncViewButtons(); render();
  }));
  $("pathToggle").addEventListener("click", () => {
    $("pathControls").hidden = !$("pathControls").hidden;
    $("pathToggle").classList.toggle("active", !$("pathControls").hidden);
    if (!$("pathControls").hidden && state.selected?.type === "node") $("pathFrom").value = state.selected.id;
  });
  $("showPath").addEventListener("click", showPath);
  ["semanticFilter","relationFilter","signFilter","timescaleFilter","determinismFilter","scopeFilter","implementationFilter","verificationFilter","feedbackFilter","statusOverlay","omissionOverlay"].forEach(id => $(id).addEventListener("change", render));
  $("clearFilters").addEventListener("click", () => {
    ["semanticFilter","relationFilter","signFilter","timescaleFilter","determinismFilter","scopeFilter","implementationFilter","verificationFilter"].forEach(id => $(id).value = "");
    $("feedbackFilter").checked = false; render();
  });
  $("searchInput").addEventListener("input", updateSearch);
  $("searchInput").addEventListener("keydown", event => { if (event.key === "Escape") closeSearch(); });
  document.addEventListener("keydown", event => {
    if (event.key === "/" && !/input|select|textarea/i.test(document.activeElement.tagName)) { event.preventDefault(); $("searchInput").focus(); }
    if (event.key === "Escape") closeSearch();
  });
  document.addEventListener("click", event => { if (!event.target.closest(".search-wrap")) closeSearch(); });
  $("searchResults").addEventListener("click", event => {
    const button = event.target.closest("[data-node]"); if (!button) return; selectNode(button.dataset.node); closeSearch();
  });
  $("zoomIn").addEventListener("click", () => zoomBy(1.18));
  $("zoomOut").addEventListener("click", () => zoomBy(.84));
  $("resetView").addEventListener("click", fitGraph);
  bindPanZoom();
  $("inspector").addEventListener("click", event => {
    const relation = event.target.closest("[data-relation]");
    const node = event.target.closest("[data-inspect-node]");
    if (relation) selectRelation(relation.dataset.relation);
    if (node) selectNode(node.dataset.inspectNode);
  });
}

function syncViewButtons() {
  document.querySelectorAll(".view-button[data-view]").forEach(b => b.classList.toggle("active", b.dataset.view === state.view));
}

function updateSearch() {
  const query = $("searchInput").value.trim().toLowerCase();
  if (!query) return closeSearch();
  const score = node => {
    const fields = [node.name, node.label, node.id, node.description, node.real_world_analogue, node.subsystem, node.output_field, ...(node.aliases || []), ...(node.implementation_references || []).flatMap(r => [r.symbol, r.path])].filter(Boolean).map(String);
    return Math.max(...fields.map((field, index) => field.toLowerCase() === query ? 100 - index : field.toLowerCase().startsWith(query) ? 60 - index : field.toLowerCase().includes(query) ? 25 - index : 0));
  };
  const matches = state.atlas.nodes.map(node => ({node, score: score(node)})).filter(x => x.score > 0).sort((a,b) => b.score-a.score || a.node.name.localeCompare(b.node.name)).slice(0, 9);
  $("searchResults").hidden = false;
  $("searchResults").innerHTML = matches.length ? matches.map(({node}) => `<button class="search-result" data-node="${esc(node.id)}"><strong>${esc(node.name || node.label)}</strong><span>${esc(node.id)} · ${esc(state.subsystems.get(node.subsystem)?.label || node.subsystem)}</span></button>`).join("") : `<div class="search-result"><strong>No matching model claims</strong><span>Try a field, subsystem, scientific term, or source symbol.</span></div>`;
}
function closeSearch() { $("searchResults").hidden = true; }

function filterValues() {
  return {
    semantic: $("semanticFilter").value,
    relation: $("relationFilter").value,
    sign: $("signFilter").value,
    timescale: $("timescaleFilter").value,
    determinism: $("determinismFilter").value,
    scope: $("scopeFilter").value,
    implementation: $("implementationFilter").value,
    verification: $("verificationFilter").value,
    feedback: $("feedbackFilter").checked,
  };
}

function filteredModel() {
  const filters = filterValues();
  const activeCount = Object.values(filters).filter(Boolean).length;
  $("filterCount").textContent = activeCount ? `· ${activeCount}` : "";
  let nodes;
  let relations;
  if (!state.expanded.size && !state.pathNodes) {
    nodes = state.atlas.subsystems.map(s => ({id: `subsys:${s.id}`, name: s.label, subsystem: s.id, semantic_type: "subsystem", verification_status: "contract_verified", _subsystem: true}));
    relations = state.atlas.subsystem_relations.map(([source, target], index) => ({id:`subrel.${index}.${source}.${target}`, source_id:`subsys:${source}`, target_id:`subsys:${target}`, relation_type:"summary", sign:"none", causal_scope:"aggregate", implementation_status:"implemented", verification_status:"contract_verified", description:"Derived from the stage contracts: the target stage reads at least one field this subsystem produces."}));
    return {nodes, relations, gates: [], modifiers: []};
  }
  const allowedSubsystems = state.expanded.size ? state.expanded : new Set(state.atlas.subsystems.map(s => s.id));
  nodes = state.atlas.nodes.filter(n => allowedSubsystems.has(n.subsystem));
  relations = state.atlas.relations.filter(r => state.nodes.has(r.source_id) && state.nodes.has(r.target_id));
  if (!$("omissionOverlay").checked) relations = relations.filter(r => r.implementation_status !== "omitted" && r.implementation_status !== "planned");

  if (state.pathNodes) {
    nodes = nodes.filter(n => state.pathNodes.has(n.id));
    relations = relations.filter(r => state.pathNodes.has(r.source_id) && state.pathNodes.has(r.target_id));
  } else if (state.selected?.type === "node" && state.view !== "context") {
    const [direction, depthText] = state.view.split("-");
    const ids = neighborhood(state.selected.id, direction, Number(depthText), relations);
    nodes = state.atlas.nodes.filter(n => ids.has(n.id));
    relations = relations.filter(r => ids.has(r.source_id) && ids.has(r.target_id));
  }

  if (filters.semantic) nodes = nodes.filter(n => n.semantic_type === filters.semantic);
  if (filters.implementation) nodes = nodes.filter(n => n.implementation_status === filters.implementation);
  if (filters.verification) nodes = nodes.filter(n => n.verification_status === filters.verification);
  if (filters.feedback) {
    const ids = new Set(state.atlas.feedback_loops.flatMap(loop => loop.node_ids));
    nodes = nodes.filter(n => ids.has(n.id));
  }
  const nodeIds = new Set(nodes.map(n => n.id));
  relations = relations.filter(r => nodeIds.has(r.source_id) && nodeIds.has(r.target_id));
  if (filters.relation) relations = relations.filter(r => r.relation_type === filters.relation);
  if (filters.sign) relations = relations.filter(r => r.sign === filters.sign);
  if (filters.timescale) relations = relations.filter(r => r.timing?.timescale === filters.timescale);
  if (filters.determinism) relations = relations.filter(r => r.uncertainty?.execution === filters.determinism);
  if (filters.scope) relations = relations.filter(r => r.causal_scope === filters.scope);
  if (filters.implementation) relations = relations.filter(r => r.implementation_status === filters.implementation);
  if (filters.verification) relations = relations.filter(r => r.verification_status === filters.verification);
  const used = new Set(relations.flatMap(r => [r.source_id, r.target_id]));
  if (Object.values(filters).some(Boolean)) nodes = nodes.filter(n => used.has(n.id) || n.id === state.selected?.id);
  const gates = (state.atlas.gates || []).filter(g => nodeIds.has(g.target_id) && g.inputs.every(id => nodeIds.has(id)) && ($("omissionOverlay").checked || g.implementation_status !== "omitted"));
  const relationIds = new Set(relations.map(r => r.id));
  const modifiers = (state.atlas.modifiers || []).filter(m => nodeIds.has(m.variable_id) && relationIds.has(m.relation_id));
  return {nodes, relations, gates, modifiers};
}

function neighborhood(start, direction, depth, relations) {
  const seen = new Set([start]); let frontier = new Set([start]);
  for (let step = 0; step < depth; step++) {
    const next = new Set();
    relations.forEach(r => {
      if (direction === "upstream" && frontier.has(r.target_id)) next.add(r.source_id);
      if (direction === "downstream" && frontier.has(r.source_id)) next.add(r.target_id);
    });
    next.forEach(id => seen.add(id)); frontier = next;
  }
  return seen;
}

function showPath() {
  const resolve = value => state.nodes.has(value) ? value : state.atlas.nodes.find(n => (n.name || n.label).toLowerCase() === value.trim().toLowerCase())?.id;
  const from = resolve($("pathFrom").value), to = resolve($("pathTo").value);
  if (!from || !to) { $("pathMessage").textContent = "Choose two known nodes."; return; }
  const relations = state.atlas.relations.filter(r => $("omissionOverlay").checked || (r.implementation_status !== "omitted" && r.implementation_status !== "planned"));
  const queue = [from], previous = new Map([[from, null]]);
  while (queue.length && !previous.has(to)) {
    const current = queue.shift();
    relations.filter(r => r.source_id === current).forEach(r => { if (!previous.has(r.target_id)) { previous.set(r.target_id, current); queue.push(r.target_id); } });
  }
  if (!previous.has(to)) { $("pathMessage").textContent = "No directed path in the current model."; state.pathNodes = null; render(); return; }
  const path = []; for (let at = to; at; at = previous.get(at)) path.unshift(at);
  state.pathNodes = new Set(path); state.expanded = new Set(path.map(id => state.nodes.get(id)?.subsystem).filter(Boolean)); state.view = "context"; syncViewButtons();
  $("pathMessage").textContent = `${path.length - 1} relation${path.length === 2 ? "" : "s"}`; render();
}

function tarjan(ids, edges) {
  let index = 0; const stack = [], onStack = new Set(), indices = new Map(), low = new Map(), components = [];
  const outgoing = new Map(ids.map(id => [id, []])); edges.forEach(e => outgoing.get(e.source_id)?.push(e.target_id));
  function visit(id) {
    indices.set(id, index); low.set(id, index++); stack.push(id); onStack.add(id);
    for (const next of outgoing.get(id) || []) {
      if (!indices.has(next)) { visit(next); low.set(id, Math.min(low.get(id), low.get(next))); }
      else if (onStack.has(next)) low.set(id, Math.min(low.get(id), indices.get(next)));
    }
    if (low.get(id) === indices.get(id)) {
      const component = []; let item; do { item = stack.pop(); onStack.delete(item); component.push(item); } while (item !== id); components.push(component);
    }
  }
  ids.forEach(id => { if (!indices.has(id)) visit(id); }); return components;
}

function layout(nodes, relations, gates) {
  if (nodes.length && nodes.every(node => node._subsystem)) {
    const grid = {
      landscape_foundation: [1, 0], climate: [0, 1], hydrology: [1, 2],
      surface_and_soil: [2, 3], vegetation: [1, 4], agriculture: [1, 5],
      resource_potential: [0, 6], population_geography: [2, 6],
    };
    const positions = new Map();
    nodes.forEach((node, index) => {
      const [column, row] = grid[node.subsystem] || [index % 3, Math.floor(index / 3)];
      positions.set(node.id, {x: 26 + column * 190, y: 24 + row * 82, w: 158, h: 54, node});
    });
    return {positions, edges: relations, width: 590, height: 620};
  }
  const layoutNodes = [...nodes];
  const edges = [...relations];
  gates.forEach(gate => {
    layoutNodes.push({id:`gate:${gate.id}`, name:gate.gate_type, _gate:true, gate});
    gate.inputs.forEach(input => edges.push({source_id:input, target_id:`gate:${gate.id}`, _gateEdge:true}));
    edges.push({source_id:`gate:${gate.id}`, target_id:gate.target_id, _gateEdge:true});
  });
  const ids = layoutNodes.map(n => n.id), comps = tarjan(ids, edges);
  const compOf = new Map(); comps.forEach((comp, i) => comp.forEach(id => compOf.set(id, i)));
  const dagOut = new Map(comps.map((_, i) => [i, new Set()]));
  const indegree = new Map(comps.map((_, i) => [i, 0]));
  edges.forEach(e => { const a=compOf.get(e.source_id), b=compOf.get(e.target_id); if (a !== b && !dagOut.get(a).has(b)) { dagOut.get(a).add(b); indegree.set(b, indegree.get(b)+1); } });
  const queue = [...indegree].filter(([,d]) => d===0).map(([i]) => i), rank = new Map(comps.map((_,i)=>[i,0]));
  while (queue.length) { const c=queue.shift(); dagOut.get(c).forEach(n => { rank.set(n, Math.max(rank.get(n), rank.get(c)+1)); indegree.set(n, indegree.get(n)-1); if (!indegree.get(n)) queue.push(n); }); }
  const columns = new Map(); layoutNodes.forEach(node => { const r=rank.get(compOf.get(node.id)) || 0; if (!columns.has(r)) columns.set(r, []); columns.get(r).push(node); });
  const positions = new Map(); let maxHeight = 0;
  [...columns.entries()].sort((a,b)=>a[0]-b[0]).forEach(([r, items]) => {
    items.sort((a,b) => (a.subsystem || "").localeCompare(b.subsystem || "") || a.name.localeCompare(b.name));
    maxHeight = Math.max(maxHeight, items.length * 88);
    items.forEach((item, i) => positions.set(item.id, {x: 36 + r*214, y: 36 + i*88, w:item._gate?42:158, h:item._gate?42:54, node:item}));
  });
  columns.forEach(items => {
    const offset = (maxHeight - items.length*88)/2;
    items.forEach(item => positions.get(item.id).y += offset);
  });
  return {positions, edges, width: Math.max(420, ([...columns.keys()].length || 1)*214+80), height: Math.max(320,maxHeight+70)};
}

function render() {
  if (!state.atlas) return;
  document.querySelectorAll("[data-subsystem]").forEach(button => { const active=state.expanded.has(button.dataset.subsystem); button.classList.toggle("active", active); button.setAttribute("aria-pressed", active); });
  const model = filteredModel();
  $("graphEmpty").hidden = model.nodes.length > 0;
  const gateTargets = new Map(); model.gates.forEach(g => g.inputs.forEach(input => gateTargets.set(`${input}|${g.target_id}`, g.id)));
  const visibleRelations = model.relations.filter(r => !gateTargets.has(`${r.source_id}|${r.target_id}`) || r.relation_type !== "gates");
  const result = layout(model.nodes, visibleRelations, model.gates);
  state.positions = result.positions; state.visibleRelations = visibleRelations;
  renderEdges(result.positions, visibleRelations);
  renderGateEdges(result.positions, model.gates);
  renderModifiers(result.positions, model.modifiers);
  renderNodes(result.positions);
  $("graphSummary").textContent = `${model.nodes.length} ${model.nodes[0]?._subsystem ? "systems" : "nodes"} · ${visibleRelations.length} relations${model.gates.length ? ` · ${model.gates.length} gates` : ""}`;
  requestAnimationFrame(() => fitGraph(false));
}

function edgePath(a, b) {
  const sx=a.x+a.w, sy=a.y+a.h/2, tx=b.x, ty=b.y+b.h/2;
  if (tx >= sx) { const bend=Math.max(38,(tx-sx)*.45); return `M${sx},${sy} C${sx+bend},${sy} ${tx-bend},${ty} ${tx},${ty}`; }
  const lift=Math.max(52,Math.abs(ty-sy)*.55+35); return `M${sx},${sy} C${sx+55},${sy-lift} ${tx-55},${ty-lift} ${tx},${ty}`;
}

function renderEdges(positions, relations) {
  const layer=$("edgesLayer"); layer.innerHTML="";
  relations.forEach(relation => {
    const a=positions.get(relation.source_id), b=positions.get(relation.target_id); if(!a||!b)return;
    const path=edgePath(a,b), cls=`${relation.sign || "none"} ${relation.causal_scope === "aggregate" ? "aggregate" : ""} ${relation.implementation_status === "omitted" ? "omitted" : ""}`;
    const visible=document.createElementNS(NS,"path"); visible.setAttribute("d",path); visible.setAttribute("class",`graph-edge ${cls} ${state.selected?.type==="relation"&&state.selected.id===relation.id?"selected":""}`);
    const hit=document.createElementNS(NS,"path"); hit.setAttribute("d",path); hit.setAttribute("class","edge-hit"); hit.setAttribute("tabindex","0"); hit.setAttribute("aria-label",`${state.nodes.get(relation.source_id)?.name || relation.source_id} ${relation.relation_type} ${state.nodes.get(relation.target_id)?.name || relation.target_id}`);
    const choose=()=>selectRelation(relation.id); hit.addEventListener("click",choose); hit.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" ")choose();});
    layer.append(visible,hit);
    if (!relation.id.startsWith("subrel.") && (relations.length < 55 || relation.implementation_status === "omitted")) {
      const label=document.createElementNS(NS,"text"); label.setAttribute("x",(a.x+a.w+b.x)/2); label.setAttribute("y",(a.y+a.h/2+b.y+b.h/2)/2-6); label.setAttribute("class","edge-label"); label.textContent=relation.implementation_status === "omitted" ? "NOT IMPLEMENTED" : relation.sign === "positive" ? "+" : relation.sign === "negative" ? "−" : relation.relation_type; layer.append(label);
    }
  });
}

function renderGateEdges(positions, gates) {
  const layer=$("edgesLayer");
  gates.forEach(gate => {
    const gatePos=positions.get(`gate:${gate.id}`), target=positions.get(gate.target_id); if(!gatePos||!target)return;
    const selected=state.selected?.type==="gate"&&state.selected.id===gate.id;
    gate.inputs.forEach(inputId => {
      const input=positions.get(inputId); if(!input)return;
      const path=document.createElementNS(NS,"path"); path.setAttribute("d",edgePath(input,gatePos)); path.setAttribute("class",`gate-edge gate-input ${selected?"selected":""}`); layer.append(path);
      const label=document.createElementNS(NS,"text"); label.setAttribute("x",(input.x+input.w+gatePos.x)/2); label.setAttribute("y",(input.y+input.h/2+gatePos.y+gatePos.h/2)/2-7); label.setAttribute("class","gate-edge-label"); label.textContent="REQUIRED"; layer.append(label);
    });
    const output=document.createElementNS(NS,"path"); output.setAttribute("d",edgePath(gatePos,target)); output.setAttribute("class",`gate-edge gate-output ${selected?"selected":""}`); layer.append(output);
    const label=document.createElementNS(NS,"text"); label.setAttribute("x",(gatePos.x+gatePos.w+target.x)/2); label.setAttribute("y",(gatePos.y+gatePos.h/2+target.y+target.h/2)/2-7); label.setAttribute("class","gate-edge-label output"); label.textContent=gate.gate_type==="AND"?"ALL PASS":gate.gate_type==="OR"?"ANY PASSES":"EXCLUDED"; layer.append(label);
  });
}

function renderModifiers(positions, modifiers) {
  const layer=$("modifierLayer"); layer.innerHTML="";
  modifiers.forEach(modifier => {
    const relation=state.relations.get(modifier.relation_id), source=positions.get(modifier.variable_id), a=positions.get(relation?.source_id), b=positions.get(relation?.target_id); if(!source||!a||!b)return;
    const tx=(a.x+a.w+b.x)/2, ty=(a.y+a.h/2+b.y+b.h/2)/2;
    const path=document.createElementNS(NS,"path"); path.setAttribute("d",`M${source.x+source.w/2},${source.y+source.h} Q${tx},${source.y+source.h+42} ${tx},${ty}`); path.setAttribute("class","modifier-edge"); layer.append(path);
    const label=document.createElementNS(NS,"text"); label.setAttribute("x",tx); label.setAttribute("y",ty-8); label.setAttribute("class","modifier-label"); label.textContent="MODIFIES"; layer.append(label);
  });
}

function renderNodes(positions) {
  const layer=$("nodesLayer"); layer.innerHTML="";
  positions.forEach(pos => {
    const node=pos.node;
    if (node._gate) {
      const group=document.createElementNS(NS,"g"); group.setAttribute("class",`gate ${state.selected?.type==="gate"&&state.selected.id===node.gate.id?"selected":""}`); group.setAttribute("tabindex","0"); group.setAttribute("role","button"); group.setAttribute("aria-label",`${node.name} gate leading to ${state.nodes.get(node.gate.target_id)?.name||node.gate.target_id}`); group.setAttribute("transform",`translate(${pos.x},${pos.y})`);
      const polygon=document.createElementNS(NS,"polygon"); polygon.setAttribute("points",`${pos.w/2},0 ${pos.w},${pos.h/2} ${pos.w/2},${pos.h} 0,${pos.h/2}`);
      const text=document.createElementNS(NS,"text"); text.setAttribute("x",pos.w/2); text.setAttribute("y",pos.h/2+3); text.textContent=node.name; group.append(polygon,text);
      const choose=()=>selectGate(node.gate); group.addEventListener("click",choose); group.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" ")choose();}); layer.append(group); return;
    }
    const group=document.createElementNS(NS,"g");
    const selected=(node._subsystem&&state.selected?.type==="subsystem"&&state.selected.id===node.subsystem)||(state.selected?.type==="node"&&state.selected.id===node.id);
    group.setAttribute("class",`node ${node._subsystem?"subsystem":""} ${selected?"selected":""} ${$("statusOverlay").checked?`status-${node.verification_status}`:""}`);
    group.setAttribute("tabindex","0"); group.setAttribute("role","button"); group.setAttribute("transform",`translate(${pos.x},${pos.y})`); group.setAttribute("aria-label",node.name||node.label);
    const color=state.subsystems.get(node.subsystem)?.color || "#718096";
    group.innerHTML=`<rect width="${pos.w}" height="${pos.h}"></rect><rect class="node-strip" width="4" height="${pos.h-14}" x="0" y="7" rx="2" fill="${color}"></rect><text class="node-title" x="13" y="22">${esc(shorten(node.name||node.label,24))}</text><text class="node-meta" x="13" y="40">${esc(shorten(node._subsystem?`${state.atlas.nodes.filter(n=>n.subsystem===node.subsystem).length} nodes`:node.semantic_type,27))}</text>`;
    const choose=()=>node._subsystem ? chooseSubsystem(node.subsystem) : selectNode(node.id); group.addEventListener("click",choose); group.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" ")choose();}); layer.append(group);
  });
}

function shorten(text, max) { return text.length > max ? text.slice(0,max-1)+"…" : text; }
function chooseSubsystem(id) { state.expanded=new Set([id]); state.selected={type:"subsystem",id}; render(); inspectSubsystem(id); }
function selectNode(id) { const node=state.nodes.get(id); if(!node)return; state.expanded.add(node.subsystem); state.selected={type:"node",id}; state.pathNodes=null; render(); inspectNode(id); }
function selectRelation(id) { const relation=state.relations.get(id); if(!relation)return; state.expanded.add(state.nodes.get(relation.source_id)?.subsystem); state.expanded.add(state.nodes.get(relation.target_id)?.subsystem); state.selected={type:"relation",id}; render(); inspectRelation(id); }
function selectGate(gate) { state.selected={type:"gate",id:gate.id}; render(); inspectGate(gate); }

function applyTransform() { $("viewport").setAttribute("transform",`translate(${state.tx} ${state.ty}) scale(${state.scale})`); }
function fitGraph(animate=true) {
  const svg=$("graph"), values=[...state.positions.values()]; if(!values.length)return;
  const minX=Math.min(...values.map(p=>p.x)), minY=Math.min(...values.map(p=>p.y)), maxX=Math.max(...values.map(p=>p.x+p.w)), maxY=Math.max(...values.map(p=>p.y+p.h));
  const width=svg.clientWidth||700, height=svg.clientHeight||500; state.scale=Math.min(1.15,Math.max(.28,Math.min((width-70)/(maxX-minX||1),(height-70)/(maxY-minY||1)))); state.tx=(width-(maxX-minX)*state.scale)/2-minX*state.scale; state.ty=(height-(maxY-minY)*state.scale)/2-minY*state.scale;
  $("viewport").style.transition=animate?"transform .18s ease":"none"; applyTransform(); setTimeout(()=>$("viewport").style.transition="none",190);
}
function zoomBy(amount, cx=$("graph").clientWidth/2, cy=$("graph").clientHeight/2) { const next=Math.min(2.5,Math.max(.2,state.scale*amount)), ratio=next/state.scale; state.tx=cx-(cx-state.tx)*ratio; state.ty=cy-(cy-state.ty)*ratio; state.scale=next; applyTransform(); }
function bindPanZoom() {
  const svg=$("graph");
  svg.addEventListener("wheel",event=>{event.preventDefault(); const rect=svg.getBoundingClientRect(); zoomBy(event.deltaY<0?1.1:.9,event.clientX-rect.left,event.clientY-rect.top);},{passive:false});
  svg.addEventListener("pointerdown",event=>{ if(event.target.closest(".node,.edge-hit,.gate"))return; state.dragging=true; state.dragOrigin={x:event.clientX-state.tx,y:event.clientY-state.ty}; svg.setPointerCapture(event.pointerId); });
  svg.addEventListener("pointermove",event=>{ if(!state.dragging)return; state.tx=event.clientX-state.dragOrigin.x; state.ty=event.clientY-state.dragOrigin.y; applyTransform(); });
  svg.addEventListener("pointerup",()=>state.dragging=false); svg.addEventListener("pointercancel",()=>state.dragging=false);
}

function badges(item) {
  return `<div class="badges">${[item.semantic_type || item.relation_type || item.gate_type, item.sign && item.sign!=="none"?`${item.sign} sign`:null, item.implementation_status, item.verification_status].filter(Boolean).map(value=>`<span class="badge ${statusClass(value)}">${esc(human(value))}</span>`).join("")}</div>`;
}
function refs(items=[]) { return items.length ? items.map(ref=>`<div class="source-ref"><code>${esc(ref.path)}:${esc(ref.start_line || "?")}</code><span>${esc(ref.module)}.${esc(ref.symbol)}</span></div>`).join("") : `<p>No implementation reference: this item is not executed by the generator.</p>`; }
function coverageText(stageId) { const c=(state.atlas.coverage.stages||{})[stageId]; return c ? `${c.atlas_covered_reads} of ${c.declared_reads} upstream fields this stage reads` : "no stage contract"; }
function tests(items=[]) { return items.length ? `<ul>${items.map(item=>`<li class="test-ref"><code>${esc(item)}</code></li>`).join("")}</ul>` : `<p>No focused behavioral test is attached. Contract verification (a declared, traced data read) is not the same as behavior evidence.</p>`; }
function keyValues(entries) { return `<dl class="key-values">${entries.filter(([,v])=>v!==null&&v!==undefined&&v!=="").map(([k,v])=>`<dt>${esc(k)}</dt><dd>${esc(Array.isArray(v)?v.join(", "):v)}</dd>`).join("")}</dl>`; }
function section(title, content) { return `<section class="inspect-section"><h3>${esc(title)}</h3>${content}</section>`; }
function relationButton(relation, direction) { const other=state.nodes.get(direction==="in"?relation.source_id:relation.target_id); return `<button class="relation-link" data-relation="${esc(relation.id)}"><span>${direction==="in"?"←":"→"} ${esc(other?.name||other?.label||"")}</span><b>${esc(relation.relation_type)}</b></button>`; }
function clearInspector() { $("inspector").innerHTML=`<div class="inspector-empty"><span class="inspector-glyph">↗</span><h2>Select a system, node, or relation</h2><p>The graph carries structure. This panel carries the implementation evidence and limitations behind each claim.</p></div>`; }

function inspectSubsystem(id) {
  const s=state.subsystems.get(id), nodes=state.atlas.nodes.filter(n=>n.subsystem===id), incoming=state.atlas.subsystem_relations.filter(([,t])=>t===id), outgoing=state.atlas.subsystem_relations.filter(([f])=>f===id);
  $("inspector").innerHTML=`<header class="inspect-head"><div class="inspect-kicker"><span>Subsystem</span><span>${nodes.length} nodes</span></div><h2>${esc(s.label)}</h2><p>${esc(s.summary)}</p>${badges({implementation_status:"implemented",verification_status:"contract_verified"})}</header>${section("Model position",keyValues([["Atlas covers",coverageText(s.id)],["Receives from",incoming.map(([f])=>state.subsystems.get(f)?.label)],["Influences",outgoing.map(([,t])=>state.subsystems.get(t)?.label)]]))}${section("Concepts",nodes.map(n=>`<button class="relation-link" data-inspect-node="${esc(n.id)}"><span>${esc(n.name||n.label)}</span><b>${esc(human(n.semantic_type))}</b></button>`).join(""))}${section("Implementation",refs([s.source]))}`;
}

function inspectNode(id) {
  const node=state.nodes.get(id), incoming=state.atlas.relations.filter(r=>r.target_id===id&&r.implementation_status!=="omitted"), outgoing=state.atlas.relations.filter(r=>r.source_id===id&&r.implementation_status!=="omitted");
  const gates=(state.atlas.gates||[]).filter(g=>g.target_id===id||g.inputs.includes(id)), loops=(state.atlas.feedback_loops||[]).filter(l=>l.node_ids.includes(id));
  $("inspector").innerHTML=`<header class="inspect-head"><div class="inspect-kicker"><span>${esc(state.subsystems.get(node.subsystem)?.label||node.subsystem)}</span><span>${esc(node.id)}</span></div><h2>${esc(node.name||node.label)}</h2><p>${esc(node.description||node.real_world_analogue)}</p>${badges(node)}</header>
    ${node.potential_interpretation?section("Interpretation",`<p class="callout">${esc(node.potential_interpretation)}</p>`):""}
    ${section("Definition",keyValues([["Semantic type",human(node.semantic_type)],["Unit",node.unit||"none"],["Output field",node.output_field||"none"],["Layer field",node.field_ref||"none"],["Domain",node.domain?.kind],["Hierarchy",`${state.subsystems.get(node.subsystem)?.label} → ${node.name||node.label}`]]))}
    ${section("Implementation model",`<p>${esc(node.approximation)}</p>`)}
    ${gates.length?section("Conditions & gates",gates.map(g=>`<p><span class="badge warn">${g.gate_type}</span> ${esc(g.condition_semantics)}</p>`).join("")):""}
    ${loops.length?section("Feedback participation",loops.map(l=>`<p class="callout"><strong>${esc(l.label)}</strong><br>${esc(l.description)} <span class="badge omitted">${esc(l.implementation_status)}</span></p>`).join("")):""}
    ${section(`Incoming relations · ${incoming.length}`,incoming.slice(0,18).map(r=>relationButton(r,"in")).join("")||"<p>None.</p>")}
    ${section(`Outgoing relations · ${outgoing.length}`,outgoing.slice(0,18).map(r=>relationButton(r,"out")).join("")||"<p>None.</p>")}
    ${section("Source",refs(node.implementation_references))}
    ${section("Limitations & omissions",node.limitations?.length?`<ul>${node.limitations.map(x=>`<li>${esc(x)}</li>`).join("")}</ul>`:"<p>No item-specific limitation recorded.</p>")}`;
}

function curveSvg(fn) {
  const samples=fn.display_samples||[]; if(samples.length<2)return "";
  const xs=samples.map(p=>p.x), ys=samples.map(p=>p.y), minX=Math.min(...xs), maxX=Math.max(...xs), minY=Math.min(...ys), maxY=Math.max(...ys), px=x=>24+(x-minX)/(maxX-minX||1)*270, py=y=>101-(y-minY)/(maxY-minY||1)*78;
  const points=samples.map(p=>`${px(p.x)},${py(p.y)}`).join(" ");
  return `<svg class="curve" viewBox="0 0 318 128" role="img" aria-label="Sampled response curve"><line class="axis" x1="24" y1="101" x2="300" y2="101"/><line class="axis" x1="24" y1="16" x2="24" y2="101"/><polyline class="curve-line" points="${points}"/><text x="24" y="116">${esc(minX)}</text><text x="282" y="116">${esc(maxX)}</text><text x="7" y="20">${esc(maxY)}</text><text x="7" y="104">${esc(minY)}</text></svg>`;
}
function functionView(fn={}) {
  const mapping=fn.parameters?.mapping;
  const table=mapping?`<table class="mapping"><thead><tr><th>Condition</th><th>Result</th></tr></thead><tbody>${mapping.map(row=>`<tr><td>${esc(row.when)}</td><td>${esc(row.result)}</td></tr>`).join("")}</tbody></table>`:"";
  const parameters=fn.parameters&&!mapping?keyValues(Object.entries(fn.parameters).map(([k,v])=>[human(k),typeof v==="object"?JSON.stringify(v):v])):"";
  return `<p><span class="badge">${esc(human(fn.type||"custom"))}</span></p>${fn.note?`<p>${esc(fn.note)}</p>`:""}${parameters}${curveSvg(fn)}${table}`;
}

function inspectRelation(id) {
  const r=state.relations.get(id), source=state.nodes.get(r.source_id), target=state.nodes.get(r.target_id), modifiers=(state.atlas.modifiers||[]).filter(m=>m.relation_id===id), gates=(state.atlas.gates||[]).filter(g=>g.target_id===r.target_id&&g.inputs.includes(r.source_id));
  $("inspector").innerHTML=`<header class="inspect-head"><div class="inspect-kicker"><span>Causal relation</span><span>${esc(r.id)}</span></div><h2>${esc(source?.name||source?.label)} → ${esc(target?.name||target?.label)}</h2><p>${esc(r.description)}</p>${badges(r)}</header>
    ${r.implementation_status==="omitted"?section("Model boundary",`<p class="callout">This plausible real-world feedback is explicitly absent from the implementation. It is shown only with the omissions overlay.</p>`):""}
    ${section("Claim",keyValues([["Relationship",human(r.relation_type)],["Sign",r.sign],["Causal scope",r.causal_scope],["Abstraction",r.abstraction_level],["Execution",r.uncertainty?.execution],["Event probability",r.uncertainty?.event_probability??"not applicable"],["Timescale",r.timing?.timescale],["Calculation order",r.timing?.calculation_order]]))}
    ${section("Functional form",functionView(r.function))}
    ${gates.length?section("Conditions & gates",gates.map(g=>`<p><span class="badge warn">${g.gate_type}</span> ${esc(g.condition_semantics)}</p>`).join("")):""}
    ${modifiers.length?section("Relation modifiers",modifiers.map(m=>`<p><button class="text-button" data-inspect-node="${esc(m.variable_id)}">${esc(state.nodes.get(m.variable_id)?.name||m.variable_id)}</button><br>${esc(m.effect)}</p>`).join("")):""}
    ${r.summarized_mechanisms?.length?section("Expanded mechanisms",r.summarized_mechanisms.map(mid=>state.relations.has(mid)?relationButton(state.relations.get(mid),"in"):"").join("")):""}
    ${section("Rationale",`<p>${esc(r.rationale)}</p>`)}
    ${section("Implementation evidence",refs(r.implementation_references))}
    ${section("Behavioral evidence",tests(r.evidence_tests))}
    ${r.limitations?.length?section("Limitations",`<ul>${r.limitations.map(x=>`<li>${esc(x)}</li>`).join("")}</ul>`):""}`;
}

function inspectGate(gate) {
  const target=state.nodes.get(gate.target_id);
  const targetName=target?.name||target?.label||gate.target_id;
  const operator=gate.gate_type==="AND"?"AND — both must pass":gate.gate_type==="OR"?"OR — either may pass":"NOT — must be absent";
  const formula=gate.inputs.map((id,index)=>`${index?`<div class="gate-operator">${esc(gate.gate_type)}</div>`:""}<button class="gate-term" data-inspect-node="${esc(id)}">${esc(state.nodes.get(id)?.name||id)}<span>required condition</span></button>`).join("");
  $("inspector").innerHTML=`<header class="inspect-head"><div class="inspect-kicker"><span>Causal gate</span><span>${esc(gate.id)}</span></div><h2>${esc(targetName)}</h2><p>This result is produced only when the gate's condition is satisfied.</p>${badges(gate)}</header>${section("How the gate applies",`<div class="gate-formula"><div class="gate-rule">${esc(operator)}</div>${formula}<div class="gate-arrow">↓</div><button class="gate-result" data-inspect-node="${esc(gate.target_id)}">${esc(targetName)}<span>result</span></button></div><p class="gate-semantics">${esc(gate.condition_semantics)}</p>`)}${section("Implementation evidence",refs(gate.implementation_references))}${section("Behavioral evidence",tests(gate.evidence_tests))}`;
}

init();
