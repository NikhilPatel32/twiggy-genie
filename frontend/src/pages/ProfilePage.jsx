import { useState } from "react";

import {
  Settings2,
  ShieldCheck,
  CheckCircle2,
} from "lucide-react";

import ProfileFields
  from "../components/ProfileFields.jsx";

export default function ProfilePage({
  profile,
  busy,
  onSave,
}) {
  const [form, setForm] = useState({
    city: profile.city,
    address: profile.address,
    diet: profile.diet,
    allergens: profile.allergens,
    budget: profile.budget,
  });

  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event) {
    event.preventDefault();

    if (saving || busy) {
      return;
    }

    setSaving(true);
    setSaved(false);
    setError("");

    try {
      const confirmed = await onSave({
        ...form,
        address: form.address.trim(),
        budget: Number(form.budget),
      });

      if (!confirmed) return;
      setForm({
        city: confirmed.city,
        address: confirmed.address,
        diet: confirmed.diet,
        allergens: confirmed.allergens,
        budget: confirmed.budget,
      });
      setSaved(true);
    } catch (error) {
      setError(error.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="mx-auto w-full max-w-xl px-5 py-8">

      <div className="flex items-center gap-3">

        <div
          className="grid h-11 w-11 place-items-center
                     rounded-xl bg-accent text-primary"
        >
          <Settings2 size={22} />
        </div>

        <h1 className="text-3xl font-bold tracking-tight">
          Your preferences
        </h1>

      </div>

      <p className="mt-3 text-sm text-text-secondary">
        Genie uses these preferences when searching
        for suitable dishes and validating your orders.
        Your saved diet is <strong>{profile.diet === "nonveg" ? "Non-vegetarian" : profile.diet === "veg" ? "Vegetarian" : profile.diet === "jain" ? "Jain" : "Eggetarian"}</strong>.
      </p>

      <form
        className="panel mt-6 grid gap-5 p-6"
        onSubmit={handleSubmit}
      >

        <ProfileFields
          value={form}
          onChange={(nextValue) => {
            setForm(nextValue);
            setSaved(false);
          }}
          disabled={saving || busy}
        />

        <div className="flex items-start gap-3 rounded-xl bg-background p-4">

          <ShieldCheck
            size={20}
            className="shrink-0 text-primary"
          />

          <p className="text-xs leading-relaxed text-text-secondary">
            Changing your dietary restrictions or
            delivery address can invalidate an existing
            order preview. Request a new preview
            before confirming.
          </p>

        </div>

        {error && (
          <p role="alert" className="error-banner">
            {error}
          </p>
        )}

        {saved && (
          <p
            role="status"
            className="flex items-center gap-2
                       text-sm font-medium text-primary"
          >
            <CheckCircle2 size={18} />

            Preferences saved successfully.
          </p>
        )}

        <button
          type="submit"
          className="btn-primary"
          disabled={saving || busy}
        >
          {saving
            ? "Saving..."
            : "Save preferences"}
        </button>

      </form>

    </section>
  );
}