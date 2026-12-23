import {
  Check,
  X,
  LoaderCircle,
  ChevronDown,
  Workflow,
} from "lucide-react";

const TOOL_LABELS = {
  view_cart: "Inspecting your cart",
  search_restaurants: "Finding matching dishes",
  get_menu: "Reading restaurant menu",
  add_to_cart: "Adding dish to cart",
  preview_order: "Preparing order preview",
  place_order: "Placing confirmed order",
  track_order: "Tracking your order",
  cancel_order: "Cancelling order",
  set_cart_quantity: "Updating quantity",
  swap_cart_item: "Replacing dish",
  clear_cart: "Clearing cart",
};

export default function ToolTrace({
  events = [],
  live = false,
}) {
  if (!events.length) {
    return null;
  }

  return (
    <details
      open={live || undefined}
      className="mt-4 rounded-xl border
                 border-divider bg-background p-3"
    >

      <summary
        className="flex cursor-pointer list-none
                   items-center gap-2 text-xs
                   font-semibold text-text-secondary"
      >
        <Workflow size={16} />

        {live
          ? "Genie is using MCP tools"
          : `${events.length} MCP tool calls`}

        <ChevronDown
          size={15}
          className="ml-auto"
        />
      </summary>

      <ol className="mt-4 grid gap-3">

        {events.map((event, index) => (
          <li
            key={index}
            className="flex items-center gap-3"
          >

            <div
              className={`grid h-7 w-7 shrink-0
                          place-items-center rounded-full ${
                event.ok === undefined
                  ? "bg-gray-100 text-gray-500"
                  : event.ok
                    ? "bg-green-100 text-primary"
                    : "bg-red-100 text-red-700"
              }`}
            >
              {event.ok === undefined ? (
                <LoaderCircle
                  size={15}
                  className="animate-spin"
                />
              ) : event.ok ? (
                <Check size={15} />
              ) : (
                <X size={15} />
              )}
            </div>

            <div className="min-w-0 flex-1">

              <p className="text-xs font-semibold">
                {TOOL_LABELS[event.name] ||
                  event.name}
              </p>

              <p
                className="break-words text-[11px]
                           text-text-secondary"
              >
                {event.name}
              </p>

            </div>

            <span
              className="shrink-0 text-xs
                         text-text-secondary"
            >
              {event.latency_ms != null
                ? `${event.latency_ms} ms`
                : "Running..."}
            </span>

          </li>
        ))}

      </ol>

    </details>
  );
}