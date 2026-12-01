import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { useToast } from "../context/useToast";
import {
  deactivatePriceAlert,
  deletePriceAlert,
  updatePriceAlert,
} from "../services/priceAlertService";
import {
  ALERT_STATES,
  formatRupees,
  getAlertState,
} from "../utils/consumerDisplay";
import { formatNumber } from "../utils/smeDashboard";
import { getSmeErrorMessage } from "../utils/smeError";
import MarketplaceMark from "./MarketplaceMark";
import PriceAlertDialog from "./PriceAlertDialog";
import { SMEDialog, SMEProductImage } from "./SMEDashboardParts";
import SMEIcon from "./SMEIcon";

const MENU_ITEM =
  "flex min-h-9 w-full items-center gap-3 rounded-md px-3 text-left text-xs hover:bg-(--sme-soft)";

function getName(alert) {
  return alert.product?.name || alert.listing_title || "Unavailable product";
}

function AlertMenu({ alert, isBusy, onEdit, onToggle, onDelete }) {
  const buttonRef = useRef(null);
  const menuRef = useRef(null);
  const [position, setPosition] = useState(null);
  const isOpen = position !== null;
  const state = getAlertState(alert);

  useEffect(() => {
    if (!isOpen) return undefined;

    function closeOutside(event) {
      if (
        !menuRef.current?.contains(event.target) &&
        !buttonRef.current?.contains(event.target)
      ) {
        setPosition(null);
      }
    }

    function closeOnEscape(event) {
      if (event.key === "Escape") setPosition(null);
    }

    function close() {
      setPosition(null);
    }

    document.addEventListener("mousedown", closeOutside);
    document.addEventListener("keydown", closeOnEscape);
    window.addEventListener("scroll", close, true);
    window.addEventListener("resize", close);

    return () => {
      document.removeEventListener("mousedown", closeOutside);
      document.removeEventListener("keydown", closeOnEscape);
      window.removeEventListener("scroll", close, true);
      window.removeEventListener("resize", close);
    };
  }, [isOpen]);

  function run(action) {
    setPosition(null);
    action(alert);
  }

  return (
    <>
      <button
        aria-expanded={isOpen}
        aria-label={`Actions for ${getName(alert)}`}
        className="grid size-8 place-items-center rounded-md hover:bg-(--sme-soft)"
        disabled={isBusy}
        onClick={() => {
          const box = buttonRef.current.getBoundingClientRect();
          // Fixed, so a scrolling table cannot cut the menu off.
          setPosition(
            isOpen
              ? null
              : {
                  top: Math.min(box.bottom + 4, window.innerHeight - 190),
                  right: document.documentElement.clientWidth - box.right,
                },
          );
        }}
        ref={buttonRef}
        type="button"
      >
        <SMEIcon className="size-4" name="dots" />
      </button>
      {isOpen ? (
        <div
          className="sme-card sme-pop fixed z-50 w-44 p-1.5 text-left shadow-xl"
          ref={menuRef}
          style={position}
        >
          {alert.product ? (
            <Link className={MENU_ITEM} to={`/products/${alert.product.id}`}>
              <SMEIcon className="size-4" name="external" />
              View product
            </Link>
          ) : null}
          <button
            className={MENU_ITEM}
            onClick={() => run(onEdit)}
            type="button"
          >
            <SMEIcon className="size-4" name="edit" />
            Change target
          </button>
          <button
            className={MENU_ITEM}
            onClick={() => run(onToggle)}
            type="button"
          >
            <SMEIcon
              className="size-4"
              name={state === "active" ? "pause" : "play"}
            />
            {state === "active"
              ? "Pause"
              : state === "reached"
                ? "Watch again"
                : "Resume"}
          </button>
          <button
            className={`${MENU_ITEM} text-(--sme-red)`}
            onClick={() => run(onDelete)}
            type="button"
          >
            <SMEIcon className="size-4" name="trash" />
            Delete
          </button>
        </div>
      ) : null}
    </>
  );
}

// Alerts with their actions. `onChanged` reloads the list after a change.
export default function PriceAlertsTable({ alerts, onChanged }) {
  const showToast = useToast();
  const [busyId, setBusyId] = useState(null);
  const [editing, setEditing] = useState(null);
  const [deleting, setDeleting] = useState(null);

  async function run(alert, action, message) {
    setBusyId(alert.id);

    try {
      await action();
      showToast(message);
      onChanged();
      return true;
    } catch (error) {
      showToast(getSmeErrorMessage(error, "The alert was not changed."), {
        isError: true,
      });
      return false;
    } finally {
      setBusyId(null);
    }
  }

  function handleToggle(alert) {
    if (getAlertState(alert) === "active") {
      run(alert, () => deactivatePriceAlert(alert.id), "Alert paused.");
    } else {
      run(
        alert,
        () => updatePriceAlert(alert.id, { is_active: true }),
        "VEXTRO is watching this price again.",
      );
    }
  }

  async function handleDelete() {
    const isDeleted = await run(
      deleting,
      () => deletePriceAlert(deleting.id),
      "Alert deleted.",
    );
    if (isDeleted) setDeleting(null);
  }

  return (
    <>
      {/* Relative, so the hidden labels cannot widen the page. */}
      <div className="relative overflow-x-auto">
        <table className="w-full min-w-[440px] text-[11px]">
          <thead>
            <tr className="border-y border-(--sme-line) bg-(--sme-soft) text-[10px]">
              <th className="min-w-30 px-1.5 py-2.5 text-left font-semibold">
                Product
              </th>
              <th className="px-1.5 py-2.5 text-left font-semibold">
                Target Price
              </th>
              <th className="px-1.5 py-2.5 text-left font-semibold">
                Current Price
              </th>
              <th className="px-1.5 py-2.5 text-left font-semibold">
                Platform
              </th>
              <th className="px-1.5 py-2.5 text-left font-semibold">Status</th>
              <th className="w-8 py-2.5">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-(--sme-line)">
            {alerts.map((alert) => {
              const state = ALERT_STATES[getAlertState(alert)];
              const gap = Number(alert.gap_percentage);

              return (
                <tr
                  className={`hover:bg-(--sme-soft) ${
                    busyId === alert.id ? "opacity-50" : ""
                  }`}
                  key={alert.id}
                >
                  <td className="px-1.5 py-2">
                    <span className="flex items-center gap-2">
                      <SMEProductImage
                        className="size-8"
                        product={alert.product || {}}
                      />
                      <span className="min-w-0">
                        {alert.product ? (
                          <Link
                            className="line-clamp-2 font-semibold hover:underline"
                            to={`/products/${alert.product.id}`}
                          >
                            {getName(alert)}
                          </Link>
                        ) : (
                          <span className="line-clamp-2 font-semibold">
                            {getName(alert)}
                          </span>
                        )}
                        {alert.target_type === "listing" ? (
                          <span className="text-(--sme-muted)">
                            One store offer
                          </span>
                        ) : null}
                      </span>
                    </span>
                  </td>
                  <td className="whitespace-nowrap px-1.5 py-2 font-medium">
                    {formatRupees(alert.target_price, alert.currency)}
                  </td>
                  <td className="whitespace-nowrap px-1.5 py-2">
                    {alert.current_price === null ? (
                      <span className="text-(--sme-muted)">Out of stock</span>
                    ) : (
                      <>
                        {formatRupees(alert.current_price, alert.currency)}
                        <span
                          className={`block text-[10px] ${
                            gap <= 0
                              ? "text-(--sme-green)"
                              : "text-(--sme-muted)"
                          }`}
                        >
                          {gap <= 0
                            ? "Target met"
                            : `${formatNumber(gap, 1)}% above`}
                        </span>
                      </>
                    )}
                  </td>
                  <td className="px-1.5 py-2">
                    {alert.platform ? (
                      <span className="flex items-center gap-1.5">
                        <MarketplaceMark
                          className="size-4"
                          code={alert.platform_code}
                          name={alert.platform}
                        />
                        {alert.platform}
                      </span>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-1.5 py-2">
                    <span
                      className="whitespace-nowrap rounded px-1.5 py-1 font-medium"
                      data-tone={state.tone}
                    >
                      {state.label}
                    </span>
                  </td>
                  <td className="text-right">
                    <AlertMenu
                      alert={alert}
                      isBusy={busyId !== null}
                      onDelete={setDeleting}
                      onEdit={setEditing}
                      onToggle={handleToggle}
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {editing ? (
        <PriceAlertDialog
          alert={editing}
          onClose={() => setEditing(null)}
          onSaved={onChanged}
          product={editing.product || { name: getName(editing) }}
        />
      ) : null}

      {deleting ? (
        <SMEDialog
          onClose={() => setDeleting(null)}
          title="Delete this price alert?"
        >
          <p className="text-sm leading-6 text-(--sme-muted)">
            The alert for {getName(deleting)} will be deleted permanently. To
            stop it for a while, pause it instead.
          </p>
          <div className="mt-5 flex flex-wrap gap-3">
            <button
              className="min-h-10 rounded-md bg-red-600 px-5 text-sm font-semibold text-white"
              disabled={busyId !== null}
              onClick={handleDelete}
              type="button"
            >
              Delete alert
            </button>
            <button
              className="sme-outline-button min-h-10 px-5 text-sm"
              onClick={() => setDeleting(null)}
              type="button"
            >
              Keep it
            </button>
          </div>
        </SMEDialog>
      ) : null}
    </>
  );
}
