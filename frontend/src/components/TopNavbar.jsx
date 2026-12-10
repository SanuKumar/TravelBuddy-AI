import { useState } from "react";
import { Link, NavLink } from "react-router-dom";
import {
  Compass,
  Database,
  Hotel,
  Layers,
  LogIn,
  LogOut,
  Moon,
  PanelLeft,
  Plane,
  Server,
  Settings,
  Sun,
} from "lucide-react";

function getInitials(name) {
  const parts = String(name || "U").trim().split(/\s+/);
  return parts
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || "")
    .join("");
}

export default function TopNavbar({
  tripsCount,
  hotelsCount,
  onToggleSidebar,
  theme,
  onToggleTheme,
  apiStatus,
  readiness,
  user,
  onOpenAuth,
  onOpenProfile,
  onLogout,
}) {
  const [statusOpen, setStatusOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);

  const statusMeta = {
    online: { label: "Healthy", className: "status-online" },
    offline: { label: "Offline", className: "status-offline" },
    checking: { label: "Checking...", className: "status-checking" },
  }[apiStatus] || { label: "Checking...", className: "status-checking" };

  const pgOk = readiness?.dependencies?.postgres?.ok;
  const cacheBackend = readiness?.dependencies?.cache?.backend || "memory";

  return (
    <header className="top-navbar">
      <div className="navbar-inner">
        <div className="navbar-left">
          <button
            type="button"
            className="sidebar-toggle-btn"
            onClick={onToggleSidebar}
            aria-label="Toggle saved trips sidebar"
          >
            <PanelLeft size={16} aria-hidden="true" />
            <span className="trips-btn-text">Trips</span>
            {tripsCount > 0 && (
              <span className="nav-count-badge">{tripsCount}</span>
            )}
          </button>

          <Link to="/" className="navbar-brand">
            <span className="brand-logo" aria-hidden="true">
              <Plane size={16} />
            </span>
            <span className="brand-name">TravelBuddy AI</span>
          </Link>

          <nav className="navbar-links" aria-label="Primary navigation">
            <NavLink
              to="/"
              end
              className={({ isActive }) =>
                `nav-route-link ${isActive ? "active" : ""}`
              }
            >
              <Compass size={15} aria-hidden="true" />
              <span>Planner</span>
            </NavLink>

            <NavLink
              to="/hotels"
              className={({ isActive }) =>
                `nav-route-link ${isActive ? "active" : ""}`
              }
            >
              <Hotel size={15} aria-hidden="true" />
              <span>Hotels</span>
              {hotelsCount > 0 && (
                <span className="nav-sub-badge">{hotelsCount}</span>
              )}
            </NavLink>
          </nav>
        </div>

        <div className="navbar-right">
          <div className="status-popover-wrap">
            <button
              type="button"
              className={`status-pill ${statusMeta.className}`}
              onClick={() => {
                setStatusOpen((prev) => !prev);
                setAccountOpen(false);
              }}
              aria-expanded={statusOpen}
              title="View backend & infrastructure health"
            >
              <span className="status-dot" />
              <span className="status-pill-text">{statusMeta.label}</span>
            </button>

            {statusOpen && (
              <div
                className="status-popover"
                role="dialog"
                aria-label="System health details"
              >
                <div className="popover-title">Infrastructure Status</div>
                <div className="popover-row">
                  <span className="popover-key">
                    <Server size={14} aria-hidden="true" /> FastAPI
                  </span>
                  <span
                    className={`popover-val ${
                      apiStatus === "online" ? "val-ok" : "val-warn"
                    }`}
                  >
                    {apiStatus === "online" ? "Online" : apiStatus}
                  </span>
                </div>
                <div className="popover-row">
                  <span className="popover-key">
                    <Database size={14} aria-hidden="true" /> PostgreSQL
                  </span>
                  <span className={`popover-val ${pgOk ? "val-ok" : "val-warn"}`}>
                    {pgOk === true
                      ? "Connected"
                      : pgOk === false
                        ? "Degraded"
                        : "Pending"}
                  </span>
                </div>
                <div className="popover-row">
                  <span className="popover-key">
                    <Layers size={14} aria-hidden="true" /> Cache Layer
                  </span>
                  <span className="popover-val val-ok">
                    {cacheBackend === "redis" ? "Redis" : "In-Memory TTL"}
                  </span>
                </div>
              </div>
            )}
          </div>

          {user ? (
            <div className="status-popover-wrap">
              <button
                type="button"
                className="user-menu-btn"
                onClick={() => {
                  setAccountOpen((prev) => !prev);
                  setStatusOpen(false);
                }}
                aria-expanded={accountOpen}
              >
                <span className="user-avatar">{getInitials(user.name)}</span>
                <span className="user-menu-name">{user.name}</span>
              </button>

              {accountOpen && (
                <div
                  className="status-popover account-popover"
                  role="dialog"
                  aria-label="Account menu"
                >
                  <div className="account-popover-head">
                    <strong>{user.name}</strong>
                    <span>{user.email}</span>
                  </div>
                  <button
                    type="button"
                    className="profile-menu-item"
                    onClick={() => {
                      setAccountOpen(false);
                      onOpenProfile?.();
                    }}
                  >
                    <Settings size={14} aria-hidden="true" />
                    <span>Edit Profile</span>
                  </button>
                  <button
                    type="button"
                    className="logout-btn"
                    onClick={() => {
                      setAccountOpen(false);
                      onLogout();
                    }}
                  >
                    <LogOut size={14} aria-hidden="true" />
                    <span>Sign Out</span>
                  </button>
                </div>
              )}
            </div>
          ) : (
            <button
              type="button"
              className="signin-nav-btn"
              onClick={onOpenAuth}
            >
              <LogIn size={15} aria-hidden="true" />
              <span>Sign In</span>
            </button>
          )}

          <button
            type="button"
            className="theme-toggle-btn"
            onClick={onToggleTheme}
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
            title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
          >
            {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
          </button>
        </div>
      </div>

      <nav className="mobile-nav-strip" aria-label="Mobile navigation">
        <NavLink
          to="/"
          end
          className={({ isActive }) =>
            `mobile-nav-tab ${isActive ? "active" : ""}`
          }
        >
          <Compass size={15} aria-hidden="true" />
          <span>Planner</span>
        </NavLink>
        <NavLink
          to="/hotels"
          className={({ isActive }) =>
            `mobile-nav-tab ${isActive ? "active" : ""}`
          }
        >
          <Hotel size={15} aria-hidden="true" />
          <span>Hotels</span>
          {hotelsCount > 0 && (
            <span className="nav-sub-badge">{hotelsCount}</span>
          )}
        </NavLink>
      </nav>
    </header>
  );
}
