import {
  ALLERGENS,
  CITIES,
  DIETS,
} from "../utils/format.js";

export default function ProfileFields({
  value,
  onChange,
  disabled = false,
}) {
  function update(key, nextValue) {
    onChange({
      ...value,
      [key]: nextValue,
    });
  }

  function toggleAllergen(allergen) {
    const current = value.allergens;

    update(
      "allergens",
      current.includes(allergen)
        ? current.filter(
            (item) => item !== allergen
          )
        : [...current, allergen]
    );
  }

  return (
    <fieldset disabled={disabled}
      className="grid gap-5">

      <div className="grid gap-4 sm:grid-cols-2">

        <label className="field-label">
          City

          <select
            className="field"
            value={value.city}
            onChange={(e) =>
              update("city", e.target.value)
            }
          >
            {CITIES.map((city) => (
              <option key={city} value={city}>
                {city}
              </option>
            ))}
          </select>
        </label>

        <label className="field-label">
          Default budget (₹)

          <input
            type="number"
            className="field"
            min={1}
            max={100000}
            required
            value={value.budget}
            onChange={(e) =>
              update("budget", e.target.value)
            }
          />
        </label>

      </div>

      <label className="field-label">
        Delivery address

        <textarea
          className="field resize-none"
          rows={2}
          minLength={5}
          maxLength={500}
          required
          placeholder="Flat, street and locality"
          value={value.address}
          onChange={(e) =>
            update("address", e.target.value)
          }
        />
      </label>

      <div>

        <p className="mb-3 text-sm font-semibold">
          Dietary preference
        </p>

        <div className="grid grid-cols-2 gap-2">

          {Object.entries(DIETS).map(
            ([key, label]) => (
              <label
                key={key}
                className={`flex cursor-pointer
                            items-center gap-2
                            rounded-xl border p-3
                            text-sm ${
                  value.diet === key
                    ? "border-primary bg-green-50"
                    : "border-divider bg-white"
                }`}
              >
                <input
                  type="radio"
                  name="diet"
                  value={key}
                  checked={value.diet === key}
                  className="accent-primary"
                  onChange={() =>
                    update("diet", key)
                  }
                />

                {label}
              </label>
            )
          )}

        </div>

      </div>

      <div>

        <p className="mb-3 text-sm font-semibold">
          Allergens to avoid
        </p>

        <div className="flex flex-wrap gap-2">

          {ALLERGENS.map(([key, label]) => (
            <label
              key={key}
              className={`cursor-pointer rounded-full
                          border px-3 py-2 text-xs
                          font-medium ${
                value.allergens.includes(key)
                  ? "border-primary bg-green-50 text-primary"
                  : "border-divider text-text-secondary"
              }`}
            >
              <input
                type="checkbox"
                className="mr-2 accent-primary"
                checked={
                  value.allergens.includes(key)
                }
                onChange={() =>
                  toggleAllergen(key)
                }
              />

              {label}
            </label>
          ))}

        </div>

      </div>

    </fieldset>
  );
}