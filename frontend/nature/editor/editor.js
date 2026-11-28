"use strict";

const $ = (id) => document.getElementById(id);
const api = "/api/species-editor";
const collections = ["species", "resources"];
let snapshot, entries, baseline, published, projected, current;
let selected = new Set();
let changed = new Set();
let view = "form";
let dirty = false;
let projectionStale = false;
let busy = false;
let openSections = new Set();
let fieldDraft;

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content !== undefined) node.textContent = content;
  if (className) node.className = className;
  return node;
}
function button(label, action) {
  const node = element("button", label);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}
function report(message, error = false) {
  $("status").textContent = message;
  $("status").classList.toggle("error", error);
}
function index(catalogue) {
  return new Map(collections.flatMap((group) => catalogue[group].map((record) => [record.id, {group, record}])));
}
function equal(a, b) {
  if (a === b) return true;
  if (!a || !b || typeof a !== "object" || typeof b !== "object" || Array.isArray(a) !== Array.isArray(b)) return false;
  return Object.keys(a).length === Object.keys(b).length &&
    Object.keys(a).every((key) => Object.hasOwn(b, key) && equal(a[key], b[key]));
}
function localized(value) { return value?.nl || value?.en; }
function label(record) { return localized(record?.name) || record?.id; }
function lookup(id) { return entries.get(id)?.record; }
function updateChanged(id) {
  if (equal(lookup(id), baseline.get(id)?.record)) {
    changed.delete(id);
    selected.delete(id);
  } else {
    changed.add(id);
  }
}
function load(state) {
  snapshot = state;
  entries = index(snapshot.draft);
  baseline = index(snapshot.approved);
  published = new Map(state.published.map((item) => [item.Species_ID, item]));
  projected = new Map(state.projected.map((item) => [item.Species_ID, item]));
  changed = new Set();
  for (const id of entries.keys()) updateChanged(id);
  if (!entries.has(current) || recordMode(entries.get(current)) !== catalogueMode) {
    current = recordFilter()[0];
  }
  dirty = false;
  projectionStale = false;
}
function markEdited(ids = [current]) {
  dirty = true;
  projectionStale = true;
  for (const id of ids) updateChanged(id);
  $("previewLink").hidden = true;
  refreshHeader();
  report("Unsaved draft edits");
}
function recordIssues(id) {
  const parts = entries.get(id);
  if (!parts) return [];
  const prefix = parts.group + "." + id;
  return snapshot.issues.filter(({path}) => path === prefix || path.startsWith(prefix + "."));
}
function refreshHeader() {
  const record = lookup(current);
  const existing = baseline.has(current);
  const live = published.has(current);
  $("recordId").textContent = current || "";
  $("recordTitle").textContent = label(record) || "Select a record";
  const approvalState = existing ? (changed.has(current) ? "Draft revision" : "Approved") : "New draft";
  const viewerState = live ? "In published viewer" : "Authoring only in current release";
  $("recordState").textContent = record ? approvalState + " · " + viewerState : "";
  const focusedId = matrixActive?.id;
  $("approve").disabled = busy || !changed.has(focusedId);
  $("approve").checked = selected.has(focusedId);
  $("discard").disabled = busy;
  $("discard").hidden = !changed.has(current);
  $("pending").textContent = changed.size + (changed.size === 1 ? " draft change" : " draft changes");
  $("sync").textContent = snapshot.in_sync ? published.size + " species in Fauna & Flora" : "Approved YAML and viewer JSON differ.";
  $("openRecord").disabled = busy || !lookup(focusedId);
  $("publish").disabled = busy || !selected.size || !snapshot.in_sync;
  $("publish").textContent = "Publish selected (" + selected.size + ")";
  for (const id of ["submission", "save", "validate", "preview", "add"]) $(id).disabled = busy;
}
function selectRecord(id) {
  setCatalogueMode(recordMode(entries.get(id)));
  current = id;
  if (entries.get(id)?.group === "resources" && ["habitat", "dependencies", "graph"].includes(view)) view = "form";
  matrixActive = {id, key: matrixActive?.key};
  matrixAnchor = undefined;
  render();
  const [row, col] = matrixPosition(matrixActive);
  matrixCell(row, col)?.scrollIntoView({block: "nearest", inline: "nearest"});
}
function openRecordPanel(next = view, focus = true) {
  if (!lookup(current) || busy) return;
  view = next;
  if (entries.get(current)?.group === "resources" && ["habitat", "dependencies", "graph"].includes(view)) view = "form";
  $("recordPanel").hidden = false;
  $("workspace").classList.add("with-record");
  $("openRecord").setAttribute("aria-expanded", "true");
  renderDetail();
  $("recordPanel").querySelector(".record-body").scrollTop = 0;
  if (focus) $("recordPanel").querySelector('[aria-pressed="true"]')?.focus();
}
function renderIssues() {
  const target = $("issues");
  const issues = recordIssues(current);
  target.hidden = !issues.length;
  target.replaceChildren();
  if (issues.length) {
    const list = element("ul");
    for (const {path, message} of issues) {
      const field = path.split(".").slice(2).join(".");
      const row = element("li");
      row.append(button(field || "Record", () => {
        const root = field.split(".")[0];
        const modal = {"lore": "lore", "review_note": "review_note", "source_values": "source_values"}[root];
        if (modal) return openField(lookup(current), modal);
        openRecordPanel(root === "habitat" ? "habitat" : root === "harvest_operations" ? "products"
          : ["dependencies", "products"].includes(root) ? root : "form", false);
        const parts = field.split(".");
        while (parts.length) {
          const input = $("detail").querySelector("[data-field=" + CSS.escape(parts.join(".")) + "]");
          if (input) {
            const parent = input.closest("details");
            if (parent) parent.open = true;
            (input.querySelector("input, select, textarea, button") || input).focus();
            input.scrollIntoView({block: "nearest"});
            break;
          }
          parts.pop();
        }
      }), document.createTextNode(" " + message));
      list.append(row);
    }
    target.append(element("strong", "Validation issues for this record"), list);
  }
  $("validationReport").hidden = !snapshot.issues.length;
  const all = $("validationReport").querySelector("ul");
  all.replaceChildren(...snapshot.issues.map(({path, message}) => {
    const id = path.split(".")[1];
    const item = element("li");
    if (entries.has(id)) item.append(button(path, () => selectRecord(id)), document.createTextNode(" " + message));
    else item.textContent = path + " · " + message;
    return item;
  }));
}
function render() {
  renderMatrix();
  refreshHeader();
  renderIssues();
  renderDetail();
}

function at(record, path) {
  return path.reduce((obj, key) => obj != null && Object.hasOwn(obj, key) ? obj[key] : undefined, record);
}
function set(record, path, value) {
  let obj = record;
  for (const key of path.slice(0, -1)) {
    if (!Object.hasOwn(obj, key) || !obj[key] || typeof obj[key] !== "object") {
      if (value === undefined) return;
      Object.defineProperty(obj, key, {value: {}, enumerable: true, writable: true, configurable: true});
    }
    obj = obj[key];
  }
  const key = path.at(-1);
  if (value === undefined) delete obj[key];
  else Object.defineProperty(obj, key, {value, enumerable: true, writable: true, configurable: true});

  // Remove empty optional mappings after the last value is cleared.
  for (let end = path.length - 1; end > 0; end--) {
    const child = at(record, path.slice(0, end));
    if (!child || Array.isArray(child) || typeof child !== "object" || Object.keys(child).length) break;
    delete at(record, path.slice(0, end - 1))[path[end - 1]];
  }
}
function control(record, path, title, config = {}) {
  const field = element("label", config.compact ? undefined : title, config.wide ? "wide" : undefined);
  field.dataset.field = path.join(".");
  const value = at(record, path);
  const input = element(config.options ? "select" : config.multiline ? "textarea" : "input");
  if (config.options) {
    const options = Array.isArray(config.options) ? Object.fromEntries(config.options.map((key) => [key, key])) : config.options;
    input.multiple = Boolean(config.multiple);
    if (!config.multiple) input.add(new Option("—", ""));
    const values = config.multiple ? (Array.isArray(value) ? value : []) : [value];
    for (const key of values.filter((key) => typeof key === "string" && key && !Object.hasOwn(options, key))) {
      input.add(new Option(key, key));
    }
    for (const [key, name] of Object.entries(options)) input.add(new Option(config.optionLabelOnly ? name : key === name ? key : name + " · " + key, key));
    if (config.multiple) {
      input.size = Math.min(4, input.options.length);
      for (const option of input.options) option.selected = values.includes(option.value);
    }
  } else if (config.number) {
    input.type = "text";
    input.inputMode = "decimal";
  }
  if (!config.multiple) input.value = config.codes && Array.isArray(value) ? value.join(", ") :
    config.number ? matrixText(value, {}) : value ?? "";
  if (config.compact) input.setAttribute("aria-label", title);
  field.append(input);
  if (config.note) field.append(element("small", config.note));
  const fullPath = entries.get(current).group + "." + current + "." + path.join(".");
  if (snapshot.issues.some(({path: bad}) => bad === fullPath)) {
    field.dataset.invalid = "true";
    input.setAttribute("aria-invalid", "true");
  }
  input.addEventListener("input", () => {
    const text = input.value.trim();
    try {
      const next = config.multiple ? (config.omitEmpty && !input.selectedOptions.length ? undefined
        : Array.from(input.selectedOptions, (option) => option.value)) :
        config.number ? parseMatrixValue(text, true) :
        config.codes ? (text ? text.split(",").map((part) => part.trim()).filter(Boolean) : undefined) :
        text || undefined;
      input.setCustomValidity("");
      input.removeAttribute("aria-invalid");
      if (equal(at(record, path), next)) return;
      set(record, path, next);
      markEdited();
    } catch (error) {
      input.setCustomValidity(error.message);
      input.setAttribute("aria-invalid", "true");
    }
  });
  input.addEventListener("change", () => {
    if (input.reportValidity()) renderMatrix();
  });
  return field;
}
function grid(...fields) {
  const node = element("div", undefined, "field-grid");
  node.append(...fields);
  return node;
}
function section(title, ...body) {
  const node = element("details", undefined, "form-section");
  node.open = openSections.has(title);
  node.addEventListener("toggle", () => {
    if (node.open) openSections.add(title);
    else openSections.delete(title);
  });
  node.append(element("summary", title), ...body);
  return node;
}
function mutate(action) {
  action();
  markEdited();
  renderMatrix();
  renderDetail();
}
function listed(record, path, title, singular, template, build, caption) {
  const holder = element("div");
  holder.dataset.field = path.join(".");
  holder.append(element("h3", title));
  const values = at(record, path);
  if (caption) holder.append(element("small", caption));
  for (const [i, item] of (Array.isArray(values) ? values : []).entries()) {
    const card = element("fieldset", undefined, "entry");
    card.append(element("legend", singular + " " + (i + 1)),
      ...build(path.concat(i), item ?? {}),
      button("Remove " + singular.toLowerCase() + " " + (i + 1), () => mutate(() => values.splice(i, 1))));
    holder.append(card);
  }
  holder.append(button("Add " + singular.toLowerCase(), () => mutate(() => {
    const values = at(record, path);
    set(record, path, [...(Array.isArray(values) ? values : []), template()]);
  })));
  return holder;
}
function availability(record, path) {
  if (!at(record, path)) {
    return button("Add availability threshold", () => mutate(() => set(record, path, {value: 0, unit: "fraction", basis: ""})));
  }
  const holder = element("fieldset", undefined, "entry");
  holder.append(element("legend", "Minimum availability"),
    grid(control(record, path.concat("value"), "Value", {number: true}),
      control(record, path.concat("unit"), "Unit"),
      control(record, path.concat("basis"), "Basis")),
    button("Remove threshold", () => mutate(() => set(record, path, undefined))));
  return holder;
}
function fieldPreview(record, key, title) {
  const row = element("div", undefined, "field-preview");
  const value = key === "lore" ? localized(record.lore) : record[key];
  const previews = element("div");
  previews.append(element("strong", title), element("p", typeof value === "string" && value ? value : "—"));
  row.dataset.field = key;
  row.append(previews, button("Open " + title.toLowerCase(), () => openField(record, key)));
  return row;
}

function openField(record, key) {
  const dialog = $("fieldDialog");
  if (dialog.open || busy) return;
  fieldDraft = {record, key, inputs: new Map()};
  $("fieldDialogTitle").textContent = {lore: "Lore", review_note: "Review note", source_values: "Source evidence"}[key];
  $("fieldDialogRecord").textContent = record.id + " · " + label(record);
  $("fieldDialogError").textContent = "";
  $("fieldDialogBody").replaceChildren();
  const evidence = key === "source_values";
  $("editEvidence").hidden = !evidence;
  $("applyField").hidden = evidence;
  $("cancelField").textContent = evidence ? "Close" : "Cancel";
  if (evidence) {
    const source = element("p", record.source_record || "Source record unspecified", "source-reference");
    const pre = element("pre", JSON.stringify(record.source_values ?? {}, null, 2));
    $("fieldDialogBody").append(source, pre);
  } else {
    const fields = key === "lore" ? ["nl", "en", ...Object.keys(record.lore || {}).filter((lang) => !["nl", "en"].includes(lang))] : [key];
    const holder = element("div", undefined, "long-text-fields");
    for (const lang of fields) {
      const caption = {nl: "Dutch", en: "English", review_note: "Note"}[lang] || lang;
      const label = element("label", caption);
      const input = element("textarea");
      input.rows = 10;
      input.value = (key === "lore" ? record.lore?.[lang] : record[key]) ?? "";
      fieldDraft.inputs.set(lang, input);
      label.append(input);
      holder.append(label);
    }
    $("fieldDialogBody").append(holder);
  }
  dialog.showModal();
}

function showDetails(record, group) {
  const fields = [];
  for (const [key, title] of [["name", "Display name"], ["role", "Role"]]) {
    if (group === "resources" && key === "role") continue;
    for (const [lang, language] of [["nl", "Dutch"], ["en", "English"]]) {
      fields.push(control(record, [key, lang], title + " · " + language));
    }
  }
  fields.push(control(record, ["scientific_name"], "Scientific name"),
    control(record, ["name_concept"], "Naming concept"),
    control(record, ["source_record"], "Source record", {wide: true}));
  const marine = recordMode({group, record}) === "marine";
  if (group === "species") {
    const checkbox = element("input");
    checkbox.type = "checkbox";
    checkbox.checked = record.runtime === true;
    checkbox.addEventListener("change", () => mutate(() => { record.runtime = checkbox.checked; }));
    const runtime = element("label", "Include in runtime catalogue", "check");
    runtime.dataset.field = "runtime";
    runtime.prepend(checkbox);
    const productionCheckbox = element("input");
    productionCheckbox.type = "checkbox";
    productionCheckbox.checked = record.production_only === true;
    productionCheckbox.addEventListener("change", () => mutate(() => { record.production_only = productionCheckbox.checked; }));
    const productionOnly = element("label", "Production only · exclude from wild ranges", "check");
    productionOnly.prepend(productionCheckbox);
    fields.push(control(record, ["guild"], "Ecological guild", record.runtime ? {options: snapshot.options.guilds} : {}),
      control(record, ["competition_weight"], "Competition weight", {number: true}),
      marine ? control(record, ["aquaculture_tier"], "Aquaculture tier", {number: true}) :
        control(record, ["domestication_tier"], "Domestication tier", {number: true}));
    if (!marine || record.runtime) {
      fields.push(control(record, ["dispersal_class"], "Dispersal class", {options: snapshot.options.dispersal}), runtime, productionOnly);
    }
  }
  const panels = [grid(...fields)];
  if (group === "species") panels.push(fieldPreview(record, "lore", "Lore"));
  panels.push(fieldPreview(record, "review_note", "Review note"),
    fieldPreview(record, "source_values", "Source evidence"));
  if (group === "species" && (!marine || record.legacy || record.runtime)) panels.push(section("Viewer compatibility fields",
    grid(...Object.entries(snapshot.options.legacy).map(([key, note]) =>
      control(record, ["legacy", key], key, {note, number: key === "Req_Min_Score"})))));
  return panels;
}

function showHabitat(record) {
  const metrics = snapshot.options.metrics;
  const ranges = Array.isArray(record.habitat?.ranges) ? record.habitat.ranges : [];
  const marine = recordMode({group: "species", record}) === "marine";
  const relevant = Object.keys(metrics).filter((key) => marineMetrics.has(key) === marine);
  const names = Object.fromEntries(relevant.map((key) => [key, habitatMetrics[key]?.[0] || key]));
  const table = element("table", undefined, "range-table");
  table.dataset.field = "habitat.ranges";
  table.setAttribute("aria-label", "Habitat ranges");
  table.createTHead().insertRow().append(...["Metric", "Unit", "Min", "Opt", "Max", "Row"].map((title) => {
    const cell = element("th", title);
    cell.scope = "col";
    return cell;
  }));
  const body = table.createTBody();
  for (const [index, range] of ranges.entries()) {
    const row = body.insertRow();
    const path = ["habitat", "ranges", index];
    const key = range?.metric;
    const name = habitatMetrics[key]?.[0] || key || "Range " + (index + 1);
    const metric = control(record, path.concat("metric"), "Metric " + (index + 1), {options: names, compact: true, optionLabelOnly: true});
    metric.querySelector("select").title = [name, metrics[key]?.[3]].filter(Boolean).join(" · ");
    metric.querySelector("select").addEventListener("change", renderDetail);
    row.insertCell().append(metric);
    row.insertCell().textContent = habitatMetrics[key]?.[1] || "—";
    for (const bound of ["min", "opt", "max"]) {
      const cell = row.insertCell();
      const definition = metrics[key];
      if (!definition?.[0] || definition[1].includes(bound) || Object.hasOwn(range || {}, bound)) {
        cell.append(control(record, path.concat(bound), name + " · " + bound, {number: true, compact: true}));
      } else cell.textContent = "—";
    }
    const menu = element("details", undefined, "range-menu");
    const summary = element("summary", "⋯");
    summary.setAttribute("aria-label", "Actions for " + name);
    menu.append(summary, button("Remove range", () => mutate(() => ranges.splice(index, 1))));
    row.insertCell().append(menu);
  }
  const add = button("Add habitat range", () => {
    const unused = relevant.find((key) => !ranges.some((range) => range?.metric === key));
    if (!unused) return;
    mutate(() => set(record, ["habitat", "ranges"], [...ranges, {metric: unused}]));
    $("detail").querySelector(".range-table tbody tr:last-child select")?.focus();
  });
  add.disabled = !relevant.some((key) => !ranges.some((range) => range?.metric === key));
  const fields = [
    control(record, ["habitat", "realms"], "Realms · comma separated", {codes: true}),
    control(record, ["habitat", "settings_any_of"], "Settings · comma separated", {codes: true}),
  ];
  if (marine || record.habitat?.water_layer || record.habitat?.occupied_depth_m) fields.push(
    control(record, ["habitat", "water_layer"], "Water layer", {options: ["surface", "water_column", "seabed"]}),
    control(record, ["habitat", "occupied_depth_m", "min"], "Minimum occupied depth · m", {number: true}),
    control(record, ["habitat", "occupied_depth_m", "max"], "Maximum occupied depth · m", {number: true}));
  return [table, add, section("Other habitat fields", grid(...fields))];
}

function showDependencies(record) {
  const options = snapshot.options;
  return [listed(record, ["dependencies"], "Requirement groups", "Group", () => ({relationship: "host", match: "all", targets: []}),
        (path) => [
          grid(control(record, path.concat("relationship"), "Relationship"),
            control(record, path.concat("match"), "Target rule", {options: {any: "Any target", all: "All targets"}})),
          availability(record, path.concat("minimum_availability")),
          listed(record, path.concat("targets"), "Targets", "Target", () => ({kind: "species", id: ""}), (target, row) => {
            const kind = control(record, target.concat("kind"), "Target type", {options: ["species", "guild"]});
            kind.querySelector("select").addEventListener("change", () => renderDetail());
            const choices = row.kind === "guild" ? [...new Set([...options.guilds,
              ...snapshot.draft.species.map((item) => item.guild).filter(Boolean)])].sort() :
              Object.fromEntries(snapshot.draft.species.filter((item) => item.id !== record.id)
                .map((item) => [item.id, label(item)]));
            return [grid(kind, control(record, target.concat("id"), "Target", {options: choices})),
              availability(record, target.concat("minimum_availability"))];
          }),
        ], "Authored requirements · availability and grouping await simulation support.")];
}

const livestockFields = {
  woodland_pigs: {mast_access_fraction: "Accessible share of oak mast", grain_ration_fraction: "Supplement share of ration",
    max_grain_fraction: "Maximum share of stored grain", max_recovered_feed_fraction: "Maximum recovered share of supplement"},
  grazing_sheep: {minimum_slope_deg: "Minimum managed grazing slope in degrees"},
  upland_dairying: {minimum_slope_deg: "Minimum managed grazing slope in degrees",
    annual_forage_dry_kg_per_ewe: "Annual forage dry matter per ewe (kg)",
    milk_kg_per_ewe_year: "Annual milk per ewe after suckling (kg)",
    labor_hours_per_ewe_year: "Flock, milking and cheesemaking labor per ewe (h/year)"},
  wetland_ducks: {max_grain_fraction: "Maximum share of stored grain", max_feed_kg_per_wet_ha: "Feed kg per available wet hectare per year",
    max_salinity: "Maximum salinity index", max_recovered_feed_fraction: "Maximum recovered share of feed"},
};

function cropProductOverride(record, path, title, fields, nameLabel) {
  if (!at(record, path)) return button(`Add ${title.toLowerCase()}`, () => mutate(() => set(record, path, {})));
  const box = element("fieldset", undefined, "entry");
  box.append(element("legend", title), grid(...(nameLabel ? [control(record, path.concat("name"), nameLabel)] : []), ...Object.entries(fields).map(([key, label]) =>
    control(record, path.concat(key), label, {number: true})), control(record, path.concat("basis"), "Basis", {wide: true})),
  button(`Remove ${title.toLowerCase()}`, () => mutate(() => set(record, path, undefined))));
  return box;
}

function showProducts(record) {
  const productOptions = snapshot.options.products;
  const species = entries.get(current).group === "species";
  const operations = Array.isArray(record.harvest_operations) ? record.harvest_operations.filter(Boolean) : [];
  const harvestFields = species ? [listed(record, ["harvest_operations"], "Harvest operations", "Harvest operation", () => ({}), (path, operation) => {
    const id = control(record, path.concat("id"), "Harvest operation ID");
    const previous = operation.id;
    id.querySelector("input").addEventListener("change", () => {
      if (!operation.id || operation.id === previous) return;
      mutate(() => {
        for (const product of Array.isArray(record.products) ? record.products : []) {
          if (previous && product?.harvest_operation_id === previous) product.harvest_operation_id = operation.id;
        }
      });
    });
    const kind = operation.livestock?.system;
    const livestockPath = path.concat("livestock");
    const livestockType = control(record, livestockPath.concat("system"), "Livestock system", {options: snapshot.options.livestock_systems ?? {}});
    const rates = {feed_to_gross_meat_fraction: "Feed-to-gross-meat mass fraction", labor_hours_per_kg_feed: "Stock labor hours per kg feed"};
    livestockType.querySelector("select").addEventListener("change", () => mutate(() => {
      const currentType = operation.livestock?.system;
      if (!currentType) set(record, livestockPath, undefined);
      else {
        for (const key of Object.keys(operation.livestock)) {
          const meatRate = currentType !== "upland_dairying" && Object.hasOwn(rates, key);
          if (key !== "system" && !meatRate && !Object.hasOwn(livestockFields[currentType] ?? {}, key)) delete operation.livestock[key];
        }
      }
      if (currentType === "upland_dairying") operation.production_mode_ids = ["upland_dairying"];
      else if (currentType || operation.production_mode_ids?.includes("upland_dairying")) delete operation.production_mode_ids;
    }));
    const systemRates = kind === "upland_dairying" ? livestockFields[kind] : {...rates, ...livestockFields[kind]};
    const productionFields = kind ? Object.entries(systemRates).map(([key, title]) =>
      control(record, livestockPath.concat(key), title, {number: true})) :
      [control(record, path.concat("production_mode_ids"), "Crop production modes", {
        options: snapshot.options.production_modes, multiple: true, omitEmpty: true, wide: true, note: "Blank means rain-fed baseline.",
      })];
    return [grid(id, control(record, path.concat("name"), "Operation name"),
      control(record, path.concat("effort_tier"), "Harvest effort tier (1–4)", {number: true, note: "Blank uses the tier 2 default."}),
      control(record, path.concat("basis"), "Effort or system basis", {wide: true}), livestockType, ...productionFields)];
  }, "Link products harvested together to the same operation. Each operation can supply one modeled output plus documented coproducts.")] : [];
  return [...harvestFields, listed(record, ["products"], "Outputs and uses", "Product", () => ({uses: []}), (path, product) => {
    const linkedOperation = operations.find(operation => product.harvest_operation_id && operation.id === product.harvest_operation_id);
    const harvestLink = species ? control(record, path.concat("harvest_operation_id"), "Harvest operation", {
      options: Object.fromEntries(operations.filter(item => item.id).map(item => [item.id, item.name || item.id])),
      note: "The operation defines crop modes or a livestock system.",
    }) : null;
    harvestLink?.querySelector("select").addEventListener("change", () => mutate(() => {
      const next = operations.find(operation => operation.id === product.harvest_operation_id);
      if (next) {
        if (!next.livestock && !next.production_mode_ids && product.production_mode_ids?.length) next.production_mode_ids = product.production_mode_ids;
        delete product.production_mode_ids;
      } else if (linkedOperation?.production_mode_ids && product.production_system_ids?.length) {
        product.production_mode_ids = [...linkedOperation.production_mode_ids];
      }
    }));
    return [
    grid(...[["id", "Product ID"], ["name", "English name"], ["part", "Harvested part"], ["form", "Form"]]
      .map(([key, title]) => control(record, path.concat(key), title)),
      control(record, path.concat("food_id"), "Food category", {options: productOptions.food_id}),
      control(record, path.concat("production_system_ids"), "Production systems", {
        options: snapshot.options.production_systems, multiple: true, wide: true,
      }),
      control(record, path.concat("land_capability_ids"), "Eligible production land", {
        options: snapshot.options.product_land_capabilities, multiple: true, wide: true,
      }),
      ...(harvestLink ? [harvestLink] : []),
      ...(!linkedOperation ? [control(record, path.concat("production_mode_ids"), "Production modes", {
        options: snapshot.options.production_modes, multiple: true, omitEmpty: true, wide: true,
      })] : []),
      control(record, path.concat("intercrop_group"), "Intercrop group"),
      control(record, path.concat("resource_id"), "Resource definition", {options: productOptions.resource_id}),
      control(record, path.concat("source_record"), "Measurement source")),
    cropProductOverride(record, path.concat("nutrition"), "Product nutrition", {
      energy_kcal_per_edible_kg: "Energy (kcal per edible kg)", protein_kg_per_edible_kg: "Protein (kg per edible kg)",
      fat_kg_per_edible_kg: "Fat (kg per edible kg)", fibre_kg_per_edible_kg: "Fibre (kg per edible kg)",
    }),
    cropProductOverride(record, path.concat("post_harvest"), "Product recovery", {
      harvest_to_food_fraction: "Food recovered per kg of gross harvest", storage_survival: "Stored fraction of recovered food",
    }),
    cropProductOverride(record, path.concat("feed_recovery"), "Recoverable feed", {
      dry_kg_per_kg_harvest: "Usable dry feed per kg of gross harvest",
      labor_hours_per_dry_kg: "Additional labor per dry kg of feed",
    }, "Feed coproduct name"),
    listed(record, path.concat("uses"), "Product uses", "Use", () => ({kind: "material"}), (use) => [
      grid(control(record, use.concat("kind"), "Use type", {options: snapshot.options.uses}),
        control(record, use.concat("consumer"), "Consumer · required for feed"),
        control(record, use.concat("preparation"), "Preparation"),
        control(record, use.concat("access"), "Access")),
    ]),
    listed(record, path.concat("measurements"), "Measurements", "Measurement", () => ({}), (measurement) => [
      grid(...["metric", "value", "unit", "basis"].map((key) =>
        control(record, measurement.concat(key), key, {number: key === "value"}))),
    ]),
    ];
  }, "Linked food products can supply the production ledger when the species is published.")];
}

function graph(record) {
  const edges = [];
  for (const source of snapshot.draft.species) {
    const groups = Array.isArray(source.dependencies) ? source.dependencies : [];
    for (const group of groups) {
      if (!Array.isArray(group?.targets)) continue;
      for (const target of group.targets) {
        if (!target?.id) continue;
        edges.push({from: source.id, to: target.id, kind: target.kind,
          description: [group.relationship, group.match && group.match + " targets"].filter(Boolean).join(" · ")});
      }
    }
    const oldTargets = source.legacy?.Req_Guild;
    if (typeof oldTargets === "string" && oldTargets !== "NONE") {
      for (const id of oldTargets.split("|")) {
        edges.push({from: source.id, to: id, kind: lookup(id) ? "species" : "guild", description: "Legacy requirement · unresolved"});
      }
    }
  }
  function node(id, kind, relation, direction) {
    const content = kind === "species" && lookup(id) ? label(lookup(id)) + " · " + id : id + " · " + kind;
    const title = direction === "in" ? content + " →" : "→ " + content;
    const item = kind === "species" && lookup(id) ? button(title, () => selectRecord(id)) : element("span", title);
    const result = element("div", undefined, "node");
    result.append(item, element("small", relation));
    return result;
  }
  const canvas = element("div", undefined, "graph");
  const left = element("div"), right = element("div"), center = element("div", label(record), "node current");
  left.append(element("h3", "Dependents →"));
  right.append(element("h3", "→ Hosts, food and guilds"));
  const incoming = edges.filter((edge) => edge.kind === "species" && edge.to === record.id);
  const outgoing = edges.filter((edge) => edge.from === record.id);
  left.append(...(incoming.length ? incoming.map((edge) => node(edge.from, "species", edge.description, "in")) : [element("small", "No incoming links")]));
  right.append(...(outgoing.length ? outgoing.map((edge) => node(edge.to, edge.kind, edge.description, "out")) : [element("small", "No outgoing links")]));
  center.append(element("small", record.id));
  canvas.append(left, center, right);
  return [canvas];
}

function diffRows(before, after, path = []) {
  const mapping = (value) => value && typeof value === "object" && !Array.isArray(value);
  if ((mapping(before) || mapping(after)) && (before === undefined || mapping(before)) &&
      (after === undefined || mapping(after))) {
    const keys = [...new Set([...Object.keys(before || {}), ...Object.keys(after || {})])];
    if (keys.length) return keys.flatMap((key) => diffRows(at(before, [key]), at(after, [key]), path.concat(key)));
  }
  return [{path, before, after}];
}
function table(rows, headings, revert) {
  const wrap = element("div", undefined, "diff");
  const table = element("table");
  const header = table.createTHead().insertRow();
  header.append(...headings.map((heading) => {
    const cell = element("th", heading);
    cell.scope = "col";
    return cell;
  }));
  const body = table.createTBody();
  for (const {path, before, after} of rows) {
    const row = body.insertRow();
    if (!equal(before, after)) row.className = "changed";
    row.insertCell().textContent = path.join(".");
    for (const value of [before, after]) {
      row.insertCell().append(element("pre", typeof value === "string" ? value : JSON.stringify(value, null, 2) ?? "—"));
    }
    if (revert) {
      const control = button("Restore", () => revert(path, before));
      control.setAttribute("aria-label", "Restore " + path.join("."));
      row.insertCell().append(control);
    }
  }
  wrap.append(table);
  return wrap;
}
function compare(record) {
  const approved = baseline.get(record.id)?.record;
  const changes = diffRows(approved, record).filter(({before, after}) => !equal(before, after));
  const restore = approved && ((path, value) => {
    mutate(() => set(record, path, structuredClone(value)));
    renderMatrix();
  });
  const authoring = section("Authored fields", changes.length ? table(changes,
    ["Field", "Approved YAML", "Draft YAML", ...(restore ? ["Action"] : [])], restore) : element("p", "Draft matches approved YAML."));
  authoring.open = true;
  const before = published.get(record.id);
  const after = projected.get(record.id);
  const message = projectionStale ? "Validate the current edits to refresh the viewer comparison." :
    record.runtime && !after ? "Resolve the record’s validation issues to see its proposed viewer values." :
      "This record has no fields in the viewer.";
  const runtime = section("Viewer JSON", !projectionStale && (before || after) && (!record.runtime || after) ?
    table(diffRows(before, after), ["Field", "Published JSON", "Proposed JSON"]) : element("p", message));
  runtime.open = true;
  return [authoring, runtime];
}

function renderDetail() {
  const parts = entries.get(current);
  for (const tab of document.querySelectorAll("[data-view]")) {
    tab.hidden = parts?.group === "resources" && ["habitat", "dependencies", "graph"].includes(tab.dataset.view);
    tab.setAttribute("aria-pressed", tab.dataset.view === view);
  }
  const detail = $("detail");
  if (!parts) return detail.replaceChildren();
  const views = {form: showDetails, habitat: showHabitat, dependencies: showDependencies, products: showProducts, graph, compare};
  detail.replaceChildren(...views[view](parts.record, parts.group));
}

async function request(action, fields = {}) {
  if (busy) return;
  busy = true;
  $("detail").inert = true;
  $("matrix").inert = true;
  if (snapshot) refreshHeader();
  try {
    const options = action ? {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({revision: snapshot.revision, draft: snapshot.draft, ...fields}),
    } : {};
    report({import: "Opening submission…", publish: "Publishing…", preview: "Building preview…",
      save: "Saving draft…", validate: "Validating…"}[action] || "Loading catalogue…");
    const response = await fetch(action ? api + "/" + action : api, options).catch(() => {
      throw Error("Could not reach the catalogue API. Start or restart the project viewer server, then reload this page.");
    });
    const contentType = response.headers.get("Content-Type")?.split(";")[0].trim();
    if (contentType !== "application/json") {
      throw Error("This server did not return the catalogue API (HTTP " + response.status +
        "). Start or restart the project viewer server with python -m backend.regional_server 8000, then open the editor on that port.");
    }
    const data = await response.json();
    if (!response.ok) throw Error(data.error || response.statusText);
    const unsaved = dirty;
    load(data);
    $("workspace").hidden = false;
    if (action === "preview") {
      const link = $("previewLink");
      const params = new URLSearchParams({catalog: "preview"});
      if (projected.has(current)) params.set("species", current);
      link.href = "../?" + params;
      link.hidden = false;
    } else if (action === "import" || action === "publish") {
      $("previewLink").hidden = true;
    }
    const messages = {import: "Submission added to draft", save: "Draft saved", validate: "Draft checked",
      preview: "Preview ready", publish: "Selected records published"};
    report((messages[action] || "Catalogue loaded") + " · " +
      (data.issues.length ? data.issues.length + " validation issues" : "validation passed"), Boolean(data.issues.length));
    dirty = (action === "validate" || action === "preview") && unsaved;
  } catch (error) {
    report(error.message, true);
  } finally {
    busy = false;
    $("detail").inert = false;
    $("matrix").inert = false;
    if (snapshot) render();
  }
}

$("approve").addEventListener("change", (event) => {
  const id = matrixActive?.id;
  if (!changed.has(id)) return;
  if (event.target.checked) selected.add(id);
  else selected.delete(id);
  refreshHeader();
  renderMatrix();
});
$("discard").addEventListener("click", () => {
  const {record, group} = entries.get(current);
  if (!window.confirm("Discard draft changes to " + label(record) + "?")) return;
  const approved = baseline.get(current);
  const position = snapshot.draft[group].indexOf(record);
  if (approved) {
    const restored = structuredClone(approved.record);
    snapshot.draft[group][position] = restored;
    entries.set(current, {group, record: restored});
    markEdited();
  } else {
    snapshot.draft[group].splice(position, 1);
    entries.delete(current);
    markEdited();
    current = recordFilter()[0];
    if (!current) closeRecordPanel();
  }
  render();
});
$("search").addEventListener("input", renderMatrix);
for (const id of ["filter", "changesOnly"]) $(id).addEventListener("change", renderMatrix);
for (const mode of $("catalogueMode").children) mode.addEventListener("click", () => {
  if (catalogueMode === mode.dataset.mode || busy) return;
  setCatalogueMode(mode.dataset.mode);
  closeRecordPanel();
  view = "form";
  current = recordFilter()[0];
  render();
});
$("openRecord").addEventListener("click", () => {
  if (!matrixActive) return;
  if (matrixActive.id !== current) selectRecord(matrixActive.id);
  openRecordPanel();
});
function closeRecordPanel() {
  $("recordPanel").hidden = true;
  $("workspace").classList.remove("with-record");
  $("openRecord").setAttribute("aria-expanded", "false");
}
$("closeRecord").addEventListener("click", () => {
  closeRecordPanel();
  $("openRecord").focus();
});
$("editEvidence").addEventListener("click", () => {
  const input = element("textarea");
  input.rows = 13;
  input.setAttribute("aria-label", "Raw source evidence JSON");
  input.value = JSON.stringify(fieldDraft.record.source_values ?? {}, null, 2);
  fieldDraft.inputs.set("source_values", input);
  $("fieldDialogBody").querySelector("pre").replaceWith(input);
  $("editEvidence").hidden = true;
  $("applyField").hidden = false;
  $("cancelField").textContent = "Cancel";
  input.focus();
});
$("fieldDialog").querySelector("form").addEventListener("submit", (event) => {
  if (event.submitter?.value !== "apply") return;
  event.preventDefault();
  const {record, key, inputs} = fieldDraft;
  let edited = false;
  for (const [field, input] of inputs) {
    const path = key === "lore" ? [key, field] : [key];
    let value = input.value.trim() || undefined;
    if (key === "source_values") {
      try {
        value = JSON.parse(input.value);
        if (!value || typeof value !== "object" || Array.isArray(value)) throw Error("Enter a JSON object.");
        JSON.stringify(value, (_, item) => {
          if (typeof item === "number" && !Number.isFinite(item)) throw Error("Source evidence numbers must be finite.");
          return item;
        });
      } catch (error) {
        $("fieldDialogError").textContent = error.message;
        return;
      }
    }
    if (!equal(at(record, path), value)) {
      set(record, path, value);
      edited = true;
    }
  }
  $("fieldDialog").close();
  if (edited) {
    markEdited([record.id]);
    render();
  }
});
for (const tab of document.querySelectorAll("[data-view]")) tab.addEventListener("click", () => {
  view = tab.dataset.view;
  renderDetail();
  $("recordPanel").querySelector(".record-body").scrollTop = 0;
});
$("openCatalogueHelp").addEventListener("click", () => $("catalogueHelp").showModal());
$("save").addEventListener("click", () => request("save"));
$("validate").addEventListener("click", () => request("validate"));
$("preview").addEventListener("click", () => request("preview"));
$("submission").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  try {
    if (file.size > 2_000_000) throw Error("Choose a contributor YAML file under 2 MB.");
    await request("import", {submission: await file.text()});
  } catch (error) {
    report(error.message, true);
  } finally {
    event.target.value = "";
  }
});
$("publish").addEventListener("click", () => {
  const dialog = $("publication");
  dialog.returnValue = "";
  dialog.querySelector("ul").replaceChildren(...[...selected].map((id) =>
    element("li", id + " · " + label(lookup(id)))));
  dialog.showModal();
});
$("publication").addEventListener("close", (event) => {
  if (event.target.returnValue === "confirm") request("publish", {selected: [...selected]});
});
$("add").addEventListener("click", () => {
  const dialog = $("newRecord");
  dialog.querySelector("form").reset();
  dialog.querySelector('[name="mode"]').value = catalogueMode;
  dialog.querySelector(".error").textContent = "";
  dialog.showModal();
});
$("newRecord").querySelector("form").addEventListener("submit", (event) => {
  if (event.submitter.value !== "create") return;
  event.preventDefault();
  const data = new FormData(event.target);
  const id = data.get("id"), mode = data.get("mode");
  const group = mode === "minerals" ? "resources" : "species";
  const name = data.get("name").trim();
  if (!name || entries.has(id)) {
    event.target.querySelector(".error").textContent = name ? "That ID is already in the catalogue." : "Enter a name.";
    return;
  }
  const record = {id, name: {en: name}};
  if (group === "species") record.habitat = {environment: mode};
  snapshot.draft[group].push(record);
  entries.set(id, {record, group});
  $("newRecord").close();
  setCatalogueMode(mode);
  current = id;
  matrixActive = {id, key: "id"};
  view = "form";
  $("search").value = id;
  $("filter").value = "all";
  $("changesOnly").checked = false;
  markEdited();
  render();
  openRecordPanel();
});
window.addEventListener("beforeunload", (event) => {
  if (!dirty) return;
  event.preventDefault();
  event.returnValue = true;
});

setupMatrix();
request();
