import { Link } from "react-router-dom";

function AssignedModules({ isConsumer, isSme }) {
  const modules = [
    {
      code: "6.4",
      title: "Price forecast",
      detail: "The saved price model’s 14-day forecast, on the product page.",
      to: "/products/1#price-forecast",
      action: "Open the forecast",
    },
    {
      code: "6.5",
      title: "Sentiment",
      detail: "Review text scored as positive, neutral, or negative, under the forecast.",
      to: "/products/1#review-insights",
      action: "Open sentiment",
    },
    {
      code: "6.6",
      title: "Recommendations",
      detail: isConsumer
        ? "A ranked list for the shopper account you are signed in with."
        : "Open this with the shopper account demo.consumer@vextro.com.",
      to: isConsumer ? "/recommendations" : "/login",
      action: isConsumer ? "Open recommendations" : "Sign in as a shopper",
    },
    {
      code: "6.9",
      title: "Inventory advice",
      detail: isSme
        ? "Reorder quantity from this store’s own sales, in the SME workspace."
        : "Open this with the business account demo.sme@vextro.com.",
      to: isSme ? "/sme#inventory-advice" : "/login",
      action: isSme ? "Open inventory advice" : "Sign in as a business",
    },
  ];

  return (
    <section id="assigned-modules" className="mt-10 scroll-mt-32">
      <span className="text-xs font-black uppercase tracking-[0.18em] text-vextro-primary">
        Assigned modules
      </span>
      <h2 className="mt-3 text-2xl font-black tracking-tight text-vextro-ink">
        Price, sentiment, recommendations, and inventory
      </h2>
      <div className="mt-5 grid gap-4 md:grid-cols-2">
        {modules.map((module) => (
          <article
            key={module.code}
            className="flex flex-col rounded-2xl border border-vextro-border bg-white p-5 shadow-sm"
          >
            <span className="text-[10px] font-black uppercase tracking-[0.14em] text-vextro-muted">
              Module {module.code}
            </span>
            <h3 className="mt-2 text-lg font-black text-vextro-ink">{module.title}</h3>
            <p className="mt-2 flex-1 text-sm leading-6 text-vextro-muted">{module.detail}</p>
            <Link
              className="mt-4 inline-flex w-fit rounded-xl bg-vextro-canvas px-4 py-2 text-xs font-black text-vextro-primary hover:bg-emerald-50"
              to={module.to}
            >
              {module.action}
            </Link>
          </article>
        ))}
      </div>
    </section>
  );
}

export default AssignedModules;
