import { useCallback, useEffect, useId, useRef, useState } from "react";

import { useSMERequest } from "../context/useSMERequest";
import { searchProducts } from "../services/consumerService";
import { formatRupees } from "../utils/consumerDisplay";
import { SMEProductImage } from "./SMEDashboardParts";
import SMEIcon from "./SMEIcon";

const SUGGESTION_COUNT = 6;

function Suggestions({ query, listId, activeIndex, onItems, onChoose }) {
  const request = useSMERequest(
    useCallback(
      () => searchProducts({ search: query, page_size: SUGGESTION_COUNT }),
      [query],
    ),
  );
  const items = request.isLoading ? null : request.data?.items;

  useEffect(() => {
    onItems(items || []);
  }, [items, onItems]);

  if (request.error) {
    return (
      <p className="p-4 text-sm text-(--sme-red)" role="alert">
        {request.error}
      </p>
    );
  }

  if (!items) {
    return <p className="p-4 text-sm text-(--sme-muted)">Searching...</p>;
  }

  if (items.length === 0) {
    return (
      <p className="p-4 text-sm text-(--sme-muted)">
        No products match “{query}”.
      </p>
    );
  }

  return (
    <ul className="p-2" id={listId} role="listbox">
      {items.map((product, index) => (
        <li
          aria-selected={index === activeIndex}
          className={`flex cursor-pointer items-center gap-3 rounded-md p-2 text-sm hover:bg-(--sme-accent-soft) ${
            index === activeIndex ? "bg-(--sme-accent-soft)" : ""
          }`}
          id={`${listId}-${index}`}
          key={product.id}
          // Choosing on mouse down keeps the focus in the search box.
          onMouseDown={(event) => {
            event.preventDefault();
            onChoose(product);
          }}
          role="option"
        >
          <SMEProductImage
            className="size-10"
            product={{ image_url: product.primary_image_url }}
          />
          <span className="min-w-0 flex-1 truncate font-medium">
            {product.name}
          </span>
          <span className="shrink-0 text-xs font-semibold text-(--sme-green)">
            {product.lowest_price
              ? formatRupees(product.lowest_price)
              : "Out of stock"}
          </span>
        </li>
      ))}
    </ul>
  );
}

// A product search with suggestions. Arrow keys move through them and Enter
// chooses one. Without a choice, Enter calls onSubmit when it is given.
export default function ProductSearchBox({
  label,
  placeholder,
  onChoose,
  onSubmit,
  shortcut = false,
  className = "",
}) {
  const inputId = useId();
  const listId = useId();
  const inputRef = useRef(null);
  const containerRef = useRef(null);
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [isOpen, setIsOpen] = useState(false);
  const [items, setItems] = useState([]);
  const [activeIndex, setActiveIndex] = useState(-1);

  useEffect(() => {
    const timeoutId = window.setTimeout(() => {
      setQuery(text.trim());
      setActiveIndex(-1);
    }, 250);
    return () => window.clearTimeout(timeoutId);
  }, [text]);

  useEffect(() => {
    function closeOutside(event) {
      if (!containerRef.current?.contains(event.target)) setIsOpen(false);
    }

    function handleShortcut(event) {
      if (
        shortcut &&
        (event.ctrlKey || event.metaKey) &&
        event.key.toLowerCase() === "k"
      ) {
        event.preventDefault();
        inputRef.current?.focus();
        inputRef.current?.select();
      }
    }

    document.addEventListener("mousedown", closeOutside);
    document.addEventListener("keydown", handleShortcut);

    return () => {
      document.removeEventListener("mousedown", closeOutside);
      document.removeEventListener("keydown", handleShortcut);
    };
  }, [shortcut]);

  function choose(product) {
    setIsOpen(false);
    setText("");
    onChoose(product);
  }

  function handleKeyDown(event) {
    // Suggestions belong to the text they were loaded for.
    const isCurrent = isOpen && text.trim() === query;

    if (event.key === "Escape") {
      setIsOpen(false);
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      if (!isCurrent || items.length === 0) return;
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActiveIndex((current) =>
        current < 0
          ? step > 0
            ? 0
            : items.length - 1
          : (current + step + items.length) % items.length,
      );
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (isCurrent && items[activeIndex]) {
        choose(items[activeIndex]);
      } else if (onSubmit) {
        setIsOpen(false);
        onSubmit(text.trim());
      }
    }
  }

  const showsList = isOpen && text.trim() !== "";

  return (
    <div className={`relative ${className}`} ref={containerRef}>
      <label className="sr-only" htmlFor={inputId}>
        {label}
      </label>
      <span className="pointer-events-none absolute inset-y-0 left-4 grid place-items-center text-(--sme-muted)">
        <SMEIcon name="search" />
      </span>
      <input
        aria-activedescendant={
          showsList && activeIndex >= 0 ? `${listId}-${activeIndex}` : undefined
        }
        aria-autocomplete="list"
        aria-controls={listId}
        aria-expanded={showsList}
        autoComplete="off"
        className={`sme-field !min-h-12 !pl-12 ${shortcut ? "md:!pr-20" : ""}`}
        id={inputId}
        maxLength={200}
        onChange={(event) => {
          setText(event.target.value);
          setIsOpen(true);
        }}
        onFocus={() => setIsOpen(true)}
        onKeyDown={handleKeyDown}
        placeholder={placeholder}
        ref={inputRef}
        role="combobox"
        type="text"
        value={text}
      />
      {shortcut ? (
        <kbd className="pointer-events-none absolute right-3 top-1/2 hidden -translate-y-1/2 rounded bg-(--sme-soft) px-2 py-1 font-sans text-xs text-(--sme-muted) md:block">
          Ctrl + K
        </kbd>
      ) : null}
      {showsList ? (
        <div className="sme-card sme-pop absolute inset-x-0 top-full z-50 mt-2 max-h-96 overflow-y-auto shadow-xl">
          {query.length < 2 ? (
            <p className="p-4 text-sm text-(--sme-muted)">
              Type at least 2 characters.
            </p>
          ) : (
            <Suggestions
              activeIndex={activeIndex}
              listId={listId}
              onChoose={choose}
              onItems={setItems}
              query={query}
            />
          )}
          {onSubmit && text.trim() ? (
            <button
              className="sme-link flex w-full items-center justify-between border-t border-(--sme-line) p-3 text-left text-xs"
              onMouseDown={(event) => {
                event.preventDefault();
                setIsOpen(false);
                onSubmit(text.trim());
              }}
              type="button"
            >
              See all results for “{text.trim()}”
              <SMEIcon className="size-4" name="arrowRight" />
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
