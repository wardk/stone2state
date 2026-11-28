"use strict";

const $ = id => document.getElementById(id);
const number = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2});
const integer = new Intl.NumberFormat(undefined, {maximumFractionDigits: 0});
const format = value => value > 0 && value < .01 ? "<0.01" : number.format(value);
const tonnes = kg => `${format(kg / 1000)} t/year`;
const grams = value => `${format(value)} g/day`;
const label = value => value.replaceAll("_", " ").replace(/^./, first => first.toUpperCase());
const params = new URLSearchParams(location.search);
const worker = new Worker("worker.js?v=2");
const trialInputs = [...document.querySelectorAll("[data-trial]")];
const dairyInputs = ["annualFeedKgPerEwe", "milkKgPerEwe", "cheeseRecovery", "cheeseStorage"];
const rangeInputs = ["dairy", "fishRecovery", "redirect"];
let settlement, profiles, results, baseline, maximumDairy, profile, population, dairyDefaults, selectedFood, rows;
let trialDefaults, lastTrial;
let requestId = 0, debounce;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function detailsNode(values) {
  const dl = element("dl");
  for (const [key, value] of values) {
    const row = element("div");
    row.append(element("dt", key), element("dd", value));
    dl.append(row);
  }
  return dl;
}

function renderTrace() {
  const row = rows.find(food => food.food === selectedFood);
  const trace = $("trace");
  trace.replaceChildren(element("h3", label(row.food)));
  if (row.basis) trace.append(element("p", row.basis, "subtle"));
  const required = [
    ["Reference range", `${format(row.portion.low)}–${format(row.portion.high)} g/person/day`],
    ["Required at this population", tonnes(row.required)],
    ["Available to the town", tonnes(row.available)],
  ];
  if (row.trace) {
    const {gross, stored, hectares, contributions, forageDry, ewes} = row.trace;
    const grossLabel = row.food === "sheep_cheese" ? "Milk at source"
      : row.food === "mixed_fish" ? "Landed catch at source" : "Gross harvest at source";
    if (hectares) required.push(["Land used at source", `${integer.format(hectares)} ha`]);
    if (forageDry) required.push(["Annual forage dry matter at source", tonnes(forageDry)]);
    if (ewes) required.push(["Milking ewe equivalents at source", integer.format(ewes)]);
    if (row.source !== "trade") {
      required.push([grossLabel, tonnes(gross)], ["Stored edible food at source", tonnes(stored)]);
    } else {
      trace.append(element("p", "This is an assumed delivery in the trial. Supplier output and transport capacity are unverified.", "subtle"));
    }
    const producers = Object.entries(contributions).filter(([, kg]) => kg > 0).sort((a, b) => b[1] - a[1]);
    trace.append(detailsNode(required));
    if (producers.length) {
      trace.append(element("p", "Main contributions after allocation", "subtle"));
      const list = element("ul");
      producers.slice(0, 4).forEach(([name, kg]) => list.append(element("li", `${name} · ${tonnes(kg)}`)));
      trace.append(list);
    }
  } else {
    trace.append(detailsNode(required));
    const alternative = results.supply.catchment[row.food]?.delivered;
    trace.append(element("p", row.source === "trade"
      ? "A supplier and a delivery route are needed before the budget can credit this import."
      : "The selected production plan supplies none from the required source.", "subtle"));
    if (alternative > 0) trace.append(element("p", `The assigned catchment supplies ${tonnes(alternative)} from local production and its source cells.`));
  }
  const baselineTrace = baseline.supply[row.source]?.[row.food];
  const original = baselineTrace?.delivered ?? 0;
  const delta = row.available - original;
  if (Math.abs(delta) > 1e-6) {
    trace.append(detailsNode([["Available before trial", tonnes(original)],
      ["Change from trial", `${delta > 0 ? "+" : "−"}${tonnes(Math.abs(delta))}`]]));
  }
  if (row.food === "sheep_cheese") {
    const initial = baseline.supply.catchment.sheep_cheese?.delivered ?? 0;
    const maximum = maximumDairy?.supply.catchment.sheep_cheese?.delivered ?? 0;
    const dairyDetails = [["Current production plan", tonnes(initial)], ["Full switch at model rates", tonnes(maximum)]];
    if (dairyDefaults) {
      const rates = Object.fromEntries(Object.entries(dairyDefaults).map(([key, value]) => [key, results.settings[key] ?? value]));
      const cheesePerEwe = rates.milkKgPerEwe * rates.cheeseRecovery * rates.cheeseStorage;
      const ewes = row.required / cheesePerEwe;
      dairyDetails.push(["Ewe equivalents for the target at source", integer.format(ewes)],
        ["Annual dry forage for the target at source", tonnes(ewes * rates.annualFeedKgPerEwe)]);
    }
    trace.append(detailsNode(dairyDetails));
    trace.append(element("p", "The forage estimate includes winter feed in the annual ration. It assumes all cheese reaches town, so delivery losses would increase the requirement.", "subtle"));
  }
}

function render() {
  rows = FoodSandbox.compare(profile, results.supply, population);
  $("description").textContent = profile.description;
  $("basis").textContent = profile.basis;
  $("checks").replaceChildren(...profile.production_checks.map(check => element("li", check)));
  if (!rows.some(row => row.food === selectedFood)) {
    selectedFood = rows.find(row => row.food === "sheep_cheese")?.food ?? rows.find(row => row.difference < 0)?.food ?? rows[0].food;
  }
  const focused = document.activeElement?.dataset.food;
  $("foods").replaceChildren(...rows.map(row => {
    const tr = element("tr");
    tr.classList.toggle("active", row.food === selectedFood);
    const heading = element("th");
    heading.scope = "row";
    const button = element("button", label(row.food));
    button.type = "button";
    button.dataset.food = row.food;
    button.setAttribute("aria-pressed", String(row.food === selectedFood));
    button.append(element("small", label(row.source)));
    button.addEventListener("click", () => {
      selectedFood = row.food;
      for (const item of $("foods").querySelectorAll("button")) {
        const active = item.dataset.food === selectedFood;
        item.setAttribute("aria-pressed", String(active));
        item.closest("tr").classList.toggle("active", active);
      }
      renderTrace();
    });
    heading.append(button);
    const need = element("td", grams(row.portion.central));
    need.append(element("small", tonnes(row.required)));
    const have = element("td", grams(row.availableDaily));
    have.append(element("small", tonnes(row.available)));
    const gap = element("td", `${row.difference < 0 ? "−" : row.difference > 0 ? "+" : ""}${tonnes(Math.abs(row.difference))}`,
      row.difference < 0 ? "deficit" : "surplus");
    tr.append(heading, need, have, gap);
    return tr;
  }));
  if (focused) [...$("foods").querySelectorAll("button")].find(button => button.dataset.food === focused)?.focus();
  const missing = rows.filter(row => row.difference < -1e-6);
  $("coverage").textContent = `${rows.length - missing.length} of ${rows.length}`;
  $("coverageNote").textContent = `At ${integer.format(population)} residents`;
  $("support").textContent = `${integer.format(Math.floor(results.support))} people`;
  const binding = results.binding.length ? `At the limit · ${results.binding.join(", ")}` : "Reference human diet";
  const supportDelta = Math.floor(results.support) - Math.floor(baseline.support);
  $("supportNote").textContent = supportDelta
    ? `${supportDelta > 0 ? "+" : "−"}${integer.format(Math.abs(supportDelta))} vs model · ${binding}` : binding;
  $("redirectNote").textContent = $("redirect").disabled ? "No dispersed food allocation is available to redirect." : results.redirectedKg > 0
    ? `${tonnes(results.redirectedKg)} moved from dispersed households to town in this trial.`
    : "Transfers part of the dispersed households’ allocation and reduces the food left for them.";
  renderTrace();
}

function setPopulation(value) {
  population = value;
  $("population").value = value;
  render();
}

function setTrial() {
  for (const id of rangeInputs) {
    $(`${id}Value`).textContent = `${$(id).value}%`;
  }
  const enabled = trialInputs.filter(input => !input.matches(":disabled"));
  if (enabled.some(input => !Number.isFinite(input.valueAsNumber) || !input.validity.valid)) return;
  lastTrial = Object.fromEntries(enabled.map(input => [input.id, input.valueAsNumber]));
  const changed = enabled.filter(input => input.valueAsNumber !== trialDefaults[input.id]);
  $("reset").disabled = !changed.length;
  $("trialLabel").textContent = changed.length ? `${changed.length} assumption${changed.length === 1 ? "" : "s"} changed.` : "Using the current model settings.";
  const settings = {share: (lastTrial.dairy ?? 0) / 100, fishRecovery: (lastTrial.fishRecovery ?? 0) / 100,
    redirect: (lastTrial.redirect ?? 0) / 100, oilKg: (lastTrial.oilTonnes ?? 0) * 1000};
  for (const key of dairyInputs) {
    if (key in lastTrial && lastTrial[key] !== trialDefaults[key]) settings[key] = lastTrial[key] / (key.startsWith("cheese") ? 100 : 1);
  }
  $("status").hidden = false;
  $("status").textContent = "Updating the food trial…";
  const id = ++requestId;
  clearTimeout(debounce);
  debounce = setTimeout(() => worker.postMessage({type: "trial", settings, id}), 90);
}

function selectProfile() {
  profile = profiles.find(item => item.id === $("profile").value);
  $("benchmark").textContent = `Use ${integer.format(profile.reference_population)}-person profile`;
  params.set("profile", profile.id);
  history.replaceState(null, "", `?${params}`);
  render();
}

function ready(payload) {
  ({settlement, profiles, baseline, maximumDairy} = payload);
  dairyDefaults = payload.dairyDefaults;
  results = baseline;
  profile = profiles.find(item => item.id === params.get("profile")) ?? FoodSandbox.profileFor(settlement.location, profiles);
  params.set("settlement", settlement.id);
  params.set("seed", settlement.seed);
  $("town").textContent = settlement.name;
  document.title = `${settlement.name} · Settlement food sandbox`;
  const [x, y] = settlement.location;
  $("location").textContent = `Cell ${x}, ${y} · ${settlement.cellWidthKm} × ${settlement.cellHeightKm} km · ${integer.format(settlement.population)} reference residents · ${payload.sourceCount} source cells`;
  $("mapLink").href = `../?${new URLSearchParams({settlement: settlement.id, seed: settlement.seed, cell: settlement.location.join(",")})}`;
  $("profile").replaceChildren(...profiles.map(item => new Option(item.name, item.id)));
  $("profile").value = profile.id;
  $("population").value = population = Math.max(1, Math.round(settlement.population));
  $("dairyFields").disabled = !payload.dairyCells;
  $("fishRecovery").disabled = !payload.fishCells;
  $("redirect").disabled = !payload.dispersedCells;
  if (!payload.fishCells) $("fishNote").textContent = "No fish storage losses are available to recover.";
  trialDefaults = {dairy: 0, fishRecovery: 0, redirect: 0, oilTonnes: 0};
  if (dairyDefaults) {
    for (const [key, value] of Object.entries(dairyDefaults)) {
      trialDefaults[key] = key.startsWith("cheese") ? Number((100 * value).toFixed(1)) : value;
    }
  }
  lastTrial = {...trialDefaults};
  for (const input of trialInputs) input.value = trialDefaults[input.id] ?? "";
  $("dairyNote").textContent = payload.dairyCells
    ? `${payload.dairyCells} source cells have eligible forage. Switching diverts the same forage from mutton where a meat flock was selected.`
    : "No source cell can run the current sheep dairy pathway.";
  $("workspace").hidden = false;
  $("status").hidden = true;
  selectProfile();
}

function status(message) {
  $("status").textContent = message;
  $("status").hidden = false;
}

$("profile").addEventListener("change", selectProfile);
$("recorded").addEventListener("click", () => setPopulation(Math.max(1, Math.round(settlement.population))));
$("benchmark").addEventListener("click", () => setPopulation(profile.reference_population));
$("population").addEventListener("input", event => {
  const value = event.target.valueAsNumber;
  if (Number.isSafeInteger(value) && value > 0) {
    population = value;
    render();
  }
});
$("population").addEventListener("change", () => { $("population").value = population; });
for (const input of trialInputs) {
  input.addEventListener("input", setTrial);
  input.addEventListener("change", () => {
    if (!Number.isFinite(input.valueAsNumber) || !input.validity.valid) {
      input.value = lastTrial[input.id] ?? trialDefaults[input.id];
      setTrial();
    }
  });
}
$("reset").addEventListener("click", () => {
  for (const input of trialInputs) input.value = trialDefaults[input.id] ?? "";
  setTrial();
});

worker.onmessage = ({data}) => {
  if (data.type === "ready") ready(data);
  else if (data.type === "result" && data.id === requestId) {
    results = data.results;
    $("status").hidden = true;
    render();
  } else if (data.type === "error" || data.type === "status") status(data.message);
};
worker.onerror = () => status("The sandbox could not start. Reload the page or return to the map.");

let snapshot;
try { snapshot = JSON.parse(sessionStorage.getItem(FoodSandbox.cacheKey)); } catch { /* A direct link can load from the export. */ }
worker.postMessage({type: "init", id: params.get("settlement"), seed: params.get("seed"), snapshot});
