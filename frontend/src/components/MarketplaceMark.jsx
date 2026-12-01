const MARKS = {
  priceoye: { letter: "P", color: "#1677d2", shape: "rounded-full" },
  shophive: { letter: "S", color: "#0f8a5f", shape: "rounded-md" },
  jalal: { letter: "J", color: "#b3261e", shape: "rounded-md" },
  friendshome: { letter: "F", color: "#7a5a00", shape: "rounded-md" },
  telemart: { letter: "T", color: "#a21caf", shape: "rounded-md" },
};

// A small colored mark for a marketplace. Its name is always shown beside it.
export default function MarketplaceMark({ code, name, className = "size-5" }) {
  if (code === "daraz") {
    return (
      <svg
        aria-hidden="true"
        className={`${className} shrink-0`}
        viewBox="0 0 24 24"
      >
        <path d="M12 1 21 6v12l-9 5-9-5V6l9-5Z" fill="#f57224" />
        <path d="M9 8v8l7-4-7-4Z" fill="#ffffff" />
      </svg>
    );
  }

  const mark = MARKS[code] || {
    letter: (name || code || "?").charAt(0).toUpperCase(),
    color: "#5b6079",
    shape: "rounded-md",
  };

  return (
    <svg
      aria-hidden="true"
      className={`${className} ${mark.shape} shrink-0`}
      viewBox="0 0 24 24"
    >
      <rect fill={mark.color} height="24" width="24" />
      <text
        dominantBaseline="central"
        fill="#ffffff"
        fontSize="14"
        fontWeight="700"
        textAnchor="middle"
        x="12"
        y="12.5"
      >
        {mark.letter}
      </text>
    </svg>
  );
}
