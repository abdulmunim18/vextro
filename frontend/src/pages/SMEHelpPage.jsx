import { Link } from "react-router-dom";

import { SMECard, SMEPageHeader } from "../components/SMEDashboardParts";

const QUESTIONS = [
  [
    "How do I fill my dashboard?",
    "Add your products on Inventory, choose listings to monitor on Competitors, then import your sales on Integrations. Each card uses only your real data, so it stays empty until it has what it needs.",
  ],
  [
    "How is the competitiveness score calculated?",
    "It starts at 100 and loses 6 points for each 1% you are above the market average and 2 points for each 1% you are above the lowest competitor. Good is 75 or more, Below Avg. is 60 to 74 and Poor is under 60. These weights are a rule of thumb, not an AI model.",
  ],
  [
    "What do the recommendations mean?",
    "Decrease Price: you are at least 1% above the market average and can still keep a 10% margin. Increase Price: your margin is under 10% with room below the average, or you are at least 3% below the lowest competitor. At Risk: a price change alone does not solve the problem. Hold Price: none of these apply. Without a cost price, margin cannot be checked. VEXTRO never changes your prices.",
  ],
  [
    "How does the demand forecast work?",
    "It uses the average daily sales of each product, spread by its weekday pattern when there are at least 14 days of history. It does not include holidays or market trends. Forecasts cover 7, 14 or 30 days.",
  ],
  [
    "Does the Reorder button place an order?",
    "No. It shows a suggested quantity and how it was calculated, and lets you copy the details for your supplier. You set the supplier lead time there, and it is not saved.",
  ],
  [
    "Why is there no trend for stock or my own price?",
    "VEXTRO stores only your current stock and price, not their history. The price chart therefore shows today's price on every day.",
  ],
  [
    "What do the Daraz and PriceOye buttons do?",
    "They limit competitor and market figures to those marketplaces. With neither selected, every marketplace is included. Your products, sales, stock and forecast do not change.",
  ],
];

export default function SMEHelpPage() {
  return (
    <>
      <SMEPageHeader
        description="How the workspace calculates its figures, and how to reach us."
        title="Help & Support"
      />
      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        <SMECard title="Common questions">
          <div className="divide-y divide-(--sme-line) border-t border-(--sme-line)">
            {QUESTIONS.map(([question, answer]) => (
              <details className="py-3" key={question}>
                <summary className="cursor-pointer text-sm font-semibold">
                  {question}
                </summary>
                <p className="mt-2 max-w-3xl text-sm leading-6 text-(--sme-muted)">
                  {answer}
                </p>
              </details>
            ))}
          </div>
        </SMECard>
        <SMECard title="Need more help?">
          <p className="text-sm leading-6 text-(--sme-muted)">
            These pages open on the main VEXTRO site.
          </p>
          <div className="mt-4 grid gap-2">
            <Link
              className="sme-primary-button grid min-h-10 place-items-center text-sm"
              to="/support"
            >
              Open support
            </Link>
            <Link
              className="sme-outline-button grid min-h-10 place-items-center text-sm"
              to="/contact"
            >
              Contact us
            </Link>
          </div>
        </SMECard>
      </div>
    </>
  );
}
