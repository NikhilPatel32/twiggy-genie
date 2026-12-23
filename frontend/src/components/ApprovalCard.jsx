import {
  useState,
  useEffect,
} from "react";

import {
  ShieldCheck,
  AlertTriangle,
  Clock3,
  MapPin,
} from "lucide-react";

import {
  isPreviewExpired,
  isPreviewStale,
} from "../api/genie.js";

import {
  formatMoney,
  formatTime,
} from "../utils/format.js";

export default function ApprovalCard({
  pending,
  cart,
  busy,
  onSend,
}) {
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    if (!pending?.preview?.expires_at) {
      return;
    }

    const timer = setInterval(() => {
      setNow(Date.now());
    }, 1000);

    return () => {
      clearInterval(timer);
    };
  }, [pending]);

  if (!pending) {
    return null;
  }

  const preview = pending.preview || {};
  const highValue = pending.kind === "high";
  const placingOrder = pending.kind === "place";

  const expired =
    isPreviewExpired(pending);

  const stale =
    isPreviewStale(pending, cart);

  const secondsRemaining = preview.expires_at
    ? Math.max(
        0,
        Math.ceil(
          (
            new Date(preview.expires_at).getTime() -
            now
          ) / 1000
        )
      )
    : null;

  const titles = {
    high: "High-value approval · Step 1 of 2",
    place: "Review and confirm your order",
    cancel: "Cancel this order?",
    clear: "Clear your cart?",
  };

  const buttons = {
    high: "Acknowledge amount",
    place: "Confirm order",
    cancel: "Confirm cancellation",
    clear: "Confirm clear cart",
  };

  return (
    <section
      className={`mt-5 rounded-2xl border p-5 ${
        highValue
          ? "border-amber-300 bg-amber-50"
          : "border-green-200 bg-green-50/70"
      }`}
    >

      <div className="flex items-start gap-3">

        <div className="mt-1 text-primary">
          {highValue
            ? <AlertTriangle size={23} />
            : <ShieldCheck size={23} />}
        </div>

        <div className="min-w-0 flex-1">

          <h3 className="font-bold">
            {titles[pending.kind] ||
              "Review requested action"}
          </h3>

          {(highValue || placingOrder) && (
            <>

              <div className="mt-4 grid gap-3 text-sm">

                {preview.items?.map((item) => (
                  <div
                    key={item.dish_id}
                    className="flex justify-between gap-3"
                  >
                    <span>
                      {item.name} × {item.quantity}
                    </span>

                    <strong>
                      {formatMoney(item.line_total)}
                    </strong>
                  </div>
                ))}

              </div>

              <div
                className="mt-4 flex flex-wrap
                           items-center justify-between
                           gap-2 border-t border-green-200 pt-4"
              >
                <strong className="text-xl">
                  {formatMoney(preview.total)}
                </strong>

                <span className="flex items-center gap-2 text-sm">
                  <Clock3 size={16} />

                  {preview.eta_minutes} min
                </span>
              </div>

              {preview.delivery_address && (
                <p
                  className="mt-3 flex items-start
                             gap-2 text-xs text-text-secondary"
                >
                  <MapPin size={15} />

                  {preview.delivery_address}
                </p>
              )}

              {preview.over_default_budget && (
                <p className="mt-3 text-sm font-medium text-amber-800">
                  This exceeds your saved budget of{" "}
                  {formatMoney(preview.budget)}.
                </p>
              )}

              <p className="mt-3 text-sm text-text-secondary">
                {highValue
                  ? "This acknowledgement does not place the order. A separate final confirmation will follow."
                  : "Your order will only be placed after you explicitly confirm."}
              </p>

              {preview.expires_at && (
                <p className="mt-2 text-xs text-text-secondary">
                  Preview expires at{" "}
                  {formatTime(preview.expires_at)}
                  {" · "}
                  {secondsRemaining}s remaining
                </p>
              )}

            </>
          )}

          {(expired || stale) && (
            <p className="error-banner mt-4">
              This order preview is no longer valid.
              Request a fresh preview.
            </p>
          )}

          <div className="mt-5 flex flex-wrap gap-2">

            <button
              className="btn-primary"
              disabled={busy || expired || stale}
              onClick={() =>
                onSend("yes", pending)
              }
            >
              {buttons[pending.kind] ||
                "Confirm"}
            </button>

            <button
              className="btn-secondary"
              disabled={busy}
              onClick={() =>
                onSend("no", pending)
              }
            >
              Not now
            </button>

            {(expired || stale) && (
              <button
                className="btn-secondary"
                disabled={busy}
                onClick={() =>
                  onSend("Preview my cart")
                }
              >
                New preview
              </button>
            )}

          </div>

        </div>

      </div>

    </section>
  );
}