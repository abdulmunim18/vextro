import {
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react";
import {
  Link,
  useLocation,
  useParams,
} from "react-router-dom";

import CatalogSurface from "../components/CatalogSurface";
import KeySpecifications from "../components/KeySpecifications";
import OfferComparison from "../components/OfferComparison";
import ProductHero from "../components/ProductHero";
import ProductTabs from "../components/ProductTabs";
import SMEIcon from "../components/SMEIcon";
import CreatePriceAlertCard from "../components/CreatePriceAlertCard";
import VariantMarketplaceOffers from "../components/VariantMarketplaceOffers";
import { buildSpecifications } from "../utils/productSpecifications";
import { buildVariantOffers, selectOffers } from "../utils/variantOffers";
import PriceHistoryChart from "../components/PriceHistoryChart";
import FakeReviewDetectionCard from "../components/FakeReviewDetectionCard";
import PriceForecastCard from "../components/PriceForecastCard";
import PriceValueCard from "../components/PriceValueCard";
import ReviewInsightsCard from "../components/ReviewInsightsCard";
import { ProductBuyGuidance } from "../components/BuyGuidance";
import RelatedProductCard from "../components/RelatedProductCard";
import ReviewsPanel from "../components/ReviewsPanel";
import RouteLoadingState from "../components/RouteLoadingState";
import { useActivityTracking } from "../context/useActivityTracking";
import { useAuth } from "../context/useAuth";
import {
  getBrands,
  getCategories,
  getPlatforms,
  getProducts,
  getProductById,
  getListingSellerTrust,
  getStoreTrust,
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
import { statesMemory } from "../utils/categories";

// The tab each link to a part of this page opens, including older links.
// Nothing chosen: every color and option, so every listing.
const NO_CHOICES = {};

const HASH_TABS = {
  "#marketplace-offers": "offers",
  "#insights": "insights",
  "#price-forecast": "insights",
  "#price-alert": "alert",
  "#review-insights": "reviews",
  "#fake-review-detection": "reviews",
  "#specifications": "specifications",
};

function scrollToTabs() {
  // Wait until the chosen tab is on the page.
  return window.setTimeout(
    () =>
      document
        .getElementById("product-tabs")
        ?.scrollIntoView({ block: "start" }),
    100,
  );
}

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
  const location = useLocation();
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

  const trackActivity = useActivityTracking();

  useEffect(() => {
    if (loadedProductId) {
      trackActivity({ eventType: "product_view", productId: loadedProductId });
    }
  }, [loadedProductId, trackActivity]);

  // A click through to a store, wherever on the page its price is shown.
  function recordStoreClick(event) {
    if (loadedProductId && event.target.closest?.("a[data-store-link]")) {
      trackActivity({ eventType: "outbound_click", productId: loadedProductId });
    }
  }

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

  // Store Trust Index, one request for every store, keyed by store code.
  // Extra information: the offers show without it.
  const [storeTrust, setStoreTrust] = useState({});
  useEffect(() => {
    let isMounted = true;
    getStoreTrust()
      .then((data) => {
        if (isMounted) {
          setStoreTrust(
            Object.fromEntries(
              (data?.stores ?? []).map((store) => [
                String(store.platform_code).toLowerCase(),
                store,
              ]),
            ),
          );
        }
      })
      .catch(() => {});
    return () => {
      isMounted = false;
    };
  }, []);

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

  const offerModel = useMemo(
    () => buildVariantOffers(product?.variants ?? [], listings),
    [product, listings],
  );
  const [choice, setChoice] = useState(null);
  const choices =
    choice && choice.productId === product?.id ? choice.values : NO_CHOICES;
  const selection = useMemo(() => {
    const chosen = selectOffers(offerModel, choices);
    // A refresh can remove the option that was chosen.
    return chosen.isFound ? chosen : selectOffers(offerModel, NO_CHOICES);
  }, [offerModel, choices]);
  const hasColor = selection.choices.color !== undefined;
  const availableListings = selection.offers;
  const lowestListing = selection.best;

  function chooseOptions(values) {
    setChoice({ productId: product.id, values });
  }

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

  const productImages = useMemo(() => {
    // Without a color, the pictures are of the offer whose price is shown.
    // A possible match can be another color, so its pictures are left out.
    const scopedImages = collectProductImages(
      null,
      hasColor ? selection.exactListings : selection.exactListings.slice(0, 1),
    );
    return scopedImages.length ? scopedImages : collectProductImages(product, null);
  }, [product, selection, hasColor]);

  // A tab the shopper chose stays until they follow another link.
  const [tabChoice, setTabChoice] = useState(null);
  const linkedTab = HASH_TABS[location.hash];
  const activeTab =
    (tabChoice?.key === location.key && tabChoice.tab) ||
    linkedTab ||
    "offers";

  useEffect(() => {
    if (!linkedTab || !loadedProductId || isLoading) return undefined;

    const timeoutId = scrollToTabs();
    return () => window.clearTimeout(timeoutId);
  }, [linkedTab, loadedProductId, isLoading, location.key]);

  const { rows: specifications, optionKeys } = buildSpecifications(
    product,
    offerModel,
    selection,
  );
  const productHighlights = buildProductHighlights(
    specifications,
  );

  // A link to another product must not show this one with its tabs.
  const isOtherProduct = product && product.id !== Number(productId);

  if (isLoading || (isOtherProduct && !errorMessage)) {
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

  function showTab(tab) {
    setTabChoice({ key: location.key, tab });
  }

  const tabs = [
    [
      "offers",
      "All offers",
      <VariantMarketplaceOffers
        key={product.id + selection.key}
        listings={selection.listings}
        platforms={platforms}
        platformNames={platformNames}
        productName={product.name}
        selectedFields={selection.fields}
        showsMemory={statesMemory(categorySlug)}
        sellerTrust={sellerTrust}
        storeTrust={storeTrust}
        priceRefresh={priceRefresh}
      />,
    ],
    [
      "insights",
      "Price insights",
      <>
        <ProductBuyGuidance
          guidance={buyGuidance}
          key={product.id}
          productId={product.id}
        />
        <PriceForecastCard history={priceHistory} forecast={priceForecast} />
        <PriceValueCard key={`value-${product.id}`} productId={product.id} />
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
      </>,
    ],
    [
      "alert",
      "Price alert",
      <CreatePriceAlertCard
        key={product.id + ":" + selection.key}
        product={product}
        listings={availableListings}
        optionText={offerModel.optionText}
        platformNames={platformNames}
        lowestListing={lowestListing}
        onAlertCreated={refreshPersonalizedGuidance}
      />,
    ],
    [
      "reviews",
      "Reviews",
      <>
        <ReviewInsightsCard productId={product.id} />
        <FakeReviewDetectionCard productId={product.id} />
        <ReviewsPanel
          key={product.id}
          productId={product.id}
          listings={listings}
          platformNames={platformNames}
        />
      </>,
    ],
    [
      "specifications",
      "Specifications",
      <section key="specifications">
        {specifications.length > 0 ? (
          <>
            <h2 className="font-bold text-vextro-ink">Specifications</h2>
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
          </>
        ) : null}
        <h2 className="mt-8 font-bold text-vextro-ink">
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
      </section>,
    ],
  ];

  return (
    <CatalogSurface>
      <div
        className="contents"
        onAuxClickCapture={recordStoreClick}
        onClickCapture={recordStoreClick}
      >
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <nav
            aria-label="Breadcrumb"
            className="flex min-w-0 flex-wrap items-center gap-3 text-xs text-(--sme-muted)"
          >
            <Link aria-label="Home" to="/">
              <SMEIcon className="size-4.5" name="home" />
            </Link>
            <SMEIcon className="size-3.5" name="chevronRight" />
            <Link className="hover:text-(--sme-accent-text)" to="/compare">
              Comparisons
            </Link>
            <SMEIcon className="size-3.5" name="chevronRight" />
            <span aria-current="page" className="text-(--sme-ink)">
              {product.name}
            </span>
          </nav>
          <Link
            className="sme-outline-button flex min-h-9 items-center gap-2 px-4 text-xs"
            to="/compare"
          >
            <SMEIcon className="size-4 rotate-180" name="arrowRight" />
            Back to Comparisons
          </Link>
        </div>

        <ProductHero
          brandName={brandName}
          images={productImages}
          key={product.id}
          offerModel={offerModel}
          onChoicesChange={chooseOptions}
          product={product}
          selection={selection}
        />

        <div className="mt-5 grid gap-5 xl:grid-cols-[minmax(0,296fr)_minmax(0,950fr)]">
          <KeySpecifications
            onShowAll={() => {
              showTab("specifications");
              scrollToTabs();
            }}
            optionKeys={optionKeys}
            specifications={specifications}
          />
          <OfferComparison
            key={product.id + selection.key}
            listings={selection.listings}
            optionText={offerModel.optionText}
            platforms={platforms}
            priceRefresh={priceRefresh}
            sellerTrust={sellerTrust}
            storeTrust={storeTrust}
            unconfirmed={selection.unconfirmed}
          />
        </div>

        <ProductTabs
          active={activeTab}
          key={`tabs-${product.id}`}
          onChange={showTab}
          tabs={tabs}
        />

        <div className="sme-panels">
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
        </div>
      </div>
    </CatalogSurface>
  );
}

export default ProductDetailPage;
