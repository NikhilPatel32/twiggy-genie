import { useState, useRef } from "react";

import {
  Link,
  useNavigate,
} from "react-router-dom";

import {
  ArrowRight,
  ShieldCheck,
  MapPin,
  Sparkles,
} from "lucide-react";

import Brand from "../components/Brand.jsx";

import ProfileFields
  from "../components/ProfileFields.jsx";

import { apiRequest } from "../api/client.js";

import { useAuth }
  from "../context/authContext.js";

import { INITIAL_PROFILE }
  from "../utils/format.js";

export default function AuthPage({
  signup = false,
}) {
  const navigate = useNavigate();
  const { login } = useAuth();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const [profile, setProfile] = useState(
    INITIAL_PROFILE
  );

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const submitting = useRef(false);

  async function handleSubmit(event) {
    event.preventDefault();

    if (submitting.current) {
      return;
    }

    submitting.current = true;
    setLoading(true);
    setError("");

    try {
      const payload = {
        email: email.trim(),
        password,

        ...(signup
          ? {
              ...profile,
              address: profile.address.trim(),
              budget: Number(profile.budget),
            }
          : {}),
      };

      const response = await apiRequest(
        signup
          ? "/auth/signup"
          : "/auth/login",
        {
          method: "POST",
          body: payload,
        }
      );

      login(response.token);

      navigate("/", {
        replace: true,
      });
    } catch (error) {
      setError(error.message);
    } finally {
      submitting.current = false;
      setLoading(false);
    }
  }

  return (
    <main
      className="min-h-dvh bg-background p-4
                 md:p-8 lg:grid lg:grid-cols-2
                 lg:gap-8"
    >

      {/* Brand panel */}

      <section
        className="relative flex min-h-[320px]
                   flex-col justify-between
                   overflow-hidden rounded-[32px]
                   bg-primary p-8 text-white
                   lg:min-h-[calc(100dvh-4rem)]
                   lg:p-12"
      >

        <div
          aria-hidden="true"
          className="absolute -right-24 top-20
                     h-96 w-96 rounded-full
                     border-[70px] border-white/5"
        />

        <Brand />

        <div className="relative my-12 max-w-xl">

          <div
            className="mb-6 inline-flex items-center
                       gap-2 rounded-full bg-white/10
                       px-4 py-2 text-sm text-accent"
          >
            <Sparkles size={17} />
            Your personal food assistant
          </div>

          <h1
            className="text-5xl font-bold
                       leading-[1.05]
                       tracking-[-0.06em]
                       xl:text-7xl"
          >
            Good food.
            <br />

            <span className="text-accent">
              Your way.
            </span>
          </h1>

          <p
            className="mt-6 max-w-md text-lg
                       leading-relaxed text-white/75"
          >
            Tell Genie what you're craving,
            your budget and what to avoid.
            Find the right meal on your terms.
          </p>

        </div>

        <div
          className="flex flex-wrap gap-5
                     text-sm text-white/80"
        >
          <span className="flex items-center gap-2">
            <ShieldCheck size={18} />
            Dietary safeguards
          </span>

          <span className="flex items-center gap-2">
            <MapPin size={18} />
            Six cities
          </span>
        </div>

      </section>

      {/* Authentication form */}

      <section
        className="mx-auto flex w-full max-w-md
                   flex-col justify-center py-10
                   lg:px-3"
      >

        <h2 className="text-3xl font-bold tracking-tight">
          {signup
            ? "Create your account"
            : "Welcome back"}
        </h2>

        <p className="mb-7 mt-2 text-text-secondary">
          {signup
            ? "Set your food preferences to get started."
            : "Sign in to continue with Genie."}
        </p>

        <form
          className="grid gap-5"
          onSubmit={handleSubmit}
        >

          <label className="field-label">
            Email address

            <input
              type="email"
              className="field"
              autoComplete="email"
              required
              disabled={loading}
              placeholder="you@example.com"
              value={email}
              onChange={(e) =>
                setEmail(e.target.value)
              }
            />
          </label>

          <label className="field-label">
            Password

            <input
              type="password"
              className="field"
              autoComplete={
                signup
                  ? "new-password"
                  : "current-password"
              }
              required
              minLength={signup ? 8 : 1}
              maxLength={128}
              disabled={loading}
              value={password}
              placeholder={
                signup
                  ? "At least 8 characters"
                  : "Enter your password"
              }
              onChange={(e) =>
                setPassword(e.target.value)
              }
            />
          </label>

          {signup && (
            <ProfileFields
              value={profile}
              onChange={setProfile}
              disabled={loading}
            />
          )}

          {error && (
            <p role="alert" className="error-banner">
              {error}
            </p>
          )}

          <button
            type="submit"
            className="btn-primary w-full py-3.5"
            disabled={loading}
          >
            {loading
              ? "Please wait..."
              : signup
                ? "Create account"
                : "Sign in"}

            <ArrowRight size={18} />
          </button>

        </form>

        <p className="mt-6 text-center text-sm text-text-secondary">
          {signup
            ? "Already have an account?"
            : "New to Twiggy?"}

          {" "}

          <Link
            to={signup ? "/login" : "/signup"}
            className="font-semibold text-primary underline"
          >
            {signup ? "Sign in" : "Create account"}
          </Link>
        </p>

      </section>

    </main>
  );
}