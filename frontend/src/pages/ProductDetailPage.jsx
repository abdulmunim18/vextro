import {
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react";
import {
  Link,
  useParams,
} from "react-router-dom";

import CreatePriceAlertCard from "../components/CreatePriceAlertCard";
import MarketplaceListingCard from "../components/MarketplaceListingCard";
import PriceHistoryChart from "../components/PriceHistoryChart";
import FakeReviewDetectionCard from "../components/FakeReviewDetectionCard";
import PriceForecastCard from "../components/PriceForecastCard";
import ReviewInsightsCard from "../components/ReviewInsightsCard";
import BuyTimeGuidanceCard from "../components/BuyTimeGuidanceCard";
import RelatedProductCard from "../components/RelatedProductCard";
import ReviewsPanel from "../components/ReviewsPanel";
import RouteLoadingState from "../components/RouteLoadingState";
import { useAuth } from "../context/useAuth";
import {
  isInternalVariantAttribute,
  variantIdentityChips,
  variantIdentityDetails,
} from "../utils/variantIdentity";
import {
  getBrands,
  getCategories,
  getPlatforms,
  getProducts,
  getProductById,
  getListingSellerTrust,
  getProductListings,
  getProductPriceHistory,
  refreshProductOffers,
  getProductPriceForecast,
  getProductBuyGuidance,
  getPersonalizedProductBuyGuidance,
} from "../services/catalogService";
import { getApiErrorMessage } from "../utils/apiError";
import {
  formatAttributeLabel,
  formatPrice,
  toFiniteNumber,
} from "../utils/productDisplay";
import { getMarketplaceDestination } from "../utils/marketplaceDestination";
import { isMarketplace, sellsCategory } from "../utils/marketplaces";
import { statesMemory } from "../utils/categories";

function extractItems(responseData) {
  if (Array.isArray(responseData)) {
    return responseData;
  }

  if (Array.isArray(responseData?.items)) {
    return responseData.items;
  }

  return [];
}

function collectProductImages(productData, listingsData) {
  const canonicalImages = Array.isArray(productData?.images)
    ? productData.images
    : [];
  const listingImages = extractItems(listingsData).flatMap(
    (listing) =>
      Array.isArray(listing?.images) ? listing.images : [],
  );
  const seenUrls = new Set();

  return [...canonicalImages, ...listingImages]
    .filter((image) => {
      if (!image?.image_url || seenUrls.has(image.image_url)) {
        return false;
      }

      seenUrls.add(image.image_url);
      return true;
    })
    .sort(
      (firstImage, secondImage) =>
        Number(secondImage.is_primary) -
          Number(firstImage.is_primary) ||
        firstImage.sort_order - secondImage.sort_order,
    );
}

function formatSpecificationValue(value) {
  if (Array.isArray(value)) {
    return value
      .map(formatSpecificationValue)
      .filter(Boolean)
      .join(", ");
  }

  if (value && typeof value === "object") {
    return Object.entries(value)
      .map(
        ([key, nestedValue]) =>
          `${formatAttributeLabel(key)}: ${formatSpecificationValue(nestedValue)}`,
      )
      .join(" · ");
  }

  if (typeof value === "boolean") {
    return value ? "Yes" : "No";
  }

  return value === null || value === undefined
    ? ""
    : String(value).trim();
}

function buildSpecifications(productData) {
  const variants = Array.isArray(productData?.variants)
    ? productData.variants
    : [];
  const entries = new Map(
    Object.entries(productData?.specifications || {}),
  );

  const addVariantSpecification = (
    key,
    values,
    formatter = (value) => value,
  ) => {
    if (entries.has(key)) {
      return;
    }

    const uniqueValues = [
      ...new Set(
        values
          .filter(
            (value) =>
              value !== null &&
              value !== undefined &&
              value !== "",
          )
          .map(formatter),
      ),
    ];

    if (uniqueValues.length > 0) {
      entries.set(key, uniqueValues.join(", "));
    }
  };

  addVariantSpecification(
    "color",
    variants.map((variant) => variant.color),
  );
  addVariantSpecification(
    "ram",
    variants.map((variant) => variant.ram_gb),
    (value) => `${value} GB`,
  );
  addVariantSpecification(
    "storage_capacity",
    variants.map((variant) => variant.storage_gb),
    (value) => `${value} GB`,
  );

  // A tablet's Wi-Fi or cellular models and screen sizes, a watch's case
  // sizes: listed like RAM and storage, one row per attribute.
  const identityRows = new Map();
  variants.forEach((variant) => {
    variantIdentityDetails(variant)
      .filter(({ key }) => key !== "ram_gb" && key !== "storage_gb")
      .forEach(({ label, value }) => {
        const row = label.toLowerCase().replaceAll(" ", "_");
        identityRows.set(row, [
          ...(identityRows.get(row) || []),
          value,
        ]);
      });
  });
  identityRows.forEach((values, row) => {
    entries.set(row, [...new Set(values)].join(", "));
  });

  variants.forEach((variant) => {
    Object.entries(variant.variant_attributes || {}).forEach(
      ([key, value]) => {
        if (!isInternalVariantAttribute(key) && !entries.has(key)) {
          entries.set(key, value);
        }
      },
    );
  });

  const priority = [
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
  const priorityIndex = new Map(
    priority.map((key, index) => [key, index]),
  );

  return [...entries]
    .map(([key, value]) => [
      key,
      formatSpecificationValue(value),
    ])
    .filter(([, value]) => value)
    .sort(
      ([firstKey], [secondKey]) =>
        (priorityIndex.get(firstKey) ?? priority.length) -
        (priorityIndex.get(secondKey) ?? priority.length),
    );
}

function buildProductHighlights(specifications) {
  const explicitFeatureKeys = new Set([
    "key_features",
    "features",
    "highlights",
  ]);
  const explicitFeatures = specifications
    .filter(([key]) => explicitFeatureKeys.has(key))
    .flatMap(([, value]) =>
      String(value)
        .split(/\r?\n|\s*[|•]\s*/)
        .map((feature) =>
          feature.replace(/^[-–—]\s*/, "").trim(),
        )
        .filter(Boolean),
    );

  if (explicitFeatures.length > 0) {
    return explicitFeatures.slice(0, 10).map((feature) => {
      const separatorIndex = feature.indexOf(":");

      if (separatorIndex < 1) {
        return {
          label: "",
          value: feature,
        };
      }

      return {
        label: feature.slice(0, separatorIndex).trim(),
        value: feature.slice(separatorIndex + 1).trim(),
      };
    });
  }

  const excludedKeys = new Set([
    "key_features",
    "features",
    "highlights",
    "raw_variant",
    "variant",
  ]);

  return specifications
    .filter(([key]) => !excludedKeys.has(key))
    .slice(0, 10)
    .map(([key, value]) => ({
      label: formatAttributeLabel(key),
      value,
    }));
}

function ProductDetailPage() {
  const { productId } = useParams();
  const {
    isAuthenticated,
    hasRole,
  } = useAuth();

  const canPersonalizeGuidance =
    isAuthenticated && hasRole("consumer");

  const [product, setProduct] = useState(null);
  const [listingResponse, setListingResponse] =
    useState(null);

  const [priceHistory, setPriceHistory] =
    useState(null);
  const [priceForecast, setPriceForecast] =
    useState(null);
  const [buyGuidance, setBuyGuidance] = useState(null);

  const [platforms, setPlatforms] = useState([]);
  const [categories, setCategories] = useState([]);
  const [brands, setBrands] = useState([]);
  const [relatedProducts, setRelatedProducts] =
    useState([]);
  const [isLoadingRelated, setIsLoadingRelated] =
    useState(false);

  const [selectedImage, setSelectedImage] =
    useState("");

  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] =
    useState("");

  // "idle" | "checking" | "updated": whether this page is waiting on a
  // fresh read of the marketplace prices.
  const [priceRefresh, setPriceRefresh] = useState("idle");

  useEffect(() => {
    let isMounted = true;

    async function loadProductPage() {
      const numericProductId = Number(productId);

      if (
        !Number.isInteger(numericProductId) ||
        numericProductId < 1
      ) {
        setErrorMessage("Invalid product ID.");
        setIsLoading(false);
        return;
      }

      setIsLoading(true);
      setErrorMessage("");

      try {
        const [
          productData,
          listingsData,
          historyData,
          forecastData,
          guidanceData,
          platformData,
          categoryData,
          brandData,
        ] = await Promise.all([
          getProductById(numericProductId),
          getProductListings(numericProductId),
          getProductPriceHistory(numericProductId),
          getProductPriceForecast(numericProductId),
          canPersonalizeGuidance
            ? getPersonalizedProductBuyGuidance(
                numericProductId,
              )
            : getProductBuyGuidance(numericProductId),
          getPlatforms(),
          getCategories(),
          getBrands(),
        ]);

        if (!isMounted) {
          return;
        }

        setProduct(productData);
        setListingResponse(listingsData);
        setPriceHistory(historyData);
        setPriceForecast(forecastData);
        setBuyGuidance(guidanceData);
        setPlatforms(extractItems(platformData));
        setCategories(extractItems(categoryData));
        setBrands(extractItems(brandData));

        const productImages = collectProductImages(
          productData,
          listingsData,
        );

        const primaryImage =
          productImages.find(
            (image) => image.is_primary,
          ) || productImages[0];

        setSelectedImage(
          primaryImage?.image_url || "",
        );
      } catch (error) {
        if (!isMounted) {
          return;
        }

        setErrorMessage(
          getApiErrorMessage(
            error,
            "Unable to load this product.",
          ),
        );
      } finally {
        if (isMounted) {
          setIsLoading(false);
        }
      }
    }

    loadProductPage();

    return () => {
      isMounted = false;
    };
  }, [canPersonalizeGuidance, productId]);

  // The stored offers are shown at once. If they have not been confirmed
  // recently, VEXTRO re-reads this one product in the background and the
  // page picks up the result, so the price on screen is the marketplace's
  // current one rather than the last scheduled crawl's.
  const loadedProductId = product?.id;

  useEffect(() => {
    if (!loadedProductId) {
      return undefined;
    }

    let isMounted = true;
    const timers = [];

    async function reloadOffers(isFinal) {
      try {
        const [listingsData, historyData] = await Promise.all([
          getProductListings(loadedProductId),
          getProductPriceHistory(loadedProductId),
        ]);

        if (!isMounted) {
          return;
        }

        setListingResponse(listingsData);
        setPriceHistory(historyData);
      } catch {
        // The offers already on screen stay; a failed re-read is not an
        // error the shopper needs to act on.
      } finally {
        if (isMounted && isFinal) {
          setPriceRefresh("updated");
        }
      }
    }

    async function requestRefresh() {
      try {
        const result = await refreshProductOffers(loadedProductId);

        if (!isMounted || !result?.refreshing) {
          return;
        }

        setPriceRefresh("checking");

        const wait = Math.max(
          4,
          Number(result.retry_after_seconds) || 10,
        ) * 1000;

        timers.push(window.setTimeout(() => reloadOffers(false), wait));
        timers.push(window.setTimeout(() => reloadOffers(true), wait * 2));
      } catch {
        // Refreshing is a courtesy; the page works without it.
      }
    }

    const startTimer = window.setTimeout(() => {
      setPriceRefresh("idle");
      requestRefresh();
    }, 0);

    return () => {
      isMounted = false;
      window.clearTimeout(startTimer);
      timers.forEach((timer) => window.clearTimeout(timer));
    };
  }, [loadedProductId]);

  const refreshPersonalizedGuidance = useCallback(
    async () => {
      if (!canPersonalizeGuidance) {
        return;
      }

      const numericProductId = Number(productId);

      if (
        !Number.isInteger(numericProductId) ||
        numericProductId < 1
      ) {
        return;
      }

      try {
        const guidanceData =
          await getPersonalizedProductBuyGuidance(
            numericProductId,
          );

        setBuyGuidance(guidanceData);
      } catch {
        // Alert creation remains successful even if this optional refresh fails.
      }
    },
    [canPersonalizeGuidance, productId],
  );

  const listings = useMemo(
    () =>
      Array.isArray(listingResponse?.items)
        ? listingResponse.items
        : [],
    [listingResponse],
  );

  // Seller trust, asked for once per seller rather than once per offer: a
  // Daraz phone can have several offers from the same shop. Offers from a
  // marketplace that is itself the seller have no seller_id and are skipped.
  const [sellerTrust, setSellerTrust] = useState({});
  const trustRequests = useMemo(() => {
    const firstListingOfSeller = new Map();
    listings.forEach((listing) => {
      if (
        listing.seller_id != null &&
        !firstListingOfSeller.has(listing.seller_id)
      ) {
        firstListingOfSeller.set(listing.seller_id, listing.id);
      }
    });
    return [...firstListingOfSeller.entries()];
  }, [listings]);

  useEffect(() => {
    if (!product?.id || trustRequests.length === 0) {
      return undefined;
    }

    let isMounted = true;
    const productId = product.id;

    Promise.all(
      trustRequests.map(([sellerId, listingId]) =>
        getListingSellerTrust(productId, listingId)
          .then((trust) => [sellerId, trust])
          // Trust is extra information; an offer still shows without it.
          .catch(() => [sellerId, null]),
      ),
    ).then((entries) => {
      if (isMounted) {
        setSellerTrust(Object.fromEntries(entries));
      }
    });

    return () => {
      isMounted = false;
    };
  }, [product?.id, trustRequests]);

  const platformNames = useMemo(
    () =>
      new Map(
        platforms.map((platform) => [
          platform.id,
          platform.name,
        ]),
      ),
    [platforms],
  );

  const productCategorySlug = categories.find(
    (category) => category.id === product?.category_id,
  )?.slug;

  // Stores that sell this kind of product; an AC store is not "missing"
  // from a phone's page.
  const comparedPlatforms = useMemo(
    () =>
      platforms.filter(
        (platform) =>
          isMarketplace(platform) && sellsCategory(platform, productCategorySlug),
      ),
    [platforms, productCategorySlug],
  );

  const missingMarketplacePlatforms = useMemo(() => {
    const listingPlatformIds = new Set(
      listings.map((listing) => listing.platform_id),
    );

    return comparedPlatforms.filter(
      (platform) => !listingPlatformIds.has(platform.id),
    );
  }, [listings, comparedPlatforms]);

  // One entry per supported marketplace so the
  // stock summary strip renders even for platforms that have zero
  // listings for this product. The `status` value drives the chip
  // colour: "in_stock" | "out_of_stock" | "not_listed".
  const platformAvailability = useMemo(() => {
    return comparedPlatforms.map((platform) => {
      const platformListings = listings.filter(
        (listing) => listing.platform_id === platform.id,
      );
      const inStockCount = platformListings.filter(
        (listing) => listing.is_available,
      ).length;
      const outOfStockCount =
        platformListings.length - inStockCount;

      let status;
      if (platformListings.length === 0) {
        status = "not_listed";
      } else if (inStockCount === 0) {
        status = "out_of_stock";
      } else {
        status = "in_stock";
      }

      return {
        id: platform.id,
        name: platform.name,
        status,
        inStockCount,
        outOfStockCount,
        totalCount: platformListings.length,
      };
    });
  }, [listings, comparedPlatforms]);

  const brandName =
    brands.find(
      (brand) => brand.id === product?.brand_id,
    )?.name || "Unbranded";

  const categoryName =
    categories.find(
      (category) =>
        category.id === product?.category_id,
    )?.name || "General";

  const categorySlug = categories.find(
    (category) =>
      category.id === product?.category_id,
  )?.slug;

  useEffect(() => {
    if (!product?.id || !categorySlug) {
      return undefined;
    }

    let isMounted = true;

    async function loadRelatedProducts() {
      setIsLoadingRelated(true);

      try {
        const relatedData = await getProducts({
          category_slug: categorySlug,
          page: 1,
          page_size: 9,
          sort_by: "price_asc",
          // Suggest only phones that can be bought right now.
          is_available: true,
        });

        if (!isMounted) {
          return;
        }

        const relatedItems = extractItems(relatedData)
          .filter((item) => item.id !== product.id)
          .sort(
            (firstItem, secondItem) =>
              Number(
                secondItem.brand_id === product.brand_id,
              ) -
              Number(
                firstItem.brand_id === product.brand_id,
              ),
          )
          .slice(0, 4)
          .map((item) => ({
            ...item,
            brand_name:
              brands.find(
                (brand) => brand.id === item.brand_id,
              )?.name || "Unbranded",
          }));

        setRelatedProducts(relatedItems);
      } catch {
        if (isMounted) {
          setRelatedProducts([]);
        }
      } finally {
        if (isMounted) {
          setIsLoadingRelated(false);
        }
      }
    }

    loadRelatedProducts();

    return () => {
      isMounted = false;
    };
  }, [brands, categorySlug, product?.brand_id, product?.id]);

  const availableListings = listings.filter(
    (listing) =>
      listing.is_available &&
      toFiniteNumber(listing.current_price) !== null,
  );

  const lowestListing =
    availableListings.length > 0
      ? availableListings.reduce(
          (lowestItem, currentItem) =>
            toFiniteNumber(
              currentItem.current_price,
            ) <
            toFiniteNumber(
              lowestItem.current_price,
            )
              ? currentItem
              : lowestItem,
        )
      : null;

  const historicalPrices = useMemo(
    () =>
      (priceHistory?.listings || [])
        .flatMap((listing) => listing.points || [])
        .map((point) => toFiniteNumber(point.price))
        .filter((price) => price !== null),
    [priceHistory],
  );

  const historicalMinimum =
    historicalPrices.length > 0
      ? Math.min(...historicalPrices)
      : null;

  const historicalMaximum =
    historicalPrices.length > 0
      ? Math.max(...historicalPrices)
      : null;

  const historicalAverage =
    historicalPrices.length > 0
      ? historicalPrices.reduce(
          (total, price) => total + price,
          0,
        ) / historicalPrices.length
      : null;

  const defaultCurrency =
    lowestListing?.currency ||
    listings[0]?.currency ||
    "PKR";

  const variants = Array.isArray(product?.variants)
    ? product.variants
    : [];

  const productImages = useMemo(
    () => collectProductImages(product, listingResponse),
    [product, listingResponse],
  );

  const specifications = buildSpecifications(product);
  const productHighlights = buildProductHighlights(
    specifications,
  );

  if (isLoading) {
    return (
      <RouteLoadingState message="Loading product comparison and price intelligence..." />
    );
  }

  if (errorMessage || !product) {
    return (
      <section className="grid min-h-[calc(100vh-145px)] place-items-center bg-vextro-canvas px-4 py-16">
        <div className="w-full max-w-xl rounded-3xl border border-red-200 bg-white p-8 text-center shadow-vextro">
          <span className="mx-auto grid size-16 place-items-center rounded-2xl bg-red-50 text-3xl">
            !
          </span>

          <h1 className="mt-6 text-3xl font-black text-vextro-ink">
            Product could not be loaded
          </h1>

          <p className="mt-3 text-sm leading-7 text-vextro-muted">
            {errorMessage}
          </p>

          <Link
            className="mt-7 inline-flex min-h-12 items-center justify-center rounded-xl bg-vextro-primary px-6 text-sm font-black text-white"
            to="/products"
          >
            Return to Products
          </Link>
        </div>
      </section>
    );
  }

  const displayModel =
    product.model && product.model.length <= 80
      ? product.model
      : product.name;

  return (
    <section className="relative overflow-hidden bg-vextro-canvas py-12 sm:py-16 lg:py-20">
      <div className="pointer-events-none absolute -right-48 top-0 size-[460px] rounded-full bg-blue-300/15 blur-3xl" />

      <div className="relative mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <nav className="mb-8 flex flex-wrap items-center gap-2 text-xs font-semibold text-vextro-muted">
          <Link
            className="transition hover:text-vextro-primary"
            to="/"
          >
            Home
          </Link>

          <span>/</span>

          <Link
            className="transition hover:text-vextro-primary"
            to="/products"
          >
            Products
          </Link>

          <span>/</span>

          <span className="text-vextro-ink">
            {product.name}
          </span>
        </nav>

        <div className="grid gap-8 lg:grid-cols-[0.9fr_1.1fr]">
          <div>
            <div className="grid min-h-[430px] place-items-center overflow-hidden rounded-3xl border border-vextro-border bg-white p-8 shadow-sm">
              {selectedImage ? (
                <img
                  className="max-h-[390px] w-full object-contain"
                  src={selectedImage}
                  alt={product.name}
                  referrerPolicy="no-referrer"
                  onError={() => setSelectedImage("")}
                />
              ) : (
                <div className="flex flex-col items-center gap-4 text-vextro-muted">
                  <span className="grid size-28 place-items-center rounded-[32px] bg-gradient-to-br from-vextro-primary to-violet-600 text-5xl font-black text-white shadow-vextro">
                    {product.name
                      .charAt(0)
                      .toUpperCase()}
                  </span>

                  <p className="text-sm font-semibold">
                    Product image unavailable
                  </p>
                </div>
              )}
            </div>

            {productImages.length > 1 ? (
              <div className="mt-4 grid grid-cols-4 gap-3 sm:grid-cols-5">
                {productImages.map((image) => (
                  <button
                    className={`grid aspect-square place-items-center overflow-hidden rounded-2xl border bg-white p-2 transition ${
                      selectedImage === image.image_url
                        ? "border-2 border-vextro-primary shadow-md"
                        : "border-vextro-border hover:border-blue-200"
                    }`}
                    key={image.id}
                    type="button"
                    onClick={() =>
                      setSelectedImage(image.image_url)
                    }
                  >
                    <img
                      className="h-full w-full object-contain"
                      src={image.image_url}
                      loading="lazy"
                      referrerPolicy="no-referrer"
                      alt={
                        image.alt_text ||
                        product.name
                      }
                    />
                  </button>
                ))}
              </div>
            ) : null}
          </div>

          <div className="rounded-3xl border border-vextro-border bg-white p-7 shadow-sm sm:p-9">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-full bg-blue-50 px-3 py-1.5 text-[10px] font-black uppercase tracking-[0.14em] text-vextro-primary">
                {brandName}
              </span>

              <span className="rounded-full bg-vextro-canvas px-3 py-1.5 text-[10px] font-black uppercase tracking-[0.14em] text-vextro-muted">
                {categoryName}
              </span>

              <span
                className={`rounded-full px-3 py-1.5 text-[10px] font-black ${
                  product.is_active
                    ? "bg-emerald-50 text-emerald-700"
                    : "bg-red-50 text-red-700"
                }`}
              >
                {product.is_active
                  ? "Active product"
                  : "Inactive product"}
              </span>
            </div>

            <h1 className="mt-6 text-4xl font-black leading-[1.03] tracking-[-0.05em] text-vextro-ink sm:text-5xl">
              {product.name}
            </h1>

            {displayModel ? (
              <p className="mt-3 text-base font-bold text-vextro-primary">
                Model: {displayModel}
              </p>
            ) : null}

            <p className="mt-6 text-sm leading-7 text-vextro-muted sm:text-base">
              {product.description ||
                "Marketplace listings and historical price intelligence for this standardized VEXTRO product."}
            </p>

            <div className="mt-8 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-2xl bg-vextro-canvas p-4">
                <span className="text-[10px] font-black uppercase tracking-wide text-vextro-muted">
                  Listings
                </span>

                <strong className="mt-2 block text-2xl font-black text-vextro-ink">
                  {listings.length}
                </strong>
              </div>

              <div className="rounded-2xl bg-vextro-canvas p-4">
                <span className="text-[10px] font-black uppercase tracking-wide text-vextro-muted">
                  Available
                </span>

                <strong className="mt-2 block text-2xl font-black text-emerald-600">
                  {availableListings.length}
                </strong>
              </div>

              <div className="rounded-2xl bg-vextro-canvas p-4">
                <span className="text-[10px] font-black uppercase tracking-wide text-vextro-muted">
                  Variants
                </span>

                <strong className="mt-2 block text-2xl font-black text-vextro-primary">
                  {variants.length}
                </strong>
              </div>

              <div className="rounded-2xl bg-vextro-canvas p-4">
                <span className="text-[10px] font-black uppercase tracking-wide text-vextro-muted">
                  Snapshots
                </span>

                <strong className="mt-2 block text-2xl font-black text-violet-600">
                  {priceHistory?.total_points || 0}
                </strong>
              </div>
            </div>

            <div className="mt-8 rounded-2xl border border-emerald-200 bg-emerald-50 p-5">
              
              <span className="text-[10px] font-black uppercase tracking-wide text-emerald-700">
                Lowest current marketplace price
              </span>

              <strong className="mt-2 block text-3xl font-black tracking-tight text-emerald-700">
                {lowestListing
                  ? formatPrice(
                      lowestListing.current_price,
                      lowestListing.currency,
                    )
                  : "No available offer"}
              </strong>

              {lowestListing ? (
                <p className="mt-2 text-xs font-semibold text-emerald-700">
                  Available on{" "}
                  {platformNames.get(
                    lowestListing.platform_id,
                  ) ||
                    `Platform ${lowestListing.platform_id}`}
                </p>
              ) : null}

              <div className="mt-4 flex flex-wrap gap-2">
                <a
                  className="rounded-full bg-white px-3 py-1.5 text-[11px] font-black text-vextro-primary"
                  href="#price-forecast"
                >
                  {priceForecast?.status === "available"
                    ? `Price forecast ${formatPrice(
                        priceForecast.forecast?.[0]?.predicted_price,
                        priceForecast.currency || "PKR",
                      )}`
                    : "Price forecast"}
                </a>
                <a
                  className="rounded-full bg-white px-3 py-1.5 text-[11px] font-black text-vextro-ink"
                  href="#review-insights"
                >
                  Sentiment
                </a>
                <a
                  className="rounded-full bg-white px-3 py-1.5 text-[11px] font-black text-red-700"
                  href="#fake-review-detection"
                >
                  Fake review detection
                </a>
              </div>
            </div>
            <CreatePriceAlertCard
              product={product}
              listings={listings}
              platformNames={platformNames}
              lowestListing={lowestListing}
              onAlertCreated={refreshPersonalizedGuidance}
            />
          </div>
        </div>

        <PriceForecastCard
          history={priceHistory}
          forecast={priceForecast}
        />

        <FakeReviewDetectionCard productId={product.id} />

        {variants.length > 0 ? (
          <section className="mt-10 rounded-3xl border border-vextro-border bg-white p-7 shadow-sm sm:p-9">
            <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
              Product Variants
            </span>

            <h2 className="mt-3 text-3xl font-black tracking-tight text-vextro-ink">
              Available configurations
            </h2>

            <div className="mt-6 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {variants.map((variant) => (
                <article
                  className="rounded-2xl border border-vextro-border bg-vextro-canvas p-5"
                  key={variant.id}
                >
                  <div className="flex items-center justify-between gap-4">
                    <strong className="text-sm font-black text-vextro-ink">
                      {variant.sku ||
                        variant.color ||
                        `Variant ${variant.id}`}
                    </strong>

                    <span className="rounded-full bg-white px-3 py-1 text-[10px] font-black capitalize text-vextro-muted">
                      {variant.condition}
                    </span>
                  </div>

                  <div className="mt-4 flex flex-wrap gap-2">
                    {variantIdentityChips(variant).map((chip) => (
                      <span
                        className="rounded-lg bg-white px-3 py-2 text-xs font-bold text-vextro-ink"
                        key={chip}
                      >
                        {chip}
                      </span>
                    ))}

                    {variant.color ? (
                      <span className="rounded-lg bg-white px-3 py-2 text-xs font-bold text-vextro-ink">
                        {variant.color}
                      </span>
                    ) : null}
                  </div>
                </article>
              ))}
            </div>
          </section>
        ) : null}

        <section className="mt-10">
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
            <div>
              <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
                Marketplace Comparison
              </span>

              <h2 className="mt-3 text-3xl font-black tracking-tight text-vextro-ink sm:text-4xl">
                Compare current offers
              </h2>

              <p className="mt-3 text-sm leading-7 text-vextro-muted">
                Prices, availability and seller information are
                loaded from the VEXTRO marketplace catalog.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {priceRefresh === "checking" ? (
                <span className="flex items-center gap-2 rounded-full border border-blue-200 bg-blue-50 px-4 py-2 text-xs font-black text-vextro-primary">
                  <span className="size-2 animate-pulse rounded-full bg-vextro-primary" />
                  Checking latest prices…
                </span>
              ) : null}

              {priceRefresh === "updated" ? (
                <span className="rounded-full border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs font-black text-emerald-700">
                  ✓ Prices checked just now
                </span>
              ) : null}

              <span className="rounded-full border border-vextro-border bg-white px-4 py-2 text-xs font-black text-vextro-muted">
                {listingResponse?.total || 0}{" "}
                {listingResponse?.total === 1 ? "offer" : "offers"}
              </span>
            </div>
          </div>

          {platformAvailability.length > 0 ? (
            <div className="mt-6 flex flex-wrap items-stretch gap-3">
              {platformAvailability.map((entry) => {
                const styles = {
                  in_stock:
                    "border-emerald-200 bg-emerald-50 text-emerald-800",
                  out_of_stock:
                    "border-red-200 bg-red-50 text-red-800",
                  not_listed:
                    "border-slate-200 bg-slate-50 text-slate-600",
                }[entry.status];

                const dotStyles = {
                  in_stock: "bg-emerald-500",
                  out_of_stock: "bg-red-500",
                  not_listed: "bg-slate-400",
                }[entry.status];

                const message = {
                  in_stock:
                    entry.outOfStockCount > 0
                      ? `${entry.inStockCount} in stock · ${entry.outOfStockCount} unavailable`
                      : `${entry.inStockCount} in stock`,
                  out_of_stock: `Out of stock (${entry.outOfStockCount} listing${entry.outOfStockCount === 1 ? "" : "s"})`,
                  not_listed: "Not currently listed",
                }[entry.status];

                return (
                  <div
                    className={`flex min-w-[180px] flex-1 items-center gap-3 rounded-2xl border px-4 py-3 ${styles}`}
                    key={entry.id}
                  >
                    <span
                      className={`inline-block size-2.5 shrink-0 rounded-full ${dotStyles}`}
                    />
                    <div className="min-w-0">
                      <div className="text-[10px] font-black uppercase tracking-[0.14em]">
                        {entry.name}
                      </div>
                      <div className="mt-0.5 text-sm font-bold">
                        {message}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : null}

          {listings.length > 0 ? (
            <div className="mt-7 grid gap-5">
              {listings
                .slice()
                .sort(
                  (firstListing, secondListing) =>
                    (toFiniteNumber(
                      firstListing.current_price,
                    ) ?? Number.MAX_VALUE) -
                    (toFiniteNumber(
                      secondListing.current_price,
                    ) ?? Number.MAX_VALUE),
                )
                .map((listing) => (
                  <MarketplaceListingCard
                    key={listing.id}
                    listing={listing}
                    productName={product.name}
                    showsMemory={statesMemory(productCategorySlug)}
                    platformName={
                      platformNames.get(
                        listing.platform_id,
                      ) ||
                      `Platform ${listing.platform_id}`
                    }
                    isLowest={
                      listing.id === lowestListing?.id
                    }
                    sellerTrust={
                      listing.seller_id != null
                        ? sellerTrust[listing.seller_id] ?? null
                        : null
                    }
                  />
                ))}

              {missingMarketplacePlatforms.map((platform) => {
                const destination = getMarketplaceDestination(
                  {
                    title: product.name,
                    product_url: "",
                  },
                  platform.name,
                );

                return (
                  <article
                    className="rounded-3xl border border-dashed border-slate-300 bg-white p-6 shadow-sm sm:p-8"
                    key={platform.id}
                  >
                    <div className="flex flex-col justify-between gap-5 sm:flex-row sm:items-center">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded-full bg-slate-100 px-3 py-1.5 text-[10px] font-black uppercase tracking-wide text-vextro-muted">
                            {platform.name}
                          </span>
                          <span className="rounded-full bg-amber-50 px-3 py-1.5 text-[10px] font-black uppercase tracking-wide text-amber-700">
                            No exact offer found
                          </span>
                        </div>

                        <h3 className="mt-4 text-lg font-black text-vextro-ink">
                          {product.name} is not currently matched on {platform.name}
                        </h3>

                        <p className="mt-2 text-sm leading-6 text-vextro-muted">
                          VEXTRO did not find the same model in the latest {platform.name} catalog. You can still search the marketplace directly.
                        </p>
                      </div>

                      <a
                        className="inline-flex min-h-11 shrink-0 items-center justify-center gap-2 rounded-xl border border-vextro-border bg-white px-5 text-sm font-black text-vextro-primary transition hover:border-blue-200 hover:bg-blue-50"
                        href={destination.url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Search on {platform.name}
                        <span>↗</span>
                      </a>
                    </div>
                  </article>
                );
              })}
            </div>
          ) : (
            <div className="mt-7 rounded-3xl border border-dashed border-slate-300 bg-white p-10 text-center">
              <h3 className="text-xl font-black text-vextro-ink">
                No marketplace listings found
              </h3>

              <p className="mt-2 text-sm text-vextro-muted">
                Offers will appear after marketplace data is
                imported.
              </p>
            </div>
          )}
        </section>

        <section className="mt-10 rounded-3xl border border-vextro-border bg-white p-6 shadow-sm sm:p-9">
          <div className="flex flex-col justify-between gap-5 lg:flex-row lg:items-end">
            <div>
              <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
                Price Intelligence
              </span>

              <h2 className="mt-3 text-3xl font-black tracking-tight text-vextro-ink sm:text-4xl">
                Historical price movement
              </h2>

              <p className="mt-3 text-sm leading-7 text-vextro-muted">
                Every marketplace snapshot is preserved instead
                of replacing previous prices.
              </p>
            </div>

            <div className="grid grid-cols-3 gap-2">
              <div className="rounded-xl bg-vextro-canvas p-3 text-center">
                <span className="block text-[9px] font-black uppercase text-vextro-muted">
                  Minimum
                </span>

                <strong className="mt-1 block text-xs font-black text-emerald-600">
                  {formatPrice(
                    historicalMinimum,
                    defaultCurrency,
                  )}
                </strong>
              </div>

              <div className="rounded-xl bg-vextro-canvas p-3 text-center">
                <span className="block text-[9px] font-black uppercase text-vextro-muted">
                  Average
                </span>

                <strong className="mt-1 block text-xs font-black text-vextro-primary">
                  {formatPrice(
                    historicalAverage,
                    defaultCurrency,
                  )}
                </strong>
              </div>

              <div className="rounded-xl bg-vextro-canvas p-3 text-center">
                <span className="block text-[9px] font-black uppercase text-vextro-muted">
                  Maximum
                </span>

                <strong className="mt-1 block text-xs font-black text-red-600">
                  {formatPrice(
                    historicalMaximum,
                    defaultCurrency,
                  )}
                </strong>
              </div>
            </div>
          </div>

          <div className="mt-8">
            <PriceHistoryChart history={priceHistory} />
          </div>
        </section>

        <ReviewInsightsCard productId={product.id} />

        <BuyTimeGuidanceCard guidance={buyGuidance} />

        <ReviewsPanel
          key={product.id}
          productId={product.id}
          listings={listings}
          platformNames={platformNames}
        />

        {specifications.length > 0 ? (
          <section className="mt-10">
            <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
              Product Information
            </span>

            <h2 className="mt-3 text-3xl font-black tracking-tight text-vextro-ink">
              Specifications
            </h2>

            <dl className="mt-7 grid gap-px overflow-hidden rounded-2xl border border-vextro-border bg-vextro-border md:grid-cols-2">
              {specifications.map(
                ([attribute, value]) => (
                  <div
                    className="grid min-h-16 grid-cols-[minmax(105px,0.65fr)_minmax(0,1.35fr)] items-start gap-4 bg-white p-4 sm:grid-cols-[minmax(150px,0.75fr)_minmax(0,1.25fr)]"
                    key={attribute}
                  >
                    <dt className="text-sm font-medium text-vextro-muted">
                      {formatAttributeLabel(attribute)}
                    </dt>

                    <dd className="min-w-0 text-sm font-semibold leading-6 text-vextro-ink">
                      {value}
                    </dd>
                  </div>
                ),
              )}
            </dl>
          </section>
        ) : null}

        <section className="mt-12">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
                You may also like
              </span>

              <h2 className="mt-2 text-3xl font-black tracking-tight text-vextro-ink">
                Related products
              </h2>
            </div>

            <Link
              className="text-sm font-black text-vextro-primary transition hover:text-emerald-700"
              to={
                categorySlug
                  ? `/products?category=${categorySlug}`
                  : "/products"
              }
            >
              View all {categoryName} →
            </Link>
          </div>

          {isLoadingRelated ? (
            <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {[0, 1, 2, 3].map((item) => (
                <div
                  className="h-80 animate-pulse rounded-2xl border border-vextro-border bg-white"
                  key={item}
                />
              ))}
            </div>
          ) : relatedProducts.length > 0 ? (
            <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {relatedProducts.map((relatedProduct) => (
                <RelatedProductCard
                  key={relatedProduct.id}
                  product={relatedProduct}
                />
              ))}
            </div>
          ) : (
            <div className="mt-6 rounded-2xl border border-dashed border-vextro-border bg-white px-6 py-10 text-center text-sm font-semibold text-vextro-muted">
              More products from this category will appear here as they are added.
            </div>
          )}
        </section>

        <section className="mt-12">
            <h2 className="text-2xl font-black tracking-tight text-vextro-ink">
              About {product.name}
            </h2>

            <div className="mt-5 rounded-2xl border border-vextro-border bg-white p-6 shadow-sm sm:p-8">
              <p className={`${productHighlights.length > 0 ? "mb-6" : ""} max-w-5xl text-sm font-medium leading-7 text-vextro-muted`}>
                {product.description ||
                  `${product.name} is listed in VEXTRO's normalized catalog. Current availability, marketplace offers and price history are shown above so you can compare before buying.`}
              </p>

              {productHighlights.length > 0 ? (
                <div>
                  <h3 className="text-sm font-black text-vextro-ink">
                    Key Features:
                  </h3>

                  <ul className="mt-4 space-y-2.5 pl-5 text-sm leading-6 text-slate-700">
                    {productHighlights.map(
                      ({ label, value }, index) => (
                        <li
                          className="list-disc marker:text-vextro-primary"
                          key={`${label}-${value}-${index}`}
                        >
                          {label ? (
                            <strong className="font-black text-vextro-ink">
                              {label}: {" "}
                            </strong>
                          ) : null}
                          <span>{value}</span>
                        </li>
                      ),
                    )}
                  </ul>
                </div>
              ) : null}
            </div>
        </section>
      </div>
    </section>
  );
}

export default ProductDetailPage;
