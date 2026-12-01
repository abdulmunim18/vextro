import { useEffect, useRef, useState } from "react";

import { formatNumber } from "../utils/smeDashboard";

const DURATION_MS = 600;

// Counts from the previous value to a new one. Screen readers get only the
// final value, and people who prefer less motion see no animation.
export default function CountUp({ value }) {
  const previous = useRef(0);
  const [shown, setShown] = useState(value);

  useEffect(() => {
    const from = previous.current;
    previous.current = value;

    const prefersLessMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    const startedAt = performance.now();
    let frameId = 0;

    function step(now) {
      // A hidden tab gets no frames, so it must not be left on an old value.
      const progress =
        prefersLessMotion || from === value || document.hidden
          ? 1
          : Math.min(1, (now - startedAt) / DURATION_MS);
      const eased = 1 - (1 - progress) ** 3;
      setShown(Math.round(from + (value - from) * eased));
      if (progress < 1) frameId = requestAnimationFrame(step);
    }

    frameId = requestAnimationFrame(step);
    const finishId = window.setTimeout(
      () => setShown(value),
      DURATION_MS + 100,
    );

    return () => {
      cancelAnimationFrame(frameId);
      window.clearTimeout(finishId);
    };
  }, [value]);

  return (
    <>
      <span aria-hidden="true">{formatNumber(shown)}</span>
      <span className="sr-only">{formatNumber(value)}</span>
    </>
  );
}
