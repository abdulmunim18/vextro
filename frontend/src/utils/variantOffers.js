import { formatAttributeLabel } from "./productDisplay";
import { variantIdentityDetails } from "./variantIdentity";

const byPrice = (a, b) =>
  Number(a.current_price) - Number(b.current_price) || a.id - b.id;
const byStockThenPrice = (a, b) =>
  Number(b.is_available) - Number(a.is_available) || byPrice(a, b);

// Stores spell one color as both "Gray" and "Grey".
function normalizeValue(key, value) {
  const text = (value ?? "").toLowerCase();
  return key === "color" ? text.replace(/\bgray\b/g, "grey") : text;
}

// Group by the configuration the shopper sees. Two stores may have different
// variant IDs for the same configuration. An unstated spec is a separate value.
export function buildVariantOffers(variants, listings) {
  const byId = new Map(variants.map((variant) => [variant.id, variant]));
  const listingsById = new Map();
  for (const listing of listings) {
    const id = listing.product_variant_id ?? listing.product_variant?.id;
    if (!byId.has(id)) byId.set(id, listing.product_variant ?? {});
    if (!listingsById.has(id)) listingsById.set(id, []);
    listingsById.get(id).push(listing);
  }

  const labels = new Map();
  const configurations = new Map();
  for (const [id, variant] of byId) {
    const fields = {};
    function add(key, label, value) {
      const display = String(value ?? "").trim();
      if (display) {
        fields[key] = display;
        labels.set(key, label);
      }
    }
    add("color", "Colors", variant.color);
    for (const { key, label, value } of variantIdentityDetails(variant)) add(key, label, value);
    for (const [key, value] of Object.entries(variant.variant_attributes?.identity ?? {})) {
      if (!(key in fields)) add(key, formatAttributeLabel(key), value);
    }
    add("condition", "Condition", variant.condition);
    const key = JSON.stringify(Object.keys(fields).sort().map((k) => [k, normalizeValue(k, fields[k])]));
    if (!configurations.has(key)) configurations.set(key, {
      key,
      fields,
      variants: [],
      listings: [],
      offers: [],
      image: "",
    });
    const config = configurations.get(key);
    config.variants.push(variant);
    for (const listing of listingsById.get(id) ?? []) {
      const images = listing.images ?? [];
      config.image ||= (images.find((image) => image.is_primary) ?? images[0])?.image_url ?? "";
      config.listings.push(listing);
      if (listing.is_available && variant.is_active !== false) config.offers.push(listing);
    }
  }
  const configs = [...configurations.values()];
  for (const config of configs) config.offers.sort(byPrice);
  configs.sort((a, b) => Number(a.offers[0]?.current_price ?? Infinity) - Number(b.offers[0]?.current_price ?? Infinity));
  const priority = ["color", "storage_gb", "ram_gb"];
  const dimensions = [...labels].filter(([key]) =>
    key !== "condition" || configs.some((config) => config.fields.condition && config.fields.condition !== "new")
  ).sort(([a], [b]) => (priority.includes(a) ? priority.indexOf(a) : 3) - (priority.includes(b) ? priority.indexOf(b) : 3));
  // What each listing is, for lists that mix several options.
  const optionText = new Map();
  for (const config of configs) {
    const text = dimensions.map(([key]) => describeField(key, config.fields[key])).filter(Boolean).join(" · ");
    for (const listing of config.listings) optionText.set(listing.id, text);
  }
  return { configs, dimensions, optionText };
}

function describeField(key, value) {
  if (key === "color") return value ?? "Color not stated";
  if (!value) return "";
  if (key === "storage_gb") return `${value} storage`;
  if (key === "ram_gb") return `${value} RAM`;
  return value;
}

const valueOf = (config, key) => normalizeValue(key, config.fields[key]);

// `choices` holds the chosen value of each option. An option without a
// choice means "All": every value, and listings that do not state one.
function findConfigs({ configs, dimensions }, choices) {
  return configs.filter((config) =>
    dimensions.every(([key]) => choices[key] === undefined || choices[key] === valueOf(config, key))
  );
}

// What a seller may leave out of a listing that can still be the chosen model.
const OPTIONAL_FIELDS = { color: "color", storage_gb: "storage", ram_gb: "RAM" };

// Many Daraz sellers state no color. Their listings are compared by RAM and
// storage instead. One is a possible match if it leaves out something that was
// chosen, contradicts nothing in one of the matching models (`exact`), and
// shares its RAM or storage. Products without memory use their other options,
// and those that only have colors have nothing more to compare.
function findPossibleConfigs({ configs, dimensions }, choices, exact) {
  const keys = dimensions.map(([key]) => key);
  const others = keys.filter((key) => key !== "color" && key !== "condition");
  const memory = others.filter((key) => key === "storage_gb" || key === "ram_gb");
  const evidence = memory.length ? memory : others;
  const isSame = (a, b, key) => valueOf(a, key) && valueOf(a, key) === valueOf(b, key);

  return configs.filter((config) =>
    !exact.includes(config) &&
    keys.every((key) =>
      choices[key] === undefined ||
      choices[key] === valueOf(config, key) ||
      (key in OPTIONAL_FIELDS && !valueOf(config, key))
    ) &&
    exact.some((match) =>
      keys.every((key) => !valueOf(config, key) || !valueOf(match, key) || isSame(config, match, key)) &&
      (!evidence.length || evidence.some((key) => isSame(config, match, key)))
    )
  );
}

// The values of one option that these models state, in the order shown.
export function listStatedValues(configs, key) {
  const listed = configs.filter((config) => config.listings.length > 0);
  const values = new Map();
  for (const config of listed.length ? listed : configs) {
    const value = valueOf(config, key);
    if (value && !values.has(value)) values.set(value, config.fields[key]);
  }
  return [...values.values()].sort((a, b) => compareLabels(key, a, b));
}

// Every listing the choices cover, sold out ones included. Listings in
// `unconfirmed` are possible matches, with what their seller does not state.
export function selectOffers(model, choices) {
  const configs = findConfigs(model, choices);
  const possible = findPossibleConfigs(model, choices, configs);
  const all = [...configs, ...possible];
  const exactOffers = configs.flatMap((config) => config.offers).sort(byPrice);
  const offers = all.flatMap((config) => config.offers).sort(byPrice);
  const unconfirmed = new Map();
  for (const config of possible) {
    const missing = Object.keys(OPTIONAL_FIELDS)
      .filter((key) => choices[key] && !valueOf(config, key))
      .map((key) => OPTIONAL_FIELDS[key]);
    for (const listing of config.listings) unconfirmed.set(listing.id, missing);
  }
  const fields = {};
  for (const [key] of model.dimensions) {
    if (choices[key] && configs[0]) fields[key] = configs[0].fields[key];
  }
  return {
    key: JSON.stringify(model.dimensions.map(([key]) => choices[key] ?? null)),
    choices,
    fields,
    isFound: configs.length > 0,
    configs,
    exactListings: configs.flatMap((config) => config.listings).sort(byStockThenPrice),
    listings: all.flatMap((config) => config.listings).sort(byStockThenPrice),
    offers,
    // A confirmed match comes before a cheaper possible one.
    best: exactOffers[0] ?? offers[0],
    unconfirmed,
  };
}

// The buttons of one option. Each has the `choices` it leads to, or null if
// the options above it rule it out. Options below it that no longer fit go
// back to "All".
export function optionsForDimension(model, index, choices) {
  const [key] = model.dimensions[index];
  const preceding = {};
  for (const [k] of model.dimensions.slice(0, index)) {
    if (choices[k] !== undefined) preceding[k] = choices[k];
  }

  function build(option, start) {
    let next = start;
    let found = findConfigs(model, next);
    if (!found.length) return { ...option, choices: null, count: 0, listed: false, soldOut: false };
    for (const [k] of model.dimensions.slice(index + 1)) {
      if (choices[k] === undefined) continue;
      const narrowed = { ...next, [k]: choices[k] };
      const matches = findConfigs(model, narrowed);
      if (matches.length) [next, found] = [narrowed, matches];
    }
    const count = found.reduce((total, config) => total + config.listings.length, 0);
    // A color is sold out when no store that states it has stock.
    const buyable = key === "color" ? found : [...found, ...findPossibleConfigs(model, next, found)];
    return {
      ...option,
      choices: next,
      count,
      listed: count > 0,
      soldOut: buyable.every((config) => config.offers.length === 0),
    };
  }

  const values = new Map();
  for (const config of model.configs) {
    const value = valueOf(config, key);
    if (!values.has(value)) values.set(value, { value, label: config.fields[key] ?? "Not specified", image: "" });
    values.get(value).image ||= config.image;
  }
  const options = [...values.values()].sort((a, b) => {
    if (!a.value || !b.value) return Number(!a.value) - Number(!b.value);
    return compareLabels(key, a.label, b.label);
  }).map((option) => ({
    ...build(option, { ...preceding, [key]: option.value }),
    // With one value there is nothing to choose.
    isActive: values.size === 1 || choices[key] === option.value,
  }));
  if (options.length === 1) return options;
  const all = { value: null, label: key === "color" ? "All colors" : "All", image: "" };
  return [{ ...build(all, preceding), isActive: choices[key] === undefined }, ...options];
}

function compareLabels(key, a, b) {
  return key === "storage_gb" || key === "ram_gb"
    ? capacity(a) - capacity(b)
    : a.localeCompare(b, undefined, { numeric: true });
}

function capacity(label) {
  return (parseFloat(label) || Infinity) * (label.endsWith("TB") ? 1024 : 1);
}
