import { useCallback, useEffect, useRef, useState } from "react";
import { Navigate, Route, Routes, useNavigate, useParams } from "react-router-dom";
import { AlertCircle, CheckCircle2, X } from "lucide-react";
import {
  checkHealth,
  checkReadiness,
  deleteTripById,
  fetchCurrentUser,
  fetchTripById,
  fetchTrips,
  logoutUser,
  streamTravelPlan,
} from "./api.js";
import AgentTimeline from "./components/AgentTimeline.jsx";
import AuthModal from "./components/AuthModal.jsx";
import HeroSection from "./components/HeroSection.jsx";
import PlannerCard from "./components/PlannerCard.jsx";
import ProfileModal from "./components/ProfileModal.jsx";
import ResultSection from "./components/ResultSection.jsx";
import TopNavbar from "./components/TopNavbar.jsx";
import TripSidebar from "./components/TripSidebar.jsx";
import HotelDetailPage from "./pages/HotelDetailPage.jsx";
import HotelsPage from "./pages/HotelsPage.jsx";

const THREAD_STORAGE_KEY = "travel_thread_id";
const THEME_STORAGE_KEY = "travelbuddy_theme";
const HOTELS_STORAGE_KEY = "travelbuddy_hotels_cache";

const INITIAL_PIPELINE = {
  isRunning: false,
  intent: null,
  activeNodes: [],
  completedNodes: [],
  plannedNodes: [],
  timings: {},
  startedAt: null,
  totalDuration: null,
};

function tripsStorageKey(ownerId) {
  return `travelbuddy_saved_trips:${ownerId || "default"}`;
}

function loadCachedHotels() {
  try {
    const raw = sessionStorage.getItem(HOTELS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function loadLocalTrips(ownerId) {
  if (!ownerId) return [];
  try {
    const raw = localStorage.getItem(tripsStorageKey(ownerId));
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function saveLocalTrips(ownerId, list) {
  if (!ownerId) return;
  try {
    localStorage.setItem(
      tripsStorageKey(ownerId),
      JSON.stringify(list.slice(0, 30))
    );
  } catch {
    // Ignore storage quota errors
  }
}

function deriveLocalTitle(query) {
  const cleaned = String(query || "")
    .trim()
    .replace(/\s+/g, " ")
    .replace(/^plan\s+(a|an|me\s+a)?\s*/i, "");
  if (!cleaned) return "Saved Travel Plan";
  const titled = cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
  return titled.length > 80 ? `${titled.slice(0, 77).trim()}...` : titled;
}

function mergeTripLists(serverTrips, localTrips) {
  const byId = new Map();
  for (const item of localTrips) {
    if (item?.thread_id) {
      byId.set(item.thread_id, item);
    }
  }
  for (const item of serverTrips) {
    if (item?.thread_id) {
      const existing = byId.get(item.thread_id);
      byId.set(item.thread_id, existing ? { ...existing, ...item } : item);
    }
  }
  return Array.from(byId.values()).sort((a, b) => {
    const ta = new Date(a.updated_at || 0).getTime();
    const tb = new Date(b.updated_at || 0).getTime();
    return tb - ta;
  });
}

function TripRouteLoader({ onSelectTrip, activeThreadId, children }) {
  const { threadId: routeThreadId } = useParams();

  useEffect(() => {
    if (routeThreadId && routeThreadId !== activeThreadId) {
      onSelectTrip(routeThreadId, { silentNavigate: true });
    }
  }, [routeThreadId, activeThreadId, onSelectTrip]);

  return children;
}

export default function App() {
  const navigate = useNavigate();

  const [userInput, setUserInput] = useState("");
  const [threadId, setThreadId] = useState(
    () => localStorage.getItem(THREAD_STORAGE_KEY) || null
  );
  const [theme, setTheme] = useState(
    () => localStorage.getItem(THEME_STORAGE_KEY) || "dark"
  );
  const [user, setUser] = useState(null);
  const [ownerId, setOwnerId] = useState(null);
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [profileModalOpen, setProfileModalOpen] = useState(false);

  const [result, setResult] = useState(null);
  const [hotels, setHotels] = useState(loadCachedHotels);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [apiStatus, setApiStatus] = useState("checking");
  const [readiness, setReadiness] = useState(null);
  const [pipeline, setPipeline] = useState(INITIAL_PIPELINE);

  const [trips, setTrips] = useState([]);
  const [isLoadingTrips, setIsLoadingTrips] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const resultSectionRef = useRef(null);
  const inputRef = useRef(null);
  const abortControllerRef = useRef(null);
  const toastTimerRef = useRef(null);

  const showToast = useCallback((message) => {
    setToast(message);
    if (toastTimerRef.current) {
      clearTimeout(toastTimerRef.current);
    }
    toastTimerRef.current = setTimeout(() => setToast(""), 3000);
  }, []);

  const updateHotels = useCallback((nextHotels) => {
    const normalized = Array.isArray(nextHotels) ? nextHotels : [];
    setHotels(normalized);
    try {
      sessionStorage.setItem(HOTELS_STORAGE_KEY, JSON.stringify(normalized));
    } catch {
      // Ignore storage quota errors
    }
  }, []);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem(THEME_STORAGE_KEY, theme);
  }, [theme]);

  const loadTrips = useCallback(
    async (explicitOwnerId) => {
      const targetOwner = explicitOwnerId || ownerId;
      setIsLoadingTrips(true);
      try {
        const serverList = await fetchTrips();
        const localList = loadLocalTrips(targetOwner);
        const merged = mergeTripLists(serverList, localList);
        saveLocalTrips(targetOwner, merged);
        setTrips(merged);
      } catch {
        setTrips(loadLocalTrips(targetOwner));
      } finally {
        setIsLoadingTrips(false);
      }
    },
    [ownerId]
  );

  useEffect(() => {
    let cancelled = false;

    async function bootstrap() {
      try {
        await checkHealth();
        if (!cancelled) {
          setApiStatus("online");
        }
        const [meInfo, readyInfo] = await Promise.all([
          fetchCurrentUser().catch(() => ({ authenticated: false, owner_id: null, user: null })),
          checkReadiness().catch(() => null),
        ]);
        if (cancelled) return;

        if (readyInfo) {
          setReadiness(readyInfo);
        }
        setUser(meInfo.authenticated ? meInfo.user : null);
        setOwnerId(meInfo.owner_id || null);

        const initialLocal = loadLocalTrips(meInfo.owner_id);
        if (initialLocal.length > 0) {
          setTrips(initialLocal);
        }
        await loadTrips(meInfo.owner_id);
      } catch {
        if (!cancelled) {
          setApiStatus("offline");
        }
      }
    }

    bootstrap();
    return () => {
      cancelled = true;
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (result && resultSectionRef.current) {
      resultSectionRef.current.scrollIntoView({
        behavior: "smooth",
        block: "start",
      });
    }
  }, [result]);

  const handleToggleTheme = () => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"));
  };

  const handleCancel = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
  }, []);

  const handleAuthSuccess = async (authData) => {
    const loggedInUser = authData.user;
    setUser(loggedInUser);
    setOwnerId(loggedInUser.id);
    await loadTrips(loggedInUser.id);

    const migrated = authData.migrated_trips || 0;
    showToast(
      migrated > 0
        ? `Signed in as ${loggedInUser.name} (${migrated} guest trip${migrated > 1 ? "s" : ""} synced!)`
        : `Signed in as ${loggedInUser.name}`
    );
  };

  const handleProfileUpdated = (updatedUser) => {
    setUser(updatedUser);
    showToast("Account details updated");
  };

  const handleLogout = async () => {
    handleCancel();
    try {
      await logoutUser();
    } catch {
      // Clear client state even if network hiccups
    }
    setUser(null);
    setThreadId(null);
    localStorage.removeItem(THREAD_STORAGE_KEY);
    setResult(null);
    setPipeline(INITIAL_PIPELINE);

    const meInfo = await fetchCurrentUser().catch(() => ({
      authenticated: false,
      owner_id: null,
      user: null,
    }));
    setOwnerId(meInfo.owner_id || null);
    await loadTrips(meInfo.owner_id);
    navigate("/");
    showToast("Signed out — switched to private guest session");
  };

  const handleSelectTrip = useCallback(
    async (selectedThreadId, options = {}) => {
      setError("");
      handleCancel();
      try {
        let saved = null;
        try {
          saved = await fetchTripById(selectedThreadId);
        } catch {
          const localMatch = loadLocalTrips(ownerId).find(
            (t) => t.thread_id === selectedThreadId && t.answer
          );
          if (localMatch) {
            saved = localMatch;
          } else {
            throw new Error("Could not load saved trip.");
          }
        }
        setThreadId(saved.thread_id);
        localStorage.setItem(THREAD_STORAGE_KEY, saved.thread_id);
        setResult(saved);
        if (Array.isArray(saved.hotel_items) && saved.hotel_items.length > 0) {
          updateHotels(saved.hotel_items);
        }
        setPipeline(INITIAL_PIPELINE);
        if (!options.silentNavigate) {
          navigate(`/trips/${encodeURIComponent(saved.thread_id)}`);
        }
        showToast("Loaded saved trip");
      } catch (err) {
        setError(err.message || "Could not load saved trip.");
      }
    },
    [handleCancel, navigate, ownerId, showToast, updateHotels]
  );

  const handleDeleteTrip = async (targetThreadId) => {
    try {
      try {
        await deleteTripById(targetThreadId);
      } catch {
        // Still allow removing a locally cached trip if backend record doesn't exist
      }
      setTrips((prev) => {
        const next = prev.filter((t) => t.thread_id !== targetThreadId);
        saveLocalTrips(ownerId, next);
        return next;
      });
      if (targetThreadId === threadId) {
        setThreadId(null);
        localStorage.removeItem(THREAD_STORAGE_KEY);
        setResult(null);
        setPipeline(INITIAL_PIPELINE);
        navigate("/");
      }
      showToast("Deleted trip");
    } catch (err) {
      setError(err.message || "Could not delete trip.");
    }
  };

  const handleRefineDay = (dayNumber) => {
    setUserInput(
      `Refine Day ${dayNumber} with better pacing, local dining spots, and lower transit time.`
    );
    window.scrollTo({ top: 0, behavior: "smooth" });
    setTimeout(() => inputRef.current?.focus(), 350);
  };

  const handlePlanWithHotel = (hotel, swapIntoCurrent) => {
    if (swapIntoCurrent && result) {
      setUserInput(
        `Update my hotel choice to "${hotel.name}" (${hotel.source_domain || ""}) and adjust nearby sightseeing and budget accordingly.`
      );
    } else {
      handleCancel();
      setThreadId(null);
      localStorage.removeItem(THREAD_STORAGE_KEY);
      setResult(null);
      setPipeline(INITIAL_PIPELINE);
      setUserInput(
        `Plan a 5-day trip staying at "${hotel.name}" including flights, nearby sightseeing, dining, and estimated budget.`
      );
    }
    setTimeout(() => inputRef.current?.focus(), 200);
  };

  const handleSubmit = async () => {
    setError("");
    const trimmed = userInput.trim();

    if (!trimmed) {
      setError("Please enter your travel request first.");
      return;
    }

    const controller = new AbortController();
    abortControllerRef.current = controller;

    setIsLoading(true);
    setPipeline({
      isRunning: true,
      intent: null,
      activeNodes: ["router_agent"],
      completedNodes: [],
      plannedNodes: [],
      timings: {},
      startedAt: Date.now(),
      totalDuration: null,
    });

    try {
      const data = await streamTravelPlan({
        message: trimmed,
        threadId,
        signal: controller.signal,
        onEvent: (event) => {
          if (event.type === "start") {
            setPipeline((prev) => ({
              ...prev,
              activeNodes: event.active_nodes || ["router_agent"],
            }));
          } else if (event.type === "node_update") {
            setPipeline((prev) => {
              const completedNodes = prev.completedNodes.includes(event.node)
                ? prev.completedNodes
                : [...prev.completedNodes, event.node];
              const timings =
                typeof event.duration_s === "number"
                  ? { ...prev.timings, [event.node]: event.duration_s }
                  : prev.timings;

              return {
                ...prev,
                intent: event.intent || prev.intent,
                plannedNodes: event.planned_nodes || prev.plannedNodes,
                activeNodes: event.active_nodes || [],
                completedNodes,
                timings,
              };
            });
          } else if (event.type === "complete" && event.data) {
            setPipeline((prev) => ({
              ...prev,
              isRunning: false,
              activeNodes: [],
              intent: event.data.intent || prev.intent,
              timings: { ...prev.timings, ...(event.data.node_timings || {}) },
              totalDuration: event.data.total_duration_s ?? prev.totalDuration,
            }));
          }
        },
      });

      setThreadId(data.thread_id);
      localStorage.setItem(THREAD_STORAGE_KEY, data.thread_id);
      setResult(data);
      if (Array.isArray(data.hotel_items) && data.hotel_items.length > 0) {
        updateHotels(data.hotel_items);
      }

      const nowIso = new Date().toISOString();
      setTrips((prev) => {
        const existing = prev.find((t) => t.thread_id === data.thread_id);
        const optimisticEntry = {
          ...data,
          title: existing?.title || deriveLocalTitle(trimmed),
          last_query: trimmed,
          turns: (existing?.turns || 0) + 1,
          created_at: existing?.created_at || nowIso,
          updated_at: nowIso,
        };
        const next = [
          optimisticEntry,
          ...prev.filter((t) => t.thread_id !== data.thread_id),
        ];
        saveLocalTrips(ownerId, next);
        return next;
      });

      setApiStatus("online");
      loadTrips(ownerId);
      showToast("Travel plan ready!");
    } catch (err) {
      if (err.name === "AbortError") {
        showToast("Generation cancelled");
      } else {
        setError(err.message || "Something went wrong.");
      }
      setPipeline((prev) => ({
        ...prev,
        isRunning: false,
        activeNodes: [],
      }));
    } finally {
      abortControllerRef.current = null;
      setIsLoading(false);
    }
  };

  const handleResetThread = () => {
    handleCancel();
    setThreadId(null);
    localStorage.removeItem(THREAD_STORAGE_KEY);
    setResult(null);
    setPipeline(INITIAL_PIPELINE);
    setError("");
    setUserInput("");
    navigate("/");
  };

  const plannerView = (
    <main className="app-container">
      <HeroSection />

      <PlannerCard
        userInput={userInput}
        onInputChange={setUserInput}
        onSubmit={handleSubmit}
        onCancel={handleCancel}
        isLoading={isLoading}
        threadId={threadId}
        hasResult={Boolean(result)}
        onResetThread={handleResetThread}
        inputRef={inputRef}
      />

      <AgentTimeline pipeline={pipeline} />

      {isLoading && !result && (
        <section className="skeleton-card" aria-hidden="true">
          <div className="skeleton-line skeleton-title" />
          <div className="skeleton-line skeleton-sub" />
          <div className="skeleton-grid">
            <div className="skeleton-block" />
            <div className="skeleton-block" />
          </div>
          <div className="skeleton-line" />
          <div className="skeleton-line skeleton-short" />
        </section>
      )}

      {error && (
        <section className="error-box" role="alert">
          <div className="error-content">
            <AlertCircle size={18} aria-hidden="true" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            className="error-dismiss"
            onClick={() => setError("")}
            aria-label="Dismiss error"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </section>
      )}

      <ResultSection
        result={result}
        sectionRef={resultSectionRef}
        onError={setError}
        onNotify={showToast}
        onRefineDay={handleRefineDay}
      />
    </main>
  );

  return (
    <>
      <div className="page-bg" aria-hidden="true">
        <div className="gradient-circle circle-1" />
        <div className="gradient-circle circle-2" />
        <div className="gradient-circle circle-3" />
      </div>

      <div className="app-shell">
        <TripSidebar
          trips={trips}
          activeThreadId={threadId}
          isOpen={sidebarOpen}
          isLoadingTrips={isLoadingTrips}
          user={user}
          onOpenAuth={() => setAuthModalOpen(true)}
          onOpenProfile={() => setProfileModalOpen(true)}
          onClose={() => setSidebarOpen(false)}
          onRefresh={() => loadTrips(ownerId)}
          onNewTrip={handleResetThread}
          onSelectTrip={handleSelectTrip}
          onDeleteTrip={handleDeleteTrip}
        />

        <div className="app-main-column">
          <TopNavbar
            tripsCount={trips.length}
            hotelsCount={hotels.length}
            onToggleSidebar={() => {
              setSidebarOpen((prev) => {
                const next = !prev;
                if (next) {
                  loadTrips(ownerId);
                }
                return next;
              });
            }}
            theme={theme}
            onToggleTheme={handleToggleTheme}
            apiStatus={apiStatus}
            readiness={readiness}
            user={user}
            onOpenAuth={() => setAuthModalOpen(true)}
            onOpenProfile={() => setProfileModalOpen(true)}
            onLogout={handleLogout}
          />

          <Routes>
            <Route path="/" element={plannerView} />
            <Route
              path="/trips/:threadId"
              element={
                <TripRouteLoader
                  onSelectTrip={handleSelectTrip}
                  activeThreadId={result ? threadId : null}
                >
                  {plannerView}
                </TripRouteLoader>
              }
            />
            <Route
              path="/hotels"
              element={
                <HotelsPage
                  hotels={hotels}
                  onHotelsUpdate={updateHotels}
                  activeTripTitle={result?.title}
                  activeThreadId={result ? threadId : null}
                  onNotify={showToast}
                />
              }
            />
            <Route
              path="/hotels/:hotelId"
              element={
                <HotelDetailPage
                  hotels={hotels}
                  onHotelsUpdate={updateHotels}
                  activeThreadId={threadId}
                  hasActiveTrip={Boolean(result)}
                  onPlanWithHotel={handlePlanWithHotel}
                />
              }
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>

          <footer>
            Built with React, FastAPI, LangGraph, Groq, PostgreSQL, Redis,
            Tavily and AviationStack
          </footer>
        </div>
      </div>

      <AuthModal
        isOpen={authModalOpen}
        onClose={() => setAuthModalOpen(false)}
        onAuthSuccess={handleAuthSuccess}
      />

      <ProfileModal
        isOpen={profileModalOpen}
        user={user}
        onClose={() => setProfileModalOpen(false)}
        onProfileUpdated={handleProfileUpdated}
      />

      {toast && (
        <div className="toast-banner" role="status" aria-live="polite">
          <CheckCircle2 size={16} aria-hidden="true" />
          <span>{toast}</span>
        </div>
      )}
    </>
  );
}
