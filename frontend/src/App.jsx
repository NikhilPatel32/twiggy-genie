import { useState } from "react";

import {
  Leaf,
  Sparkles,
  Server,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";

export default function App() {
  const [status, setStatus] = useState(null);
  const [loading, setLoading] = useState(false);

  async function checkBackend() {
    setLoading(true);

    try {
      const response = await fetch("/api/health");

      if (!response.ok) {
        throw new Error(
          `HTTP error: ${response.status}`
        );
      }

      const data = await response.json();

      setStatus({
        success: true,
        data,
      });
    } catch (error) {
      setStatus({
        success: false,
        message: error.message,
      });
    } finally {
      setLoading(false);
    }
  }

  return (
    <main
      className="min-h-screen bg-background flex
                 items-center justify-center p-6"
    >
      <section
        className="w-full max-w-lg rounded-3xl
                   bg-surface border border-divider
                   shadow-lg p-8"
      >
        <div className="flex items-center gap-3">

          <div
            className="bg-accent text-primary
                       rounded-2xl p-3"
          >
            <Leaf size={28} />
          </div>

          <h1
            className="text-3xl font-extrabold
                       tracking-tight text-primary"
          >
            twiggy.
          </h1>

        </div>

        <div
          className="mt-8 flex items-center
                     gap-2 text-primary"
        >
          <Sparkles size={22} />

          <span className="font-semibold">
            Meet Genie
          </span>
        </div>

        <h2
          className="mt-3 text-4xl font-bold
                     tracking-tight text-text-primary"
        >
          Good food.
          <br />
          Your way.
        </h2>

        <p className="mt-4 text-text-secondary">
          Your personal AI-powered food ordering
          assistant.
        </p>

        <button
          onClick={checkBackend}
          disabled={loading}
          className="mt-8 w-full rounded-xl
                     bg-primary hover:bg-primary-dark
                     text-white py-3 px-4 font-medium
                     flex items-center justify-center
                     gap-2 transition-colors"
        >
          <Server size={18} />

          {loading
            ? "Connecting..."
            : "Test Backend Connection"}
        </button>

        {status && (
          <div
            className={`mt-5 rounded-xl p-4 ${
              status.success
                ? "bg-green-50 text-green-800"
                : "bg-red-50 text-red-800"
            }`}
          >
            <div className="flex items-center gap-2">

              {status.success
                ? <CheckCircle2 size={20} />
                : <AlertCircle size={20} />
              }

              <span className="font-semibold">
                {status.success
                  ? "Backend connected successfully"
                  : "Backend connection failed"}
              </span>

            </div>

            <pre
              className="mt-3 text-xs
                         overflow-x-auto whitespace-pre-wrap"
            >
              {status.success
                ? JSON.stringify(
                    status.data,
                    null,
                    2
                  )
                : status.message}
            </pre>

          </div>
        )}

      </section>
    </main>
  );
}