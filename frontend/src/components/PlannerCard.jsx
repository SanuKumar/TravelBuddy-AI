import { RotateCcw, Send } from "lucide-react";

const QUICK_PROMPTS = [
  {
    label: "Japan Trip",
    prompt:
      "Plan a complete 7 days Japan trip from Bangladesh including flights, hotels and sightseeing under 2 lakhs.",
  },
  {
    label: "Dubai Trip",
    prompt:
      "Plan a 5 days Dubai trip from Dhaka with flights, hotels and sightseeing.",
  },
  {
    label: "Thailand Trip",
    prompt:
      "Plan a 7 days Thailand trip from Bangladesh with budget hotels and sightseeing.",
  },
  {
    label: "Global Flights",
    prompt: "Give me all country flight info.",
  },
];

export default function PlannerCard({
  userInput,
  onInputChange,
  onSubmit,
  isLoading,
  apiStatus,
  threadId,
  onResetThread,
}) {
  const handleKeyDown = (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      if (!isLoading) {
        onSubmit();
      }
    }
  };

  const statusConfig = {
    online: { label: "Online", className: "status-pill status-online" },
    offline: { label: "Offline", className: "status-pill status-offline" },
    checking: { label: "Checking...", className: "status-pill status-checking" },
  };

  const currentStatus = statusConfig[apiStatus] || statusConfig.checking;

  return (
    <section className="planner-card">
      <div className="card-header">
        <div>
          <h2>Where do you want to go?</h2>
          <p>
            Example: Plan a complete 7 days Japan trip from Bangladesh under 2
            lakhs.
          </p>
        </div>

        <div className="header-meta">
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
          <div className={currentStatus.className}>
            <span className="status-dot" />
            <span>{currentStatus.label}</span>
          </div>
        </div>
      </div>

      <form
        className="input-area"
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit();
        }}
      >
        <textarea
          id="userInput"
          value={userInput}
          onChange={(event) => onInputChange(event.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isLoading}
          placeholder="Plan a complete 7 days Japan trip including flights, hotels and sightseeing under 2 lakhs..."
          aria-label="Travel request"
        />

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
              <span>Generate Plan</span>
            </span>
          )}
        </button>
      </form>

      <div className="planner-footer-row">
        <div className="quick-prompts">
          {QUICK_PROMPTS.map((item) => (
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
    </section>
  );
}
