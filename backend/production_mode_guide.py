"""Render the reference section of the production modes guide from catalogue data."""

from .species_catalogue import LIVESTOCK_SYSTEMS, ROOT, product_modes, production_mode_registry

GUIDE = ROOT / "docs/production_modes.md"
BEGIN = "<!-- BEGIN GENERATED PRODUCTION MODES -->"
END = "<!-- END GENERATED PRODUCTION MODES -->"


def guide_bytes(catalogue, path=GUIDE):
    text = path.read_text(encoding="utf-8")
    prefix, existing = text.split(BEGIN, 1)
    _, suffix = existing.split(END, 1)
    modes = production_mode_registry()["modes"]
    products = {mode_id: [] for mode_id in modes}
    livestock_products = []
    for record in catalogue["species"]:
        if not record.get("runtime"):
            continue
        name = record["name"].get("en") or record["name"]["nl"]
        operations = {item["id"]: item for item in record.get("harvest_operations", [])}
        for product in record.get("products", []):
            operation = operations.get(product.get("harvest_operation_id"), {})
            if "livestock" in operation and product.get("food_id") == "food.terrestrial_meat":
                kind = LIVESTOCK_SYSTEMS[operation["livestock"]["system"]]
                livestock_products.append((kind, f"- **{kind}** · {name} (`{record['id']}`) · {product['name']}"))
            if not product.get("production_system_ids") and product.get("food_id") != "food.dairy":
                continue
            for mode_id in product_modes(product, operations):
                products[mode_id].append(f"{name} (`{record['id']}`) · {product['name']}")

    def table(definitions):
        lines = ["| Land treatment | Source pool | Setting | Value |", "|---|---|---|---|"]
        for item in definitions:
            parameters = dict(item.get("parameters", {}))
            if "land_pool" in item and item["rule"] != "grazing_dairy":
                parameters["annual_extra_labor_hours_per_ha"] = item.get("annual_extra_labor_hours_per_ha")
            if item.get("water_area_label"):
                parameters["water_area_input"] = item["water_area_label"]
            for key, value in parameters.items():
                lines.append(f"| {item['name']} | `{item['land_pool']}` | `{key}` | {'Unestimated' if value is None else value} |")
        return lines if len(lines) > 2 else ["Eligible crops share the available hectares within each land pool."]

    sections = []
    for mode_id, mode in modes.items():
        definitions = mode.get("land_treatments", {mode_id: mode})
        sections.extend([f'<a id="{mode["documentation_anchor"]}"></a>', "", f"### {mode['name']}", "",
                         f"Mode `{mode_id}` uses rule `{mode['rule']}`.", "", *table(definitions.values()), ""])
        if "pulse_rotation_treatment" in mode:
            sections.extend([f"Optional [pulse rotation](#pulse_rotation) on `{mode['pulse_rotation_treatment']}`.", ""])
        sections.extend(["Linked products", "", *[f"- {label}" for label in sorted(products[mode_id])], ""])
    if livestock_products:
        sections.extend(["### Linked livestock products", "", *[label for _, label in sorted(livestock_products)], ""])
    return (prefix + BEGIN + "\n\n" + "\n".join(sections) + "\n" + END + suffix).encode("utf-8")
