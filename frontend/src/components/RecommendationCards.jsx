import {
  Clock3,
  Flame,
  Star,
  ArrowRight,
} from "lucide-react";

import { formatMoney } from "../utils/format.js";

const DIET_LABELS = {
  veg: "Veg",
  egg: "Egg",
  nonveg: "Non-veg",
};

export default function RecommendationCards({
  suggestions = [],
  busy,
  onSend,
}) {
  return (
    <div
      className="mt-4 grid gap-3
                 sm:grid-cols-2 xl:grid-cols-3"
    >

      {suggestions.map((dish, index) => (
        <article
          key={dish.id}
          className="panel flex min-w-0
                     flex-col p-4"
        >

          <div className="flex items-center justify-between">

            <span className="tag">
              <span
                className={`h-2 w-2 rounded-full ${
                  dish.veg_type === "veg"
                    ? "bg-green-600"
                    : dish.veg_type === "egg"
                      ? "bg-amber-500"
                      : "bg-red-600"
                }`}
              />

              {DIET_LABELS[dish.veg_type] ||
                dish.veg_type}
            </span>

            <span className="flex items-center gap-1 text-sm font-semibold">
              <Star
                size={14}
                className="fill-amber-400
                           text-amber-400"
              />

              {dish.rating}
            </span>

          </div>

          <h3 className="mt-4 font-bold leading-snug">
            {dish.name}
          </h3>

          <p className="mt-1 text-xs text-text-secondary">
            {dish.restaurant_name}
          </p>

          <div
            className="my-4 flex flex-wrap gap-3
                       text-xs text-text-secondary"
          >
            <span className="flex items-center gap-1">
              <Clock3 size={14} />
              {dish.eta_minutes} min
            </span>

            <span className="flex items-center gap-1">
              <Flame size={14} />
              {dish.spice_level}/5 spice
            </span>
          </div>

          {dish.jain_friendly && (
            <p className="mb-2 text-xs font-medium text-primary">
              Jain-friendly
            </p>
          )}

          <p className="mb-4 text-xs leading-relaxed text-text-secondary">
            Listed allergens:{" "}
            {dish.allergens?.length
              ? dish.allergens
                  .join(", ")
                  .replaceAll("_", " ")
              : "None listed"}
          </p>

          <div
            className="mt-auto flex items-center
                       justify-between gap-2
                       border-t border-divider pt-3"
          >

            <strong className="text-lg">
              {formatMoney(dish.price)}
            </strong>

            <button
              className="btn-primary px-3 py-2 text-xs"
              disabled={busy}
              onClick={() =>
                onSend(`Choose option ${index + 1}`)
              }
            >
              Choose {index + 1}

              <ArrowRight size={14} />
            </button>

          </div>

        </article>
      ))}

    </div>
  );
}