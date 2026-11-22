"use strict";

const habitatMetrics = {
  mean_air_temperature_c: ["Mean air temperature", "°C"],
  air_temperature_seasonal_range_c: ["Seasonal air range", "°C"],
  annual_precipitation_mm: ["Annual precipitation", "mm/year"],
  precipitation_seasonality_index: ["Rainfall seasonality", "index"],
  elevation_m: ["Elevation", "m"],
  slope_degrees: ["Slope", "°"],
  soil_moisture_index: ["Soil moisture", "index"],
  soil_nutrient_index: ["Soil nutrients", "index"],
  sea_surface_temperature_c: ["Sea-surface temperature", "°C"],
  water_temperature_seasonal_range_c: ["Seasonal water range", "°C"],
  seawater_practical_salinity: ["Seawater salinity", "practical salinity"],
  seabed_elevation_m: ["Seabed elevation", "m"],
};

function matrixField(title, path, options = {}) {
  return {key: path.join("."), title, path, ...options};
}

function matrixRange(metric, bounds) {
  const [title, unit] = habitatMetrics[metric];
  return bounds.map((bound) => ({
    key: metric + "." + bound, title: bound[0].toUpperCase() + bound.slice(1),
    heading: title + " · " + unit, metric, bound, number: true, species: true,
  }));
}

const matrixSets = {
  "Names & roles": [
    matrixField("Dutch name", ["name", "nl"]), matrixField("English name", ["name", "en"]),
    matrixField("Guild", ["guild"], {species: true, compact: true}),
    matrixField("Dutch role", ["role", "nl"], {species: true}),
    matrixField("English role", ["role", "en"], {species: true}),
    matrixField("Lore", ["lore"], {species: true, popup: "lore"}),
  ],
  Climate: [
    ...matrixRange("mean_air_temperature_c", ["min", "opt", "max"]),
    ...matrixRange("air_temperature_seasonal_range_c", ["min", "max"]),
    ...matrixRange("annual_precipitation_mm", ["min", "opt", "max"]),
    ...matrixRange("precipitation_seasonality_index", ["max"]),
  ],
  "Terrain & soil": [
    ...matrixRange("elevation_m", ["min", "max"]),
    ...matrixRange("slope_degrees", ["min", "max"]),
    ...matrixRange("soil_moisture_index", ["min", "opt", "max"]),
    ...matrixRange("soil_nutrient_index", ["min", "opt", "max"]),
  ],
  "Marine habitat": [
    ...matrixRange("sea_surface_temperature_c", ["min", "opt", "max"]),
    ...matrixRange("water_temperature_seasonal_range_c", ["min", "max"]),
    ...matrixRange("seawater_practical_salinity", ["min", "opt", "max"]),
    ...matrixRange("seabed_elevation_m", ["min", "max"]),
    matrixField("Water layer", ["habitat", "water_layer"], {species: true}),
  ],
  Review: [
    matrixField("Competition weight", ["competition_weight"], {number: true, species: true}),
    matrixField("Resource tags", ["legacy", "Resource_Tags"], {species: true}),
    matrixField("Domestication tier", ["domestication_tier"], {number: true, species: true}),
    matrixField("Aquaculture tier", ["aquaculture_tier"], {number: true, species: true}),
    matrixField("Review note", ["review_note"], {popup: "review_note"}),
    matrixField("Source record", ["source_record"]),
    matrixField("Source evidence", ["source_values"], {popup: "source_values"}),
  ],
};

const habitatColumns = {
  terrestrial: ["Names & roles", "Climate", "Terrain & soil", "Review"],
  marine: ["Names & roles", "Marine habitat", "Review"],
  minerals: ["Names", "Review"],
};
const marineMetrics = new Set(matrixSets["Marine habitat"].flatMap((column) => column.metric ? [column.metric] : []));

const matrixId = {key: "id", title: "ID", frozen: true};
const matrixName = {key: "displayName", title: "Species / resource", frozen: true};
let catalogueMode = "terrestrial";
let matrixSet = "Names & roles";
let matrixRows = [];
let matrixColumns = [];
let matrixCells = [];
let matrixActive;
let matrixAnchor;

function matrixValue(record, column) {
  if (!record) return undefined;
  if (column === matrixId) return record.id;
  if (column === matrixName) return label(record);
  if (column.metric) {
    const ranges = record.habitat?.ranges;
    return Array.isArray(ranges) ? ranges.find((range) => range?.metric === column.metric)?.[column.bound] : undefined;
  }
  return at(record, column.path);
}

function writeMatrixValue(record, column, value) {
  if (!column.metric) return set(record, column.path, value);
  const ranges = Array.isArray(record.habitat?.ranges) ? record.habitat.ranges : [];
  const index = ranges.findIndex((range) => range?.metric === column.metric);
  if (index !== -1) {
    set(record, ["habitat", "ranges", index, column.bound], value);
    if (Object.keys(ranges[index]).length === 1 && value === undefined) {
      ranges.splice(index, 1);
      if (!ranges.length) set(record, ["habitat", "ranges"], undefined);
    }
    return;
  }
  if (value !== undefined) {
    set(record, ["habitat", "ranges"], [...ranges, {metric: column.metric, [column.bound]: value}]);
  }
}

function parseMatrixValue(text, numeric) {
  const value = text.trim();
  if (!value) return undefined;
  if (!numeric) return value;
  if (!/^[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:e[+-]?\d+)?$/i.test(value)) {
    throw Error("Enter a number using a decimal comma or point.");
  }
  const number = Number(value.replace(",", "."));
  if (!Number.isFinite(number)) throw Error("Enter a finite number.");
  return number;
}

function parseMatrixClipboard(text) {
  const rows = [[]];
  let value = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    if (quoted) {
      if (char === '"' && text[i + 1] === '"') {
        value += '"';
        i++;
      } else if (char === '"') quoted = false;
      else value += char;
    } else if (char === '"' && !value) {
      quoted = true;
    } else if (char === "\t" || char === "\n" || char === "\r") {
      rows.at(-1).push(value);
      value = "";
      if (char !== "\t") {
        if (char === "\r" && text[i + 1] === "\n") i++;
        if (i === text.length - 1) return rows;
        rows.push([]);
      }
    } else value += char;
  }
  if (quoted) throw Error("The pasted cells contain an unclosed quoted value.");
  rows.at(-1).push(value);
  return rows;
}

function matrixText(value, column) {
  if (value === undefined || value === null) return "";
  if (column.popup === "lore") return localized(value) || "";
  if (column.popup === "source_values") {
    const count = Object.keys(value).length;
    return count ? count + (count === 1 ? " source value" : " source values") : "";
  }
  return typeof value === "number" ? String(value).replace(".", ",") : String(value);
}

function matrixApplicable(id, column) {
  return !column.species || entries.get(id)?.group === "species";
}

function recordMode({group, record}) {
  if (group === "resources") return "minerals";
  const habitat = record.habitat;
  if (["terrestrial", "marine"].includes(habitat?.environment)) return habitat.environment;
  const ranges = Array.isArray(habitat?.ranges) ? habitat.ranges : [];
  const realms = Array.isArray(habitat?.realms) ? habitat.realms : [];
  const marine = record.id.startsWith("MA_") || ranges.some((range) => marineMetrics.has(range?.metric)) ||
    realms.some((realm) => typeof realm === "string" && (realm.startsWith("REALM_OCEAN_") || realm === "REALM_INLAND_SEA"));
  return marine ? "marine" : "terrestrial";
}

function columnsForMode() {
  const columns = matrixSets[matrixSet === "Names" ? "Names & roles" : matrixSet];
  if (catalogueMode === "minerals") return columns.filter((column) => !column.species);
  const hiddenTier = catalogueMode === "marine" ? "domestication_tier" : "aquaculture_tier";
  return columns.filter((column) => column.key !== hiddenTier &&
    (catalogueMode !== "marine" || column.key !== "legacy.Resource_Tags"));
}

function setCatalogueMode(mode) {
  if (catalogueMode !== mode) {
    catalogueMode = mode;
    if (!habitatColumns[mode].includes(matrixSet)) matrixSet = habitatColumns[mode][0];
    matrixActive = undefined;
    matrixAnchor = undefined;
    $("matrixScroll").scrollTo(0, 0);
    $("search").value = "";
  }
  for (const tab of $("catalogueMode").children) tab.setAttribute("aria-pressed", tab.dataset.mode === mode);
  buildColumnTabs();
}

function matrixPosition(point) {
  return [matrixRows.indexOf(point?.id), matrixColumns.findIndex(({key}) => key === point?.key)];
}

function matrixCell(row, col) {
  return matrixCells[row]?.[col];
}

function matrixHasChanges(id, column) {
  return !equal(matrixValue(lookup(id), column), matrixValue(baseline.get(id)?.record, column));
}

function recordFilter() {
  const query = $("search").value.toLocaleLowerCase().trim();
  const filter = $("filter").value;
  return [...entries].filter(([id, item]) => {
    if (recordMode(item) !== catalogueMode) return false;
    if (filter === "changed" && !changed.has(id) || filter === "errors" && !recordIssues(id).length ||
        filter === "viewer" && !item.record.runtime || filter === "selected" && !selected.has(id)) return false;
    return [id, ...Object.values(item.record.name || {}), item.record.guild]
      .join(" ").toLocaleLowerCase().includes(query);
  }).map(([id]) => id);
}

function paintMatrixCell(cell, id, column) {
  const available = matrixApplicable(id, column);
  const value = matrixValue(lookup(id), column);
  const text = matrixText(value, column);
  cell.textContent = text || "—";
  if (column.popup && available && !text) cell.textContent = "Open";
  cell.classList.toggle("cell-changed", available && !column.frozen && matrixHasChanges(id, column));
  cell.classList.toggle("cell-unavailable", !available);
  cell.classList.toggle("cell-empty", available && !text);
  if (column.frozen || !available) cell.setAttribute("aria-readonly", "true");
  cell.title = !available ? "Applies to species" : text;
}

function paintRecordRow(id) {
  const row = matrixRows.indexOf(id);
  if (row < 0) return;
  const cells = matrixCells[row];
  const heading = cells[0].parentElement;
  heading.classList.toggle("row-selected", selected.has(id));
  heading.classList.toggle("row-current", current === id);
  for (const [col, cell] of cells.entries()) {
    if (!cell.querySelector("input")) paintMatrixCell(cell, id, matrixColumns[col]);
  }
}

function renderMatrix() {
  const grid = $("matrix");
  const restoreFocus = grid.contains(document.activeElement);
  const scroll = $("matrixScroll");
  const {scrollTop, scrollLeft} = scroll;
  const only = $("changesOnly").checked;
  matrixRows = recordFilter();
  let columns = columnsForMode();
  if (only) {
    matrixRows = matrixRows.filter((id) => columns.some((col) => matrixApplicable(id, col) && matrixHasChanges(id, col)));
    columns = columns.filter((col) => matrixRows.some((id) => matrixApplicable(id, col) && matrixHasChanges(id, col)));
  }
  matrixColumns = [matrixId, matrixName, ...columns];
  let [row, col] = matrixPosition(matrixActive);
  if (row < 0) row = Math.max(matrixRows.indexOf(current), 0);
  if (col < 0) col = 0;
  matrixActive = matrixRows.length ? {id: matrixRows[row], key: matrixColumns[col].key} : undefined;
  if (matrixPosition(matrixAnchor).includes(-1)) matrixAnchor = undefined;

  const widths = element("colgroup");
  let tableWidth = 0;
  for (const column of matrixColumns) {
    const col = element("col");
    const width = column === matrixId ? 5.25 : column === matrixName ? 15 :
      column.number || column.compact ? 6.5 : 12.5;
    col.style.width = width + "rem";
    widths.append(col);
    tableWidth += width;
  }
  grid.style.width = tableWidth + "rem";
  const head = element("thead");
  const groupRow = head.insertRow();
  const labelRow = matrixColumns.some((column) => column.heading) ? head.insertRow() : null;
  for (let position = 0; position < matrixColumns.length;) {
    const column = matrixColumns[position];
    const header = element("th", column.heading || column.title, column.frozen ? "pinned" : "");
    if (column.heading) {
      let span = 0;
      while (matrixColumns[position]?.heading === column.heading) {
        const sub = element("th", matrixColumns[position].title);
        sub.scope = "col";
        labelRow.append(sub);
        position++;
        span++;
      }
      header.colSpan = span;
      header.scope = "colgroup";
    } else {
      header.scope = "col";
      if (labelRow) header.rowSpan = 2;
      position++;
    }
    groupRow.append(header);
  }
  const body = element("tbody");
  matrixCells = matrixRows.map((id, rowIndex) => {
    const tr = body.insertRow();
    tr.classList.toggle("row-selected", selected.has(id));
    tr.classList.toggle("row-current", current === id);
    return matrixColumns.map((column, colIndex) => {
      const cell = tr.insertCell();
      cell.setAttribute("role", "gridcell");
      cell.dataset.row = rowIndex;
      cell.dataset.col = colIndex;
      cell.tabIndex = -1;
      if (column.frozen) cell.classList.add("pinned");
      if (column.number) cell.classList.add("numeric");
      if (column.popup) cell.classList.add("popup-cell");
      paintMatrixCell(cell, id, column);
      return cell;
    });
  });
  grid.replaceChildren(widths, head, body);
  grid.hidden = !matrixRows.length;
  $("matrixEmpty").hidden = Boolean(matrixRows.length);
  $("count").textContent = matrixRows.length + (matrixRows.length === 1 ? " record" : " records");
  scroll.scrollTop = scrollTop;
  scroll.scrollLeft = scrollLeft;
  paintMatrixSelection();
  if (restoreFocus) matrixCell(row, col)?.focus({preventScroll: true});
}

function matrixSelectionBounds() {
  const [row, col] = matrixPosition(matrixActive);
  const [startRow, startCol] = matrixPosition(matrixAnchor || matrixActive);
  if ([row, col, startRow, startCol].includes(-1)) return;
  return [Math.min(row, startRow), Math.max(row, startRow), Math.min(col, startCol), Math.max(col, startCol)];
}

function paintMatrixSelection() {
  for (const old of $("matrix").querySelectorAll("[aria-selected=true], [tabindex='0']")) {
    old.removeAttribute("aria-selected");
    old.tabIndex = -1;
  }
  const [row, col] = matrixPosition(matrixActive);
  const cell = matrixCell(row, col);
  if (cell) {
    cell.tabIndex = 0;
    const [top, bottom, left, right] = matrixSelectionBounds();
    for (let r = top; r <= bottom; r++) {
      for (let c = left; c <= right; c++) matrixCell(r, c).setAttribute("aria-selected", "true");
    }
  }
  paintCellReview();
}

function paintCellReview() {
  const host = $("cellReview");
  host.replaceChildren();
  const [row, col] = matrixPosition(matrixActive);
  const id = matrixRows[row];
  const column = matrixColumns[col];
  const record = lookup(id);
  $("openRecord").disabled = busy || !record;
  $("approve").disabled = busy || !changed.has(id);
  $("approve").checked = selected.has(id);
  if (!record || !column) return;
  if (column.frozen || !matrixApplicable(id, column)) {
    host.append(element("strong", id + " · " + label(record)),
      element("small", " Enter opens the record · double-click a field to edit"));
    return;
  }
  const approved = baseline.get(id)?.record;
  const before = matrixValue(approved, column);
  const after = matrixValue(record, column);
  const name = column.metric ? habitatMetrics[column.metric][0] + " · " + column.title.toLowerCase() : column.title;
  host.append(element("strong", name), element("span", "Approved  " + (matrixText(before, column) || "—"), "review-value"),
    element("span", "Draft  " + (matrixText(after, column) || "—"), "review-value"));
  if (column.popup) {
    const open = button("Open " + column.title.toLowerCase(), () => openField(record, column.popup));
    open.disabled = busy;
    host.append(open);
  }
  if (approved && !equal(before, after) && column.popup !== "source_values") {
    const restore = button("Restore", () => {
      writeMatrixValue(record, column, structuredClone(before));
      markEdited([id]);
      render();
    });
    restore.disabled = busy;
    host.append(restore);
  }
}

function activateMatrixCell(row, col, {extend = false, focus = false} = {}) {
  if (!matrixCell(row, col)) return;
  const previous = current;
  const id = matrixRows[row];
  matrixAnchor = extend ? matrixAnchor || matrixActive : undefined;
  matrixActive = {id, key: matrixColumns[col].key};
  current = id;
  if (previous !== id) {
    if (entries.get(id).group === "resources" && ["habitat", "dependencies", "graph"].includes(view)) view = "form";
    paintRecordRow(previous);
    paintRecordRow(id);
    refreshHeader();
    renderIssues();
    if (!$("recordPanel").hidden) {
      renderDetail();
      $("recordPanel").querySelector(".record-body").scrollTop = 0;
    }
  }
  paintMatrixSelection();
  if (focus) {
    const cell = matrixCell(row, col);
    cell.focus({preventScroll: true});
    cell.scrollIntoView({block: "nearest", inline: "nearest"});
  }
}

function beginMatrixEdit(cell, initial) {
  if (busy) return;
  const row = Number(cell.dataset.row), col = Number(cell.dataset.col);
  const id = matrixRows[row], column = matrixColumns[col];
  if (!matrixApplicable(id, column)) return;
  if (current !== id) activateMatrixCell(row, col);
  if (column.frozen) return openRecordPanel();
  const record = lookup(id);
  if (column.popup) return openField(record, column.popup);
  const before = matrixValue(record, column);
  const input = element("input");
  input.type = "text";
  if (column.number) input.inputMode = "decimal";
  input.setAttribute("aria-label", (column.heading ? column.heading + " · " : "") + column.title + " · " + id);
  input.value = initial ?? matrixText(before, column);
  cell.replaceChildren(input);
  input.focus();
  if (initial === undefined) input.select();
  let finished = false;
  function finish(commit) {
    if (finished) return true;
    let next = before;
    if (commit) {
      try {
        next = parseMatrixValue(input.value, column.number);
      } catch (error) {
        report(error.message + " (" + id + " · " + column.title + ")", true);
        input.setAttribute("aria-invalid", "true");
        return false;
      }
    }
    finished = true;
    input.remove();
    const edited = !equal(before, next);
    if (edited) {
      writeMatrixValue(record, column, next);
      markEdited([id]);
    }
    paintRecordRow(id);
    if (edited && !$("recordPanel").hidden) renderDetail();
    paintCellReview();
    return true;
  }
  input.addEventListener("blur", () => {
    if (!finish(true)) finish(false);
  });
  input.addEventListener("keydown", (event) => {
    if (!["Enter", "Tab", "Escape"].includes(event.key) || event.isComposing) return;
    event.preventDefault();
    if (!finish(event.key !== "Escape")) return;
    matrixCell(row, col)?.focus();
    if (event.key !== "Escape") moveMatrixCell(row, col, event);
  });
}

function moveMatrixCell(row, col, event) {
  const {key, shiftKey} = event;
  if (key === "Tab") {
    const position = row * matrixColumns.length + col + (shiftKey ? -1 : 1);
    if (position < 0 || position >= matrixRows.length * matrixColumns.length) return false;
    row = Math.floor(position / matrixColumns.length);
    col = position % matrixColumns.length;
  } else {
    const rowOffset = {"ArrowUp": -1, "ArrowDown": 1, "Enter": shiftKey ? -1 : 1}[key] || 0;
    const colOffset = {"ArrowLeft": -1, "ArrowRight": 1}[key] || 0;
    row = Math.max(0, Math.min(matrixRows.length - 1, row + rowOffset));
    col = Math.max(0, Math.min(matrixColumns.length - 1, col + colOffset));
  }
  activateMatrixCell(row, col, {extend: shiftKey && key.startsWith("Arrow"), focus: true});
  return true;
}

function buildColumnTabs() {
  const bar = $("columnSets");
  bar.replaceChildren();
  for (const name of habitatColumns[catalogueMode]) {
    const tab = button(name, () => {
      matrixSet = name;
      matrixAnchor = undefined;
      for (const item of bar.children) item.setAttribute("aria-pressed", item === tab);
      renderMatrix();
      $("matrixScroll").scrollLeft = 0;
    });
    tab.setAttribute("aria-pressed", name === matrixSet);
    bar.append(tab);
  }
}

function setupMatrix() {
  buildColumnTabs();
  const grid = $("matrix");
  grid.addEventListener("click", (event) => {
    const cell = event.target.closest("td[data-row]");
    if (cell && event.target.tagName !== "INPUT") {
      activateMatrixCell(Number(cell.dataset.row), Number(cell.dataset.col), {extend: event.shiftKey, focus: true});
    }
  });
  grid.addEventListener("dblclick", (event) => {
    const cell = event.target.closest("td[data-row]");
    if (cell && event.target.tagName !== "INPUT") beginMatrixEdit(cell);
  });
  grid.addEventListener("keydown", (event) => {
    const cell = event.target.closest("td[data-row]");
    if (event.target !== cell || event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
    const row = Number(cell.dataset.row), col = Number(cell.dataset.col);
    if (event.key.startsWith("Arrow") || event.key === "Tab") {
      if (moveMatrixCell(row, col, event)) event.preventDefault();
    } else if (event.key === "Enter" || event.key === "F2") {
      event.preventDefault();
      beginMatrixEdit(cell);
    } else if (event.key.length === 1 && !matrixColumns[col].popup && !matrixColumns[col].frozen) {
      event.preventDefault();
      beginMatrixEdit(cell, event.key);
    }
  });
  grid.addEventListener("copy", (event) => {
    if (event.target.tagName !== "TD" || !event.clipboardData) return;
    const bounds = matrixSelectionBounds();
    if (!bounds) return;
    const [top, bottom, left, right] = bounds;
    const rows = matrixRows.slice(top, bottom + 1).map((id) => matrixColumns.slice(left, right + 1)
      .map((column) => matrixText(matrixValue(lookup(id), column), column))
      .map((text) => /[\t\r\n"]/.test(text) ? '"' + text.replaceAll('"', '""') + '"' : text)
      .join("\t"));
    event.clipboardData.setData("text/plain", rows.join("\r\n"));
    event.preventDefault();
  });
  grid.addEventListener("paste", (event) => {
    if (event.target.tagName !== "TD" || !event.clipboardData || busy) return;
    event.preventDefault();
    const [top, left] = matrixPosition(matrixActive);
    const changes = [];
    try {
      const rows = parseMatrixClipboard(event.clipboardData.getData("text/plain"));
      if (rows.some((row) => row.length !== rows[0].length)) throw Error("Paste a rectangular block of cells.");
      for (const [r, row] of rows.entries()) {
        for (const [c, text] of row.entries()) {
          const id = matrixRows[top + r], column = matrixColumns[left + c];
          if (!id || !column) throw Error("The pasted cells extend beyond the visible matrix.");
          if (column.frozen || column.popup || !matrixApplicable(id, column)) throw Error("The pasted block crosses a read-only or popout field.");
          try {
            const value = parseMatrixValue(text, column.number);
            if (!equal(matrixValue(lookup(id), column), value)) changes.push([id, column, value]);
          } catch (error) {
            throw Error(id + " · " + (column.heading || column.title) + " · " + column.title + " · " + error.message);
          }
        }
      }
      if (!changes.length) return report("Pasted values match the draft");
      for (const [id, column, value] of changes) writeMatrixValue(lookup(id), column, value);
      markEdited(new Set(changes.map(([id]) => id)));
      render();
      report(changes.length + " cells pasted into the draft");
    } catch (error) {
      report(error.message, true);
    }
  });
}
