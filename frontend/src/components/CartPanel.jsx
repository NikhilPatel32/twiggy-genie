import {
  ShoppingBag,
  RefreshCw,
  Clock3,
  ShieldCheck,
  ArrowRight,
  Minus,
  Plus,
  ArrowLeftRight,
} from "lucide-react";

import { formatMoney } from "../utils/format.js";

export default function CartPanel({
  cart,
  profile,
  busy,
  onSend,
  onRefresh,
}) {
  const items = cart?.items || [];

  function changeQuantity(item, quantity) {
    onSend(
      `Set ${item.name} (${item.dish_id}) ` +
      `quantity to ${quantity}`
    );
  }

  return (
    <aside
      className="flex min-h-full flex-col
                 bg-white p-5 xl:p-6"
    >

      <header className="flex items-center justify-between">

        <div>
          <h2 className="text-xl font-bold tracking-tight">
            Your cart
          </h2>

          <p className="mt-1 text-xs text-text-secondary">
            Synchronized with Twiggy
          </p>
        </div>

        <button
          aria-label="Refresh cart and orders"
          className="btn-secondary p-2"
          disabled={busy}
          onClick={onRefresh}
        >
          <RefreshCw size={17} />
        </button>

      </header>

      {items.length === 0 ? (

        <div
          className="my-8 grid place-items-center
                     rounded-2xl border border-dashed
                     border-divider p-7 text-center"
        >

          <div
            className="grid h-14 w-14 place-items-center
                       rounded-full bg-background
                       text-primary"
          >
            <ShoppingBag size={25} />
          </div>

          <h3 className="mt-4 text-sm font-semibold">
            Your cart is empty
          </h3>

          <p className="mt-1 text-sm text-text-secondary">
            Ask Genie to find your next meal.
          </p>

        </div>

      ) : (

        <div className="mt-6 grid gap-3">

          {items.map((item) => (
            <article
              key={item.dish_id}
              className="rounded-xl border
                         border-divider p-3"
            >

              <div className="flex justify-between gap-2">

                <div>

                  <p className="text-sm font-semibold">
                    {item.name}
                  </p>

                  <p className="mt-1 text-xs text-text-secondary">
                    {formatMoney(item.unit_price)} each
                  </p>

                </div>

                <strong className="text-sm">
                  {formatMoney(item.line_total)}
                </strong>

              </div>

              <div className="mt-3 flex items-center justify-between gap-2">

                <div
                  className="flex items-center
                             rounded-lg border
                             border-divider"
                >

                  <button
                    aria-label={`Decrease ${item.name} quantity`}
                    className="p-2"
                    disabled={busy}
                    onClick={() =>
                      changeQuantity(
                        item,
                        item.quantity - 1
                      )
                    }
                  >
                    <Minus size={15} />
                  </button>

                  <span className="min-w-7 text-center text-sm font-semibold">
                    {item.quantity}
                  </span>

                  <button
                    aria-label={`Increase ${item.name} quantity`}
                    className="p-2"
                    disabled={busy || item.quantity >= 100}
                    onClick={() =>
                      changeQuantity(
                        item,
                        item.quantity + 1
                      )
                    }
                  >
                    <Plus size={15} />
                  </button>

                </div>

                <button
                  className="flex items-center gap-1
                             text-xs font-semibold
                             text-primary"
                  disabled={busy}
                  onClick={() =>
                    onSend(
                      `Swap ${item.name} ` +
                      `(${item.dish_id}) for ` +
                      "something less spicy"
                    )
                  }
                >
                  <ArrowLeftRight size={14} />

                  Swap
                </button>

              </div>

              {item.violations?.length > 0 && (
                <p className="mt-3 text-xs text-danger">
                  {item.violations.join(", ")}
                </p>
              )}

            </article>
          ))}

        </div>

      )}

      {/* Cart summary */}

      <div className="mt-6 border-t border-divider pt-5">

        <div className="grid gap-3 text-sm">

          <div className="flex justify-between text-text-secondary">
            <span>Subtotal</span>

            <span>
              {formatMoney(cart?.subtotal)}
            </span>
          </div>

          <div className="flex justify-between text-text-secondary">
            <span>Delivery fee</span>

            <span>
              {formatMoney(cart?.delivery_fee)}
            </span>
          </div>

          <div className="flex justify-between text-xl font-bold">
            <span>Total</span>

            <span>
              {formatMoney(cart?.total)}
            </span>
          </div>

        </div>

        {cart?.eta_minutes != null && (
          <p className="mt-3 flex items-center gap-2 text-sm text-text-secondary">
            <Clock3 size={16} />

            Estimated {cart.eta_minutes} min
          </p>
        )}

        {cart?.max_total != null && (
          <p className="mt-2 text-xs text-text-secondary">
            Request limit:{" "}
            {formatMoney(cart.max_total)}
          </p>
        )}

        {cart?.over_default_budget && (
          <p className="mt-3 text-xs text-amber-800">
            Above your saved budget of{" "}
            {formatMoney(profile.budget)}.
          </p>
        )}

        {cart && !cart.valid && (
          <p className="error-banner mt-3">
            Your cart requires review before checkout.
          </p>
        )}

        <button
          disabled={
            busy ||
            !items.length ||
            !cart?.valid
          }
          className="btn-primary mt-5 w-full"
          onClick={() =>
            onSend("Preview my cart")
          }
        >
          Review order

          <ArrowRight size={17} />
        </button>

        {items.length > 0 && (
          <button
            className="mt-3 w-full py-2
                       text-sm font-medium
                       text-text-secondary"
            disabled={busy}
            onClick={() =>
              onSend("Clear my cart")
            }
          >
            Clear cart
          </button>
        )}

      </div>

      <div className="mt-6 rounded-2xl bg-background p-4">

        <div className="flex items-center gap-2 text-sm font-semibold text-primary">
          <ShieldCheck size={18} />

          Your approval matters
        </div>

        <p className="mt-2 text-xs leading-relaxed text-text-secondary">
          Genie checks your saved dietary restrictions.
          Prices, cart validity and confirmations are
          validated on the server.
        </p>

      </div>

    </aside>
  );
}