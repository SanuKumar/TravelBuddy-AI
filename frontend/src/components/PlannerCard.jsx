import { useState } from "react";
import {
  Compass,
  RotateCcw,
  Send,
  SlidersHorizontal,
  Sparkles,
  Square,
} from "lucide-react";

const DESTINATION_CARDS = [
  {
    id: "japan",
    title: "Tokyo & Kyoto",
    meta: "7 Days • Under 2 Lakhs",
    tag: "Culture & Rail",
    accent: "card-accent-blue",
    prompt:
      "Plan a complete 7 days Japan trip from Bangladesh including flights, hotels and sightseeing under 2 lakhs.",
  },
  {
    id: "dubai",
    title: "Dubai Explorer",
    meta: "5 Days • Mid-Range",
    tag: "City & Desert",
    accent: "card-accent-amber",
    prompt:
      "Plan a 5 days Dubai trip from Dhaka with flights, hotels and sightseeing.",
  },
  {
    id: "thailand",
    title: "Thailand Getaway",
    meta: "7 Days • Budget-Friendly",
    tag: "Beaches & Food",
    accent: "card-accent-teal",
    prompt:
      "Plan a 7 days Thailand trip from Bangladesh with budget hotels and sightseeing.",
  },
  {
    id: "europe",
    title: "Paris & Rome",
    meta: "6 Days • Balanced",
    tag: "Art & Landmarks",
    accent: "card-accent-purple",
    prompt:
      "Plan a 6 days Paris and Rome trip from Delhi with flights, central hotels, and a balanced budget under $2200.",
  },
];

const FOLLOWUP_PROMPTS = [
  {
    label: "25% Lower Budget",
    prompt:
      "Refine the itinerary to be 25% more budget-friendly without skipping top sights.",
  },
  {
    label: "Boutique Hotels",
    prompt:
      "Suggest quieter boutique hotels in a central neighborhood instead.",
  },
  {
    label: "Local Food Spots",
    prompt:
      "Update Day 2 and Day 3 with authentic local street food and cafe recommendations.",
  },
  {
    label: "Alternate Flights",
    prompt: "Check flights from Kolkata instead for better layover options.",
  },
];

const TRAVEL_STYLES = ["Budget", "Balanced", "Luxury"];

export default function PlannerCard({
  userInput,
  onInputChange,
  onSubmit,
  onCancel,
  isLoading,
  threadId,
  hasResult,
  onResetThread,
  inputRef,
}) {
  const [showBuilder, setShowBuilder] = useState(false);
  const [origin, setOrigin] = useState("Dhaka");
  const [destination, setDestination] = useState("Japan");
  const [days, setDays] = useState("5");
  const [style, setStyle] = useState("Balanced");
  const [budget, setBudget] = useState("$1500");

  const handleApplyBuilder = () => {
    const cleanOrigin = origin.trim();
    const cleanDest = destination.trim() || "Japan";
    const cleanDays = Math.max(1, Math.min(30, Number(days) || 5));
    const cleanBudget = budget.trim();

    const parts = [
      `Plan a complete ${cleanDays}-day ${style.toLowerCase()} trip to ${cleanDest}`,
    ];
    if (cleanOrigin) {
      parts.push(`from ${cleanOrigin}`);
    }
    if (cleanBudget) {
      parts.push(`within a budget of ${cleanBudget}`);
    }
    parts.push("including flights, hotels, dining, and day-by-day sightseeing.");

    onInputChange(parts.join(" "));
    setShowBuilder(false);
    inputRef?.current?.focus();
  };

  const handleKeyDown = (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      if (!isLoading) {
        onSubmit();
      }
    }
  };

  return (
    <section className="planner-card">
      <div className="card-header">
        <div>
          <h2>
            {hasResult
              ? "Refine your trip or pivot anytime"
              : "Where do you want to go?"}
          </h2>
          <p>
            {hasResult
              ? "Follow-up requests reuse your PostgreSQL checkpoint and only re-run the required agents."
              : "Describe your dream trip naturally, or use the Quick Trip Builder to compose a prompt."}
          </p>
        </div>

        <div className="header-meta">
          <button
            type="button"
            className={`builder-toggle-btn ${showBuilder ? "active" : ""}`}
            onClick={() => setShowBuilder((prev) => !prev)}
            disabled={isLoading}
          >
            <SlidersHorizontal size={14} aria-hidden="true" />
            <span>Trip Builder</span>
          </button>

          {threadId && (
            <button
              type="button"
              className="reset-thread-btn"
              onClick={onResetThread}
              disabled={isLoading}
              title="Start a fresh conversation thread"
            >
              <RotateCcw size={14} aria-hidden="true" />
              <span>New Trip</span>
            </button>
          )}
        </div>
      </div>

      {showBuilder && (
        <div className="trip-builder-panel">
          <div className="builder-grid">
            <label className="builder-field">
              <span>Origin City / Country</span>
              <input
                type="text"
                value={origin}
                onChange={(e) => setOrigin(e.target.value)}
                placeholder="e.g., Dhaka, Delhi, NYC"
              />
            </label>

            <label className="builder-field">
              <span>Destination</span>
              <input
                type="text"
                value={destination}
                onChange={(e) => setDestination(e.target.value)}
                placeholder="e.g., Tokyo, Dubai, Paris"
              />
            </label>

            <label className="builder-field">
              <span>Duration (Days)</span>
              <input
                type="number"
                min="1"
                max="30"
                value={days}
                onChange={(e) => setDays(e.target.value)}
              />
            </label>

            <label className="builder-field">
              <span>Target Budget</span>
              <input
                type="text"
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
                placeholder="e.g., $1500 or 2 lakhs"
              />
            </label>
          </div>

          <div className="builder-footer">
            <div className="style-pills" role="group" aria-label="Travel style">
              {TRAVEL_STYLES.map((option) => (
                <button
                  key={option}
                  type="button"
                  className={`style-pill ${style === option ? "active" : ""}`}
                  onClick={() => setStyle(option)}
                >
                  {option}
                </button>
              ))}
            </div>

            <button
              type="button"
              className="builder-apply-btn"
              onClick={handleApplyBuilder}
            >
              <Sparkles size={14} aria-hidden="true" />
              <span>Compose Prompt</span>
            </button>
          </div>
        </div>
      )}

      <form
        className="input-area"
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit();
        }}
      >
        <textarea
          ref={inputRef}
          id="userInput"
          value={userInput}
          onChange={(event) => onInputChange(event.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isLoading}
          placeholder={
            hasResult
              ? "Ask for a refinement (e.g., Make Day 2 cheaper, or find boutique hotels near Shibuya)..."
              : "Plan a complete 7 days Japan trip including flights, hotels and sightseeing under 2 lakhs..."
          }
          aria-label="Travel request"
        />

        <div className="submit-stack">
          <button
            id="sendBtn"
            type="submit"
            disabled={isLoading}
            aria-busy={isLoading}
          >
            {isLoading ? (
              <span className="btn-loading">
                <span className="loader" aria-hidden="true" />
                <span>Planning...</span>
              </span>
            ) : (
              <span className="btn-content">
                <Send size={17} aria-hidden="true" />
                <span>{hasResult ? "Update Plan" : "Generate Plan"}</span>
              </span>
            )}
          </button>

          {isLoading && onCancel && (
            <button type="button" className="cancel-btn" onClick={onCancel}>
              <Square size={13} aria-hidden="true" />
              <span>Cancel</span>
            </button>
          )}
        </div>
      </form>

      {hasResult ? (
        <div className="planner-footer-row">
          <div className="quick-prompts">
            <span className="prompts-label">Quick follow-ups:</span>
            {FOLLOWUP_PROMPTS.map((item) => (
              <button
                key={item.label}
                type="button"
                disabled={isLoading}
                onClick={() => onInputChange(item.prompt)}
              >
                {item.label}
              </button>
            ))}
          </div>
          <span className="shortcut-hint">Ctrl / Cmd + Enter to send</span>
        </div>
      ) : (
        <div className="starter-cards-section">
          <div className="starter-header">
            <span className="starter-label">
              <Compass size={14} aria-hidden="true" /> Curated Starter Trips
            </span>
            <span className="shortcut-hint">Ctrl / Cmd + Enter to send</span>
          </div>
          <div className="destination-cards-grid">
            {DESTINATION_CARDS.map((card) => (
              <button
                key={card.id}
                type="button"
                className={`destination-card ${card.accent}`}
                disabled={isLoading}
                onClick={() => {
                  onInputChange(card.prompt);
                  inputRef?.current?.focus();
                }}
              >
                <span className="dest-tag">{card.tag}</span>
                <strong className="dest-title">{card.title}</strong>
                <span className="dest-meta">{card.meta}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
