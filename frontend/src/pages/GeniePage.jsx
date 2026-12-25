import {
  useState,
  useEffect,
  useRef,
} from "react";

import {
  Sparkles,
  Flame,
  Leaf,
  Clock3,
  Utensils,
  ShieldCheck,
  ArrowUp,
  ArrowRight,
  LoaderCircle,
  Package,
} from "lucide-react";

import { Link } from "react-router-dom";

import ToolTrace
  from "../components/ToolTrace.jsx";

import RecommendationCards
  from "../components/RecommendationCards.jsx";

import ApprovalCard
  from "../components/ApprovalCard.jsx";

import {
  formatMoney,
  formatStatus,
  DIETS,
} from "../utils/format.js";

export default function GeniePage({
  profile,
  cart,
  orders,
  history,
  suggestions,
  pending,
  trace,
  busy,
  onSend,
}) {
  const [message, setMessage] = useState("");

  const bottomRef = useRef(null);

  const starters = [
    {
      icon: Flame,
      title: "Something spicy",
      message:
        "Recommend something spicy under ₹300 " +
        "that arrives in 30 minutes.",
    },
    {
      icon: Leaf,
      title: "A light meal",
      message:
        "Find a vegetarian meal under ₹250.",
    },
    {
      icon: Clock3,
      title: "Quick delivery",
      message:
        "What can arrive within 20 minutes?",
    },
    {
      icon: Utensils,
      title: "South Indian food",
      message:
        `Order a South Indian meal under ₹${profile.budget}.`,
    },
  ];

  useEffect(() => {
    bottomRef.current?.scrollIntoView({
      behavior: "smooth",
      block: "end",
    });
  }, [history, trace, pending, busy]);

  function submitMessage() {
    if (!message.trim() || busy) {
      return;
    }

    const text = message.trim();

    setMessage("");

    onSend(text);
  }

  const lastMessage = history.at(-1);

  const showRecommendations =
    !busy &&
    !pending &&
    suggestions.length > 0 &&
    lastMessage?.role === "assistant" &&
    lastMessage.text?.includes(
      "Which option would you like?"
    );

  const activeOrder = orders.find(
    (order) =>
      !["DELIVERED", "CANCELLED"].includes(
        order.status
      )
  );

  return (
    <section
      className="flex min-h-0 flex-1 flex-col"
    >

      {/* Scrollable conversation */}

      <div
        className="min-h-[55vh] flex-1
                   overflow-y-auto px-4 py-6
                   sm:px-7 lg:min-h-0"
      >

        <div className="mx-auto max-w-3xl">

          {history.length === 0 && (

            <div className="py-4 sm:py-8">

              <div
                className="mb-5 inline-flex items-center
                           gap-2 rounded-full bg-accent
                           px-3 py-1.5 text-xs
                           font-semibold text-primary"
              >
                <Sparkles size={15} />

                Food, on your terms
              </div>

              <h1
                className="text-4xl font-bold
                           leading-[1.08] tracking-[-0.055em]
                           sm:text-5xl"
              >
                What are you
                <br />
                craving today?
              </h1>

              <p
                className="mt-4 max-w-lg text-sm
                           leading-relaxed text-text-secondary
                           sm:text-base"
              >
                Tell me what you want to eat,
                when you need it and your budget.
                I'll help you find food that matches
                your preferences.
              </p>

              <div className="mt-7 grid gap-3 sm:grid-cols-2">

                {starters.map((starter) => {
                  const Icon = starter.icon;

                  return (
                    <button
                      key={starter.title}
                      disabled={busy}
                      onClick={() =>
                        onSend(starter.message)
                      }
                      className="panel flex items-start
                                 gap-3 p-4 text-left
                                 transition hover:border-primary"
                    >

                      <div
                        className="grid h-11 w-11 shrink-0
                                   place-items-center rounded-xl
                                   bg-background text-primary"
                      >
                        <Icon size={20} />
                      </div>

                      <div>
                        <h3 className="text-sm font-semibold">
                          {starter.title}
                        </h3>

                        <p className="mt-1 text-xs leading-relaxed text-text-secondary">
                          {starter.message}
                        </p>
                      </div>

                    </button>
                  );
                })}

              </div>

              <div className="mt-6 flex flex-wrap gap-2">

                <span className="tag">
                  <Leaf size={14} />

                  {DIETS[profile.diet]}
                </span>

                <span className="tag">
                  <ShieldCheck size={14} />

                  {profile.allergens.length
                    ? profile.allergens
                        .join(", ")
                        .replaceAll("_", " ") +
                      " excluded"
                    : "No saved allergens"}
                </span>

                <span className="tag">
                  {formatMoney(profile.budget)} budget
                </span>

              </div>

            </div>

          )}

          {/* Conversation history */}

          <div className="grid gap-6">

            {history.map((item, index) => (

              item.role === "user" ? (

                <div
                  key={index}
                  className="flex justify-end"
                >

                  <div
                    className="max-w-[88%] rounded-2xl
                               rounded-br-sm bg-primary
                               px-4 py-3 text-sm leading-relaxed
                               text-white whitespace-pre-wrap
                               wrap-break-word"
                  >
                    {item.text}
                  </div>

                </div>

              ) : (

                <div
                  key={index}
                  className="flex items-start gap-3"
                >

                  <div
                    className="grid h-8 w-8 shrink-0
                               place-items-center rounded-xl
                               bg-accent text-primary"
                  >
                    <Sparkles size={17} />
                  </div>

                  <div className="min-w-0 flex-1">

                    <p className="mb-1 text-xs font-bold text-primary">
                      Genie
                    </p>

                    <div className="panel p-4">

                      <p
                        className="text-sm leading-relaxed
                                   whitespace-pre-wrap
                                   wrap-break-word"
                      >
                        {item.text}
                      </p>

                      <ToolTrace
                        events={item.trace || []}
                      />

                    </div>

                    {index === history.length - 1 &&
                      showRecommendations && (
                        <RecommendationCards
                          suggestions={suggestions}
                          busy={busy}
                          onSend={onSend}
                        />
                      )}

                  </div>

                </div>

              )

            ))}

          </div>

          {/* Current execution */}

          {busy && (
            <div
              className="panel mt-5 p-4"
              aria-live="polite"
            >

              <div className="flex items-center gap-2 text-sm font-semibold text-primary">

                <LoaderCircle
                  className="animate-spin"
                  size={18}
                />

                Genie is working...

              </div>

              <ToolTrace
                events={trace}
                live
              />

            </div>
          )}

          <ApprovalCard
            pending={pending}
            cart={cart}
            busy={busy}
            onSend={onSend}
          />

          <div ref={bottomRef} />

        </div>

      </div>

      {/* Chat composer */}

      <div
        className="sticky bottom-0 border-t
                   border-divider bg-background
                   px-4 pb-4 pt-3 sm:px-7"
      >

        {activeOrder && (
          <Link
            to="/orders"
            className="mx-auto mb-3 flex w-full
                       max-w-3xl items-center
                       justify-between gap-2
                       rounded-xl border border-green-200
                       bg-green-50 px-4 py-3
                       text-xs font-semibold text-primary"
          >

            <span className="flex items-center gap-2">
              <Package size={17} />

              Order #{activeOrder.order_id.slice(0, 8)}
              {" · "}
              {formatStatus(activeOrder.status)}
            </span>

            <span className="flex items-center gap-1">
              Track

              <ArrowRight size={15} />
            </span>

          </Link>
        )}

        <form
          className="panel mx-auto flex max-w-3xl
                     items-end gap-2 p-2"
          onSubmit={(event) => {
            event.preventDefault();

            submitMessage();
          }}
        >

          <textarea
            aria-label="Message Genie"
            value={message}
            onChange={(event) =>
              setMessage(event.target.value)
            }
            onKeyDown={(event) => {
              if (
                event.key === "Enter" &&
                !event.shiftKey &&
                !event.nativeEvent.isComposing
              ) {
                event.preventDefault();

                submitMessage();
              }
            }}
            disabled={busy}
            rows={2}
            maxLength={2000}
            placeholder="Ask Genie anything about your order..."
            className="min-h-[52px] min-w-0 flex-1
                       resize-none bg-transparent
                       p-3 text-sm"
          />

          <button
            aria-label="Send message"
            type="submit"
            disabled={busy || !message.trim()}
            className="grid h-11 w-11 shrink-0
                       place-items-center rounded-xl
                       bg-primary text-white
                       hover:bg-primary-dark"
          >
            <ArrowUp size={21} />
          </button>

        </form>

        <div className="mx-auto mt-2 flex max-w-3xl flex-wrap items-center justify-between gap-2">
          <p className="text-[11px] text-text-secondary">
            Orders always require your explicit approval.
          </p>
          <button
              type="button"
              disabled={busy}
              className="text-xs font-semibold text-primary hover:underline disabled:opacity-50"
              title="Start a fresh request, keeping saved preferences and allergy exclusions"
              onClick={() => onSend("new search")}
            >
              New search
          </button>
        </div>

      </div>

    </section>
  );
}