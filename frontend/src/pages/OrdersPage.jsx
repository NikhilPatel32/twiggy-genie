import {
  Check,
  Package,
  RefreshCw,
  Clock3,
  MapPin,
  XCircle,
} from "lucide-react";

import {
  formatMoney,
  formatStatus,
  formatTime,
} from "../utils/format.js";

const STAGES = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];

function OrderCard({
  order,
  busy,
  onSend,
}) {
  const cancelled =
    order.status === "CANCELLED";

  const currentStage = STAGES.indexOf(
    order.status
  );

  const timeline = cancelled
    ? order.history?.map((event) => event.status) ||
      ["CANCELLED"]
    : STAGES;

  const canCancel = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
  ].includes(order.status);

  return (
    <article className="panel p-5 sm:p-6">

      <div className="flex flex-wrap items-center justify-between gap-3">

        <div>

          <p className="text-xs text-text-secondary">
            Order #{order.order_id.slice(0, 8)}
          </p>

          <h2 className="mt-1 text-lg font-bold">
            {formatStatus(order.status)}
          </h2>

        </div>

        <span
          className={`rounded-full px-4 py-2
                      text-sm font-semibold ${
            cancelled
              ? "bg-red-50 text-red-700"
              : "bg-green-50 text-primary"
          }`}
        >
          {formatMoney(order.total)}
        </span>

      </div>

      <div className="mt-5 grid gap-2">

        {order.items?.map((item) => (
          <div
            key={item.dish_id}
            className="flex justify-between gap-3 text-sm"
          >
            <span>
              {item.name} × {item.quantity}
            </span>

            <span className="text-text-secondary">
              {formatMoney(
                item.unit_price * item.quantity
              )}
            </span>
          </div>
        ))}

      </div>

      <div className="mt-4 grid gap-2 text-xs text-text-secondary">

        <p className="flex items-start gap-2">
          <MapPin size={15} />

          {order.delivery_address}
        </p>

        <p className="flex items-center gap-2">
          <Clock3 size={15} />

          Original ETA: {order.eta_minutes} min
        </p>

      </div>

      <ol className="mt-6 grid gap-1">

        {timeline.map((stage, index) => {
          const isCancelledStage =
            stage === "CANCELLED";

          const completed =
            cancelled || index <= currentStage;

          const event = order.history?.find(
            (entry) => entry.status === stage
          );

          return (
            <li
              key={`${stage}-${index}`}
              className="flex items-center gap-3"
            >

              <div className="flex w-7 flex-col items-center">

                <div
                  className={`grid h-7 w-7
                              place-items-center
                              rounded-full ${
                    isCancelledStage
                      ? "bg-red-100 text-red-700"
                      : completed
                        ? "bg-primary text-white"
                        : "border border-divider bg-background"
                  }`}
                >
                  {isCancelledStage ? (
                    <XCircle size={15} />
                  ) : completed ? (
                    <Check size={15} />
                  ) : (
                    <span className="h-2 w-2 rounded-full bg-gray-300" />
                  )}
                </div>

              </div>

              <div className="flex min-h-10 flex-1 items-center justify-between gap-3">

                <span
                  className={`text-sm ${
                    completed
                      ? "font-semibold"
                      : "text-text-secondary"
                  }`}
                >
                  {formatStatus(stage)}
                </span>

                <span className="text-xs text-text-secondary">
                  {formatTime(event?.occurred_at)}
                </span>

              </div>

            </li>
          );
        })}

      </ol>

      {canCancel && (
        <button
          className="btn-secondary mt-5 w-full"
          disabled={busy}
          onClick={() =>
            onSend(`Cancel order ${order.order_id}`)
          }
        >
          Request cancellation
        </button>
      )}

    </article>
  );
}

export default function OrdersPage({
  orders,
  busy,
  onSend,
  onRefresh,
}) {
  return (
    <section className="mx-auto w-full max-w-2xl px-5 py-8">

      <header className="mb-6 flex items-start justify-between gap-3">

        <div>

          <h1 className="text-3xl font-bold tracking-tight">
            Your orders
          </h1>

          <p className="mt-2 text-sm text-text-secondary">
            Order status refreshes every 5 seconds.
          </p>

        </div>

        <button
          aria-label="Refresh orders"
          className="btn-secondary p-2.5"
          disabled={busy}
          onClick={onRefresh}
        >
          <RefreshCw size={18} />
        </button>

      </header>

      {orders.length === 0 ? (

        <div className="panel grid place-items-center gap-3 p-12 text-center">

          <Package
            size={34}
            className="text-primary"
          />

          <h2 className="font-bold">
            No orders yet
          </h2>

          <p className="text-sm text-text-secondary">
            Your confirmed orders will appear here.
          </p>

        </div>

      ) : (

        <div className="grid gap-5">

          {orders.map((order) => (
            <OrderCard
              key={order.order_id}
              order={order}
              busy={busy}
              onSend={onSend}
            />
          ))}

        </div>

      )}

    </section>
  );
}