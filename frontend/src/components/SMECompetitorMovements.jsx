import { useCallback, useState } from "react";

import { useSMERequest } from "../context/useSMERequest";
import { useSMEWorkspace } from "../context/useSMEWorkspace";
import { getCompetitorMovements } from "../services/smeDashboardService";
import { formatSigned } from "../utils/smeDashboard";
import { SMECard, SMEContent, SMESparkline } from "./SMEDashboardParts";

function getTrendColor(change) {
  const number = Number(change);
  if (!number) return "var(--sme-mark-blue)";
  return number < 0 ? "var(--sme-red)" : "var(--sme-green)";
}

export default function SMECompetitorMovements({ limit = 5 }) {
  const { organization, platforms } = useSMEWorkspace();
  const organizationId = organization.id;
  const [days, setDays] = useState(7);
  const request = useSMERequest(
    useCallback(
      () => getCompetitorMovements(organizationId, { days, platforms }),
      [organizationId, days, platforms],
    ),
  );
  const items = request.data?.items || [];

  return (
    <SMECard
      action={
        <label>
          <span className="sr-only">Movement period</span>
          <select
            className="sme-field !min-h-8 !w-28 !px-1.5 !text-xs"
            onChange={(event) => setDays(Number(event.target.value))}
            value={days}
          >
            <option value="7">Last 7 Days</option>
            <option value="14">Last 14 Days</option>
            <option value="30">Last 30 Days</option>
          </select>
        </label>
      }
      info="Price changes are counted once for each listing you monitor. The trend is the competitor's average price against the start of the period: red is falling, green is rising and blue is unchanged."
      title="Top Competitor Movements"
    >
      <SMEContent
        empty="Monitor competitor listings to see their price changes."
        isEmpty={items.length === 0}
        request={request}
      >
        <table className="w-full text-xs">
          <thead>
            <tr className="border-y border-(--sme-line) bg-(--sme-soft) text-[11px]">
              <th className="px-2 py-2.5 text-left font-semibold">
                Competitor
              </th>
              <th className="px-2 py-2.5 text-center font-semibold">
                Price Changes
              </th>
              <th className="px-2 py-2.5 text-right font-semibold">Trend</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-(--sme-line)">
            {items.slice(0, limit).map((item) => (
              <tr key={`${item.competitor}:${item.platform}`}>
                <td className="px-2 py-2.5">
                  <span className="line-clamp-1">{item.competitor}</span>
                  {item.competitor !== item.platform ? (
                    <span className="text-[10px] text-(--sme-muted)">
                      {item.platform}
                    </span>
                  ) : null}
                </td>
                <td
                  className={`px-2 py-2.5 text-center ${
                    item.price_changes > 0
                      ? "font-semibold text-(--sme-green)"
                      : "text-(--sme-muted)"
                  }`}
                >
                  {item.price_changes > 0 ? "+" : ""}
                  {item.price_changes}
                </td>
                <td
                  className="px-2 py-2.5"
                  title={
                    item.average_change_percentage === null
                      ? "Not enough price history"
                      : `Average price ${formatSigned(item.average_change_percentage)}%`
                  }
                >
                  <span className="flex justify-end">
                    <SMESparkline
                      className="h-6 w-20"
                      color={getTrendColor(item.average_change_percentage)}
                      label="Price index, 100 at the start"
                      points={item.trend}
                    />
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </SMEContent>
    </SMECard>
  );
}
