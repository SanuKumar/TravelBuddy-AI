import { useEffect, useRef, useState } from "react";
import { AlertCircle, X } from "lucide-react";
import { checkHealth, generateTravelPlan } from "./api.js";
import HeroSection from "./components/HeroSection.jsx";
import PlannerCard from "./components/PlannerCard.jsx";
import ResultSection from "./components/ResultSection.jsx";

const THREAD_STORAGE_KEY = "travel_thread_id";

export default function App() {
  const [userInput, setUserInput] = useState("");
  const [threadId, setThreadId] = useState(
    () => localStorage.getItem(THREAD_STORAGE_KEY) || null
  );
  const [result, setResult] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [apiStatus, setApiStatus] = useState("checking");
  const resultSectionRef = useRef(null);

  useEffect(() => {
    let cancelled = false;

    async function verifyHealth() {
      try {
        await checkHealth();
        if (!cancelled) {
          setApiStatus("online");
        }
      } catch {
        if (!cancelled) {
          setApiStatus("offline");
        }
      }
    }

    verifyHealth();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (result && resultSectionRef.current) {
      resultSectionRef.current.scrollIntoView({
        behavior: "smooth",
        block: "start",
      });
    }
  }, [result]);

  const handleSubmit = async () => {
    setError("");
    const trimmed = userInput.trim();

    if (!trimmed) {
      setError("Please enter your travel request first.");
      return;
    }

    setIsLoading(true);
    try {
      const data = await generateTravelPlan({
        message: trimmed,
        threadId,
      });

      setThreadId(data.thread_id);
      localStorage.setItem(THREAD_STORAGE_KEY, data.thread_id);
      setResult(data);
      setApiStatus("online");
    } catch (err) {
      setError(err.message || "Something went wrong.");
    } finally {
      setIsLoading(false);
    }
  };

  const handleResetThread = () => {
    setThreadId(null);
    localStorage.removeItem(THREAD_STORAGE_KEY);
    setResult(null);
    setError("");
  };

  return (
    <>
      <div className="page-bg" aria-hidden="true">
        <div className="gradient-circle circle-1" />
        <div className="gradient-circle circle-2" />
        <div className="gradient-circle circle-3" />
      </div>

      <main className="app-container">
        <HeroSection />

        <PlannerCard
          userInput={userInput}
          onInputChange={setUserInput}
          onSubmit={handleSubmit}
          isLoading={isLoading}
          apiStatus={apiStatus}
          threadId={threadId}
          onResetThread={handleResetThread}
        />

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
        />
      </main>

      <footer>
        Built with React, FastAPI, LangGraph, Groq, PostgreSQL, Tavily and
        AviationStack
      </footer>
    </>
  );
}
