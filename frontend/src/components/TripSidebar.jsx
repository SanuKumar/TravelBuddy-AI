import { useMemo, useState } from "react";
import { Clock, Compass, LogIn, Plus, RefreshCw, Search, ShieldCheck, Trash2, X } from "lucide-react";

function formatRelativeTime(isoString) {
  if (!isoString) return "";
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return "";

  const diffMs = Date.now() - date.getTime();
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

export default function TripSidebar({
  trips,
  activeThreadId,
  isOpen,
  isLoadingTrips,
  user,
  onOpenAuth,
  onOpenProfile,
  onClose,
  onRefresh,
  onNewTrip,
  onSelectTrip,
  onDeleteTrip,
}) {
  const [searchQuery, setSearchQuery] = useState("");

  const filteredTrips = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return trips;
    return trips.filter(
      (t) =>
        (t.title || "").toLowerCase().includes(q) ||
        (t.last_query || "").toLowerCase().includes(q)
    );
  }, [trips, searchQuery]);

  return (
    <>
      {isOpen && (
        <div
          className="sidebar-backdrop"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        className={`trip-sidebar ${isOpen ? "open" : ""}`}
        aria-label="Saved trips"
      >
        <div className="sidebar-header">
          <div className="sidebar-brand">
            <Compass size={18} aria-hidden="true" />
            <span>Saved Trips</span>
          </div>
          <div className="sidebar-header-actions">
            {onRefresh && (
              <button
                type="button"
                className="sidebar-close-btn"
                onClick={onRefresh}
                disabled={isLoadingTrips}
                title="Refresh saved trips from database"
                aria-label="Refresh saved trips"
              >
                <RefreshCw
                  size={15}
                  className={isLoadingTrips ? "spin-icon" : ""}
                  aria-hidden="true"
                />
              </button>
            )}
            <button
              type="button"
              className="sidebar-close-btn"
              onClick={onClose}
              aria-label="Close saved trips sidebar"
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>
        </div>

        <button
          type="button"
          className="sidebar-new-btn"
          onClick={() => {
            onNewTrip();
            onClose();
          }}
        >
          <Plus size={16} aria-hidden="true" />
          <span>New Trip Plan</span>
        </button>

        {trips.length > 0 && (
          <div className="sidebar-search">
            <Search size={14} aria-hidden="true" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search saved trips..."
              aria-label="Search saved trips"
            />
            {searchQuery && (
              <button
                type="button"
                className="sidebar-search-clear"
                onClick={() => setSearchQuery("")}
                aria-label="Clear search"
              >
                <X size={12} />
              </button>
            )}
          </div>
        )}

        <div className="sidebar-list">
          {isLoadingTrips ? (
            <p className="sidebar-empty">Loading saved trips...</p>
          ) : trips.length === 0 ? (
            <p className="sidebar-empty">
              No saved trips yet. Generate your first itinerary and it will
              appear here automatically.
            </p>
          ) : filteredTrips.length === 0 ? (
            <p className="sidebar-empty">
              No trips match &ldquo;{searchQuery}&rdquo;.
            </p>
          ) : (
            filteredTrips.map((trip) => {
              const isActive = trip.thread_id === activeThreadId;
              const budgetTotal = trip.budget_breakdown?.total_estimated;
              const budgetCurrency = trip.budget_breakdown?.currency || "USD";

              return (
                <div
                  key={trip.thread_id}
                  className={`sidebar-trip-item ${isActive ? "active" : ""}`}
                >
                  <button
                    type="button"
                    className="sidebar-trip-main"
                    onClick={() => {
                      onSelectTrip(trip.thread_id);
                      onClose();
                    }}
                  >
                    <span className="sidebar-trip-title">{trip.title}</span>
                    <span className="sidebar-trip-meta">
                      <Clock size={12} aria-hidden="true" />
                      <span>{formatRelativeTime(trip.updated_at)}</span>
                      {trip.turns > 1 && <span>• {trip.turns} turns</span>}
                      {typeof budgetTotal === "number" && budgetTotal > 0 && (
                        <span>
                          • {budgetCurrency}{" "}
                          {Math.round(budgetTotal).toLocaleString()}
                        </span>
                      )}
                    </span>
                  </button>

                  <button
                    type="button"
                    className="sidebar-delete-btn"
                    title="Delete saved trip"
                    aria-label={`Delete ${trip.title}`}
                    onClick={(event) => {
                      event.stopPropagation();
                      onDeleteTrip(trip.thread_id);
                    }}
                  >
                    <Trash2 size={14} aria-hidden="true" />
                  </button>
                </div>
              );
            })
          )}
        </div>

        <div className="sidebar-auth-footer">
          {user ? (
            <button
              type="button"
              className="sidebar-account-badge sidebar-account-btn"
              onClick={() => {
                onClose();
                onOpenProfile?.();
              }}
              title="Edit account details"
            >
              <ShieldCheck size={15} aria-hidden="true" />
              <div>
                <strong>{user.name}</strong>
                <span>Edit profile • Trips synced</span>
              </div>
            </button>
          ) : (
            <div className="sidebar-guest-box">
              <p>
                <strong>Guest Session:</strong> Trips are private to this
                browser.
              </p>
              <button
                type="button"
                className="sidebar-signin-btn"
                onClick={() => {
                  onClose();
                  onOpenAuth?.();
                }}
              >
                <LogIn size={14} aria-hidden="true" />
                <span>Sign In to Sync</span>
              </button>
            </div>
          )}
        </div>
      </aside>
    </>
  );
}
