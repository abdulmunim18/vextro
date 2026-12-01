import { formatAttributeLabel } from "./productDisplay";
import { isInternalVariantAttribute } from "./variantIdentity";
import { listStatedValues } from "./variantOffers";

// The specification rows that an option decides.
const OPTION_ROWS = { ram_gb: "ram", storage_gb: "storage_capacity" };

const PRIORITY = [
  "color",
  "ram",
  "storage_capacity",
  "screen",
  "case_size",
  "case",
  "connectivity",
  "display",
  "processor",
  "graphics",
  "battery_capacity",
  "battery",
  "front_camera",
  "main_camera",
  "rear_camera",
  "operating_system",
  "network",
  "refresh_rate",
  "security",
  "warranty",
];

function getOptionRow([key, label]) {
  if (key === "color") return "color";
  return OPTION_ROWS[key] || label.toLowerCase().replaceAll(" ", "_");
}

function formatValue(value) {
  if (Array.isArray(value)) {
    return value.map(formatValue).filter(Boolean).join(", ");
  }

  if (value && typeof value === "object") {
    return Object.entries(value)
      .map(
        ([key, nestedValue]) =>
          `${formatAttributeLabel(key)}: ${formatValue(nestedValue)}`,
      )
      .join(" · ");
  }

  if (typeof value === "boolean") return value ? "Yes" : "No";

  // Some stored values start with the colon that followed their name.
  return String(value ?? "").replace(/^[\s:]+/, "").trim();
}

// The product's specifications as { rows: [[key, value], ...], optionKeys }.
// The product states one color, memory and size, but each option has its own,
// so those rows (`optionKeys`) come from the models `selection` covers.
export function buildSpecifications(product, model, selection) {
  const entries = new Map(Object.entries(product?.specifications || {}));
  const optionKeys = [];

  for (const dimension of model.dimensions) {
    const [key] = dimension;
    const row = getOptionRow(dimension);
    const values = listStatedValues(selection.configs, key);

    optionKeys.push(row);
    entries.set(row, values.join(", ") || "Not stated by the store");

    // These repeat one model's storage or screen size.
    if (key === "storage_gb") entries.delete("storage_options");
    if (
      key === "screen_in" &&
      /^\s*[\d.]+\s*(″|"|''|-?\s*inch(es)?)\s*$/i.test(
        formatValue(entries.get("display")),
      )
    ) {
      entries.delete("display");
    }
  }

  for (const config of selection.configs) {
    for (const variant of config.variants) {
      for (const [key, value] of Object.entries(
        variant.variant_attributes || {},
      )) {
        if (!isInternalVariantAttribute(key) && !entries.has(key)) {
          entries.set(key, value);
        }
      }
    }
  }

  const rank = (key) => {
    const index = PRIORITY.indexOf(key);
    return index === -1 ? PRIORITY.length : index;
  };

  return {
    optionKeys,
    rows: [...entries]
      .map(([key, value]) => [key, formatValue(value)])
      .filter(
        ([key, value]) =>
          value &&
          // A battery capacity is a number. Text here was misread.
          (key !== "battery_capacity" || /\d/.test(value)),
      )
      .sort(([first], [second]) => rank(first) - rank(second)),
  };
}
