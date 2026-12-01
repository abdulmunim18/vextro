// Category links written before the catalogue's own slugs were used.
const LEGACY_CATEGORY_SLUGS = {
  smartphones: "mobile-phones",
  wearables: "smart-watches",
  audio: "audio-and-earbuds",
};

export const PAGE_SIZES = [12, 24, 48, 96];
const DEFAULT_PAGE_SIZE = 24;

export const SORTS = {
  relevance: "Relevance",
  price_asc: "Price: low to high",
  price_desc: "Price: high to low",
  rating_desc: "Highest rating",
  newest: "Newest",
  name_asc: "Name: A to Z",
};

export const NO_FILTERS = {
  query: "",
  category: "",
  brand: "",
  minPrice: "",
  maxPrice: "",
  platforms: [],
  rating: "",
  availability: "",
};

function readPrice(value) {
  return value !== null && value !== "" && Number(value) >= 0 ? value : "";
}

// The address holds the whole search, so it can be shared and the back
// button returns to it. Values it cannot use are ignored.
export function readSearch(params) {
  const category = params.get("category")?.trim() || "";
  const rating = params.get("rating") || "";
  const availability = params.get("stock") || "";
  const page = Number(params.get("page"));
  const pageSize = Number(params.get("show"));
  const sort = params.get("sort");

  return {
    filters: {
      query: params.get("q")?.trim().slice(0, 200) || "",
      category: LEGACY_CATEGORY_SLUGS[category] || category,
      brand: params.get("brand") || "",
      minPrice: readPrice(params.get("min")),
      maxPrice: readPrice(params.get("max")),
      platforms: [
        ...new Set(
          params
            .getAll("platform")
            .filter((code) => /^[a-z0-9-]{1,50}$/.test(code)),
        ),
      ],
      rating: ["1", "2", "3", "4"].includes(rating) ? rating : "",
      availability: ["available", "unavailable"].includes(availability)
        ? availability
        : "",
    },
    sort: Object.hasOwn(SORTS, sort ?? "") ? sort : "relevance",
    page: Number.isInteger(page) && page > 0 ? page : 1,
    pageSize: PAGE_SIZES.includes(pageSize) ? pageSize : DEFAULT_PAGE_SIZE,
  };
}

export function writeSearch({ filters, sort, page, pageSize }) {
  const params = new URLSearchParams();
  const values = {
    q: filters.query.trim(),
    category: filters.category,
    brand: filters.brand,
    min: filters.minPrice,
    max: filters.maxPrice,
    rating: filters.rating,
    stock: filters.availability,
    sort: sort === "relevance" ? "" : sort,
    page: page > 1 ? String(page) : "",
    show: pageSize === DEFAULT_PAGE_SIZE ? "" : String(pageSize),
  };

  Object.entries(values).forEach(([key, value]) => {
    if (value) params.set(key, value);
  });
  filters.platforms.forEach((code) => params.append("platform", code));

  return params;
}

// The API request for a search. Marketplaces chosen in the top bar apply
// when the search itself names none. Relevance is the API's own order.
export function buildProductQuery(
  { filters, sort, page, pageSize },
  topBarPlatforms = [],
) {
  return {
    page,
    page_size: pageSize,
    search: filters.query,
    category_slug: filters.category,
    brand_slug: filters.brand,
    min_price: filters.minPrice,
    max_price: filters.maxPrice,
    platform_codes:
      filters.platforms.length > 0 ? filters.platforms : topBarPlatforms,
    min_rating: filters.rating,
    is_available: filters.availability
      ? String(filters.availability === "available")
      : "",
    sort_by: sort === "relevance" ? "" : sort,
  };
}

export function getFilterError({ minPrice, maxPrice }) {
  if (Number(minPrice) < 0 || Number(maxPrice) < 0) {
    return "A price cannot be below 0.";
  }
  if (minPrice !== "" && maxPrice !== "" && Number(minPrice) > Number(maxPrice)) {
    return "The lowest price cannot be above the highest price.";
  }
  return "";
}
