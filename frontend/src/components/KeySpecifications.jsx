import { formatAttributeLabel } from "../utils/productDisplay";
import SMEIcon from "./SMEIcon";

const MAXIMUM_SHOWN = 8;
// Other details are added only up to this many rows.
const FILLED_COUNT = 5;

// The first pattern that matches a specification's name gives its icon.
const ICONS = [
  [/^colou?r$/, "tag"],
  [/battery|power/, "battery"],
  [/camera/, "camera"],
  [/chip|processor|gpu|graphics|cpu/, "chip"],
  [/ram|memory/, "memory"],
  [/storage|capacity/, "storage"],
  [/display|screen|resolution|size/, "screen"],
];

// Shoppers look for these first, after the options they can choose.
const PRIORITY = [
  /^display$|^screen$/,
  /chipset|processor/,
  /battery/,
  /camera/,
  /storage/,
  /^ram$/,
];

function pickKeySpecifications(specifications, optionKeys) {
  const options = specifications.filter(([key]) => optionKeys.includes(key));
  const picked = PRIORITY.map((pattern) =>
    specifications.find(([key]) => pattern.test(key)),
  ).filter(Boolean);

  const main = [...new Set([...options, ...picked])];

  return main.length >= FILLED_COUNT
    ? main.slice(0, MAXIMUM_SHOWN)
    : [...new Set([...main, ...specifications])].slice(0, FILLED_COUNT);
}

// `specifications` is [[key, value], ...]. The `optionKeys` rows follow the
// chosen color, memory and so on, and come first.
export default function KeySpecifications({
  specifications,
  optionKeys,
  onShowAll,
}) {
  return (
    <section className="sme-card flex flex-col p-4">
      <h2 className="mb-3 text-[15px] font-bold">Key Specifications</h2>
      {specifications.length > 0 ? (
        <>
          <dl className="flex-1 divide-y divide-(--sme-line)">
            {pickKeySpecifications(specifications, optionKeys).map(([key, value]) => (
              <div
                className="grid grid-cols-[1.5rem_5.5rem_minmax(0,1fr)] items-center gap-3 py-3 text-xs"
                key={key}
              >
                <SMEIcon
                  className="size-5 text-(--sme-accent-text)"
                  name={
                    ICONS.find(([pattern]) => pattern.test(key))?.[1] || "info"
                  }
                />
                <dt className="font-medium">{formatAttributeLabel(key)}</dt>
                {/* The key replays the animation when the value changes. */}
                <dd
                  className="sme-rise line-clamp-2 leading-5 text-(--sme-muted)"
                  key={value}
                  title={value}
                >
                  {value}
                </dd>
              </div>
            ))}
          </dl>
          <button
            className="sme-outline-button mt-4 flex min-h-12 items-center justify-center gap-3 text-[13px] !font-semibold !text-(--sme-accent-text)"
            onClick={onShowAll}
            type="button"
          >
            View Full Specifications
            <SMEIcon className="size-4" name="arrowRight" />
          </button>
        </>
      ) : (
        <p className="grid min-h-40 flex-1 place-items-center text-center text-sm text-(--sme-muted)">
          The stores do not list specifications for this product.
        </p>
      )}
    </section>
  );
}
