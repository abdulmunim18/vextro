import { formatNumber } from "../utils/smeDashboard";
import { SMEChange, SMEProductImage } from "./SMEDashboardParts";

export default function SMETopProductsTable({ items, days }) {
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full min-w-[390px] text-xs">
        <thead>
          <tr className="bg-(--sme-soft) text-[10px]">
            <th className="whitespace-nowrap px-1.5 py-2.5 text-left font-semibold">Product</th>
            <th className="whitespace-nowrap px-1.5 py-2.5 text-right font-semibold">
              Revenue (PKR)
            </th>
            <th className="whitespace-nowrap px-1.5 py-2.5 text-right font-semibold">Units Sold</th>
            <th className="whitespace-nowrap px-1.5 py-2.5 text-right font-semibold">
              {days === 7 ? "vs Last 7 Days" : `vs Previous ${days} Days`}
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-(--sme-line)">
          {items.map((item) => (
            <tr key={item.product.business_product_id}>
              <td className="px-1.5 py-2">
                <span className="flex items-center gap-3 font-semibold">
                  <SMEProductImage className="size-8" product={item.product} />
                  <span className="line-clamp-2">{item.product.name}</span>
                </span>
              </td>
              <td className="px-1.5 py-2 text-right tabular-nums">
                {formatNumber(item.revenue)}
              </td>
              <td className="px-1.5 py-2 text-right tabular-nums">
                {formatNumber(item.units_sold)}
              </td>
              <td className="px-1.5 py-2 text-right">
                {item.change_percentage === null ? (
                  <span
                    className="text-(--sme-muted)"
                    title="There were no sales in the previous period"
                  >
                    New
                  </span>
                ) : (
                  <SMEChange value={item.change_percentage} />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
