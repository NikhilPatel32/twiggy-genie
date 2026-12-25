import {
  useState,
  useEffect,
  useCallback,
  useRef,
} from "react";

import {
  Routes,
  Route,
  NavLink,
  Navigate,
  useNavigate,
} from "react-router-dom";

import {
  MessageCircle,
  Package,
  Settings2,
  ShoppingBag,
  MapPin,
  ChevronDown,
  LogOut,
  Sparkles,
  LoaderCircle,
  X,
} from "lucide-react";

import Brand from "../components/Brand.jsx";

import CartPanel
  from "../components/CartPanel.jsx";

import GeniePage from "../pages/GeniePage.jsx";
import OrdersPage from "../pages/OrdersPage.jsx";
import ProfilePage from "../pages/ProfilePage.jsx";

import { apiRequest } from "../api/client.js";

import {
  createChatRequest,
  streamGenieChat,
  isAffirmative,
  isPreviewExpired,
  isPreviewStale,
} from "../api/genie.js";

import {
  formatMoney,
  DIETS,
} from "../utils/format.js";

import { useAuth } from "../context/authContext.js";

export default function Workspace() {
  const { token, logout } = useAuth();

  const navigate = useNavigate();

  // Server-backed state.

  const [profile, setProfile] = useState(null);
  const [cart, setCart] = useState(null);
  const [orders, setOrders] = useState([]);

  const [history, setHistory] = useState([]);
  const [suggestions, setSuggestions] = useState([]);
  const [pending, setPending] = useState(null);

  // UI state.

  const [trace, setTrace] = useState([]);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // Mutable references for concurrent operations.

  const runningRef = useRef(false);
  const mountedRef = useRef(false);
  const readyRef = useRef(false);
  const pollingRef = useRef(false);

  const generationRef = useRef(0);
  const streamControllerRef = useRef(null);

  const handleError = useCallback(
    (err) => {
      if (
        !mountedRef.current ||
        err.name === "AbortError"
      ) {
        return;
      }

      if (err.status === 401) {
        logout();

        return;
      }

      setError(
        err.message ||
        "Unable to connect to Twiggy."
      );
    },
    [logout]
  );

  // =========================================
  // Server state synchronization
  // =========================================

  const refresh = useCallback(
    async ({
      conversation = false,
      full = false,
      signal,
    } = {}) => {
      const generation =
        ++generationRef.current;

      const requests = [
        apiRequest("/cart", {
          token,
          signal,
        }),

        apiRequest("/orders", {
          token,
          signal,
        }),

        conversation
          ? apiRequest("/genie/state", {
              token,
              signal,
            })
          : Promise.resolve(null),

        full
          ? apiRequest("/profile", {
              token,
              signal,
            })
          : Promise.resolve(null),
      ];

      const [
        cartData,
        orderData,
        conversationData,
        profileData,
      ] = await Promise.all(requests);

      // Do not apply stale or unmounted responses.

      if (
        !mountedRef.current ||
        generation !== generationRef.current
      ) {
        return false;
      }

      setCart(cartData);

      setOrders(orderData.orders || []);

      if (conversationData) {
        setHistory(
          conversationData.history || []
        );

        setSuggestions(
          conversationData.suggestions || []
        );

        setPending(
          conversationData.pending || null
        );
      }

      if (profileData) {
        setProfile(profileData);

        readyRef.current = true;
      }

      return true;
    },
    [token]
  );

  // =========================================
  // Initialization and background polling
  // =========================================

  useEffect(() => {
    mountedRef.current = true;

    const controller = new AbortController();

    async function initialize() {
      try {
        await refresh({
          conversation: true,
          full: true,
          signal: controller.signal,
        });
      } catch (err) {
        handleError(err);
      } finally {
        if (
          mountedRef.current &&
          !controller.signal.aborted
        ) {
          setLoading(false);
        }
      }
    }

    initialize();

    const interval = setInterval(async () => {
      if (
        !readyRef.current ||
        runningRef.current ||
        pollingRef.current ||
        document.hidden
      ) {
        return;
      }

      pollingRef.current = true;

      try {
        await refresh({
          signal: controller.signal,
        });
      } catch (err) {
        handleError(err);
      } finally {
        pollingRef.current = false;
      }
    }, 5000);

    return () => {
      mountedRef.current = false;

      generationRef.current++;

      controller.abort();

      clearInterval(interval);

      streamControllerRef.current?.abort();
    };
  }, [refresh, handleError]);

  // =========================================
  // Conversational Genie turn
  // =========================================

  async function sendMessage(
    rawMessage,
    explicitPending = null
  ) {
    const message = rawMessage.trim();

    if (
      !message ||
      message.length > 2000 ||
      runningRef.current
    ) {
      return;
    }

    const approval = explicitPending || pending;

    // Don't accept a stale button from an old preview.

    if (
      explicitPending &&
      explicitPending.approval_ref !==
      pending?.approval_ref
    ) {
      setError(
        "That approval is outdated. Review the " +
        "current order preview."
      );

      return;
    }

    // Affirmative checkout actions require a visible
    // pending approval in the frontend.

    if (isAffirmative(message)) {
      if (!approval) {
        setError(
          "There is no visible pending approval. " +
          "Request a preview first."
        );

        return;
      }

      if (
        isPreviewExpired(approval) ||
        isPreviewStale(approval, cart)
      ) {
        setError(
          "Your preview has expired or changed. " +
          "Request a new preview before confirming."
        );

        return;
      }
    }

    const request = createChatRequest(
      message,
      approval
    );

    // Prevent overlapping mutations and invalidate
    // any background reads that are still running.

    runningRef.current = true;

    generationRef.current++;

    setBusy(true);
    setError("");
    setPending(null);
    setSuggestions([]);
    setTrace([]);

    navigate("/");

    setHistory((previous) => [
      ...previous,
      {
        role: "user",
        text: message,
      },
    ]);

    // Each turn owns its current tool-call trace.

    const currentTrace = [];

    const controller = new AbortController();

    streamControllerRef.current = controller;

    let finalReceived = false;

    function onEvent(eventType, data) {
      if (!mountedRef.current) {
        return;
      }

      if (eventType === "tool_call") {
        currentTrace.push({
          name: data.name,
        });

        setTrace([...currentTrace]);

        return;
      }

      if (eventType === "tool_result") {
        const index = currentTrace.findIndex(
          (entry) =>
            entry.name === data.name &&
            entry.ok === undefined
        );

        if (index !== -1) {
          currentTrace[index] = data;
        } else {
          currentTrace.push(data);
        }

        setTrace([...currentTrace]);

        return;
      }

      if (eventType === "error") {
        throw new Error(
          data.message || "Genie turn failed."
        );
      }

      if (eventType === "final") {
        finalReceived = true;

        setHistory((previous) => [
          ...previous,
          {
            role: "assistant",
            text: data.reply,
            trace: data.tool_trace || [
              ...currentTrace,
            ],
          },
        ]);

        setPending(
          data.pending || null
        );

        setSuggestions(
          data.suggestions || []
        );

        if (data.cart) {
          setCart(data.cart);
        }

        if (data.order) {
          setOrders((previous) => [
            data.order,

            ...previous.filter(
              (order) =>
                order.order_id !==
                data.order.order_id
            ),
          ]);
        }

        setTrace([]);
      }
    }

    try {
      await streamGenieChat(
        token,
        request,
        onEvent,
        controller.signal
      );
    } catch (err) {
      handleError(err);
    } finally {
      if (mountedRef.current) {
        setTrace([]);

        // Reconcile with authoritative server state.
        // On an uncertain turn also reload conversation.

        try {
          await refresh({
            conversation: !finalReceived,
          });
        } catch (err) {
          handleError(err);
        }

        setBusy(false);
      }

      streamControllerRef.current = null;
      runningRef.current = false;
    }
  }

  // =========================================
  // Profile updates
  // =========================================

  async function saveProfile(value) {
    if (runningRef.current) {
      throw new Error(
        "Wait for the current Genie turn to finish."
      );
    }

    runningRef.current = true;

    generationRef.current++;

    setBusy(true);
    setError("");

    try {
      const updated = await apiRequest(
        "/profile",
        {
          method: "PATCH",
          token,
          body: value,
        }
      );

      if (!mountedRef.current) {
        return;
      }

      // The PATCH response alone is not enough to claim a saved profile.
      // Confirm with a fresh authenticated GET from the same backend.
      setPending(null);
      setSuggestions([]);

      const confirmed = await apiRequest("/profile", { token });
      if (!mountedRef.current) return;
      setProfile(confirmed);

      const requestedAllergens = [...value.allergens].sort().join(",");
      const savedAllergens = [...confirmed.allergens].sort().join(",");
      if (
        confirmed.diet !== value.diet ||
        confirmed.city !== value.city ||
        confirmed.address !== value.address ||
        confirmed.budget !== value.budget ||
        savedAllergens !== requestedAllergens ||
        confirmed.version !== updated.version
      ) {
        throw new Error(
          "The saved profile differs from your request. Review your preferences and try saving again."
        );
      }

      try {
        await refresh();
      } catch (err) {
        handleError(err);
      }
      return confirmed;
    } catch (err) {
      if (err.status === 401) {
        logout();
      }

      throw err;
    } finally {
      runningRef.current = false;

      if (mountedRef.current) {
        setBusy(false);
      }
    }
  }

  // =========================================
  // Manual synchronization
  // =========================================

  async function manualRefresh() {
    if (runningRef.current) {
      return;
    }

    setError("");

    try {
      await refresh({
        full: !profile,
        conversation: !profile,
      });
    } catch (err) {
      handleError(err);
    }
  }

  // =========================================
  // Initial loading and connection errors
  // =========================================

  if (loading) {
    return (
      <main className="grid min-h-dvh place-items-center bg-background">

        <div className="grid place-items-center gap-4 text-primary">

          <LoaderCircle
            size={32}
            className="animate-spin"
          />

          <p className="text-sm font-medium">
            Connecting to Twiggy...
          </p>

        </div>

      </main>
    );
  }

  if (!profile) {
    return (
      <main className="mx-auto max-w-md p-8">

        <Brand />

        <p
          role="alert"
          className="error-banner mt-6"
        >
          {error ||
            "Unable to load your user profile."}
        </p>

        <div className="mt-4 flex gap-3">

          <button
            className="btn-primary"
            onClick={manualRefresh}
          >
            Retry
          </button>

          <button
            className="btn-secondary"
            onClick={logout}
          >
            Sign out
          </button>

        </div>

      </main>
    );
  }

  // =========================================
  // Shared page properties
  // =========================================

  const cartProps = {
    cart,
    profile,
    busy,
    onSend: sendMessage,
    onRefresh: manualRefresh,
  };

  const navigation = [
    {
      to: "/",
      label: "Genie",
      icon: MessageCircle,
    },
    {
      to: "/orders",
      label: "Orders",
      icon: Package,
    },
    {
      to: "/preferences",
      label: "Preferences",
      icon: Settings2,
    },
    {
      to: "/cart",
      label: "Cart",
      icon: ShoppingBag,
      mobileOnly: true,
    },
  ];

  // =========================================
  // Application layout
  // =========================================

  return (
    <div
      className="min-h-dvh lg:grid lg:h-dvh
                 lg:grid-cols-[220px_minmax(0,1fr)_310px]
                 xl:grid-cols-[240px_minmax(0,1fr)_350px]"
    >

      {/* Left navigation sidebar */}

      <nav
        className="flex flex-col gap-4
                   border-b border-divider
                   bg-background px-4 py-4
                   lg:h-dvh lg:border-b-0
                   lg:border-r lg:px-6 lg:py-7"
      >

        <div className="flex items-center justify-between">

          <Brand />

          <button
            aria-label="Sign out"
            className="text-text-secondary lg:hidden"
            disabled={busy}
            onClick={logout}
          >
            <LogOut size={20} />
          </button>

        </div>

        <div className="flex flex-wrap gap-1 lg:mt-8 lg:flex-col lg:gap-2">

          {navigation.map((link) => {
            const Icon = link.icon;

            return (
              <NavLink
                key={link.to}
                to={link.to}
                end={link.to === "/"}
                className={({ isActive }) =>
                  `flex items-center gap-2
                   rounded-xl px-3 py-2.5
                   text-sm font-semibold
                   transition-colors lg:py-3 ${
                    isActive
                      ? "bg-primary text-white"
                      : "text-text-secondary hover:bg-white"
                  } ${
                    link.mobileOnly
                      ? "lg:hidden"
                      : ""
                  }`
                }
              >

                <Icon size={18} />

                {link.label}

                {link.mobileOnly &&
                  cart?.items?.length > 0 && (
                    <span className="text-xs">
                      ({cart.items.length})
                    </span>
                  )}

              </NavLink>
            );
          })}

        </div>

        {/* Saved profile summary */}

        <div className="hidden lg:mt-auto lg:block">

          <div className="panel p-4">

            <div className="flex items-center gap-2 text-sm font-bold text-primary">

              <MapPin
                size={16}
                className="shrink-0"
              />

              {profile.city}

            </div>

            <p className="mt-2 line-clamp-2 text-xs text-text-secondary">
              {profile.address}
            </p>

            <div className="mt-3 flex flex-wrap gap-1">

              <span className="tag">
                {DIETS[profile.diet]}
              </span>

              <span className="tag">
                {formatMoney(profile.budget)}
              </span>

            </div>

            {profile.allergens.length > 0 && (
              <p className="mt-3 text-xs text-text-secondary">
                Avoids{" "}
                {profile.allergens
                  .join(", ")
                  .replaceAll("_", " ")}
              </p>
            )}

          </div>

          <button
            className="mt-4 flex w-full items-center
                       gap-2 px-2 py-3 text-sm
                       font-medium text-text-secondary"
            disabled={busy}
            onClick={logout}
          >
            <LogOut size={18} />

            Sign out
          </button>

        </div>

      </nav>

      {/* Main workspace */}

      <main className="flex min-w-0 flex-col lg:h-dvh lg:min-h-0">

        <header
          className="flex shrink-0 items-center
                     justify-between gap-3
                     border-b border-divider
                     bg-white px-5 py-4 sm:px-7"
        >

          <div className="flex items-center gap-3">

            <div
              className="grid h-10 w-10 shrink-0
                         place-items-center rounded-xl
                         bg-accent text-primary"
            >
              <Sparkles size={21} />
            </div>

            <div>
              <p className="font-bold">
                Genie
              </p>

              <p className="text-xs text-text-secondary">
                Your AI food assistant
              </p>
            </div>

          </div>

          <button
            className="flex max-w-[45%] items-center
                       gap-1.5 text-sm font-medium
                       text-text-secondary"
            onClick={() =>
              navigate("/preferences")
            }
          >

            <MapPin
              size={16}
              className="shrink-0"
            />

            <span className="truncate">
              {profile.city}
            </span>

            <ChevronDown size={15} />

          </button>

        </header>

        {error && (
          <div className="shrink-0 px-4 pt-3">

            <div
              role="alert"
              className="error-banner flex items-start gap-2"
            >

              <span className="flex-1">
                {error}
              </span>

              <button
                aria-label="Dismiss error"
                onClick={() => setError("")}
              >
                <X size={17} />
              </button>

            </div>

          </div>
        )}

        <Routes>

          <Route
            index
            element={
              <GeniePage
                profile={profile}
                cart={cart}
                orders={orders}
                history={history}
                suggestions={suggestions}
                pending={pending}
                trace={trace}
                busy={busy}
                onSend={sendMessage}
              />
            }
          />

          <Route
            path="orders"
            element={
              <div className="min-h-0 flex-1 overflow-y-auto">
                <OrdersPage
                  orders={orders}
                  busy={busy}
                  onSend={sendMessage}
                  onRefresh={manualRefresh}
                />
              </div>
            }
          />

          <Route
            path="preferences"
            element={
              <div className="min-h-0 flex-1 overflow-y-auto">
                <ProfilePage
                  profile={profile}
                  busy={busy}
                  onSave={saveProfile}
                />
              </div>
            }
          />

          <Route
            path="cart"
            element={
              <div className="min-h-0 flex-1 overflow-y-auto">
                <CartPanel {...cartProps} />
              </div>
            }
          />

          <Route
            path="*"
            element={
              <Navigate to="/" replace />
            }
          />

        </Routes>

      </main>

      {/* Persistent desktop cart */}

      <div
        className="hidden border-l border-divider
                   lg:block lg:h-dvh
                   lg:overflow-y-auto"
      >
        <CartPanel {...cartProps} />
      </div>

    </div>
  );
}