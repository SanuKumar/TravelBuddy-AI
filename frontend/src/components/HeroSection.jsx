import { Plane } from "lucide-react";

export default function HeroSection() {
  return (
    <section className="hero-section">
      <div className="badge">
        <Plane size={16} aria-hidden="true" />
        <span>TravelBuddy AI — A Multi-Agent Travel Planner with LangGraph</span>
      </div>

      <h1>Plan Your Perfect Trip with AI</h1>

      <p>
        Search flights, discover hotels, and generate a complete travel
        itinerary using a multi-agent LangGraph system.
      </p>
    </section>
  );
}
