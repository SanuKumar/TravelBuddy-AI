import { useEffect, useState } from "react";
import {
  CheckCircle2,
  Circle,
  GitBranch,
  Hotel,
  Loader2,
  Map,
  Plane,
  SkipForward,
  Sparkles,
  Zap,
} from "lucide-react";

const INTENT_LABELS = {
  full_plan: "Full Plan (Parallel Fan-Out)",
  refine_itinerary: "Multi-Turn Itinerary Refinement",
  update_hotels: "Targeted Hotel Update",
  update_flights: "Targeted Flight Update",
};

const NODE_META = {
  router_agent: { title: "Intent Router", icon: GitBranch },
  flight_agent: { title: "Flight Agent", icon: Plane },
  hotel_agent: { title: "Hotel Agent", icon: Hotel },
  itinerary_agent: { title: "Itinerary Agent", icon: Map },
  final_agent: { title: "Final Synthesizer", icon: Sparkles },
};

function getNodeStatus(nodeId, pipeline) {
  if (pipeline.completedNodes.includes(nodeId)) {
    return "completed";
  }
  if (pipeline.activeNodes.includes(nodeId)) {
    return "running";
  }
  if (
    pipeline.plannedNodes.length > 0 &&
    !pipeline.plannedNodes.includes(nodeId)
  ) {
    return "skipped";
  }
  return "pending";
}

function StepNode({ nodeId, pipeline }) {
  const meta = NODE_META[nodeId];
  const Icon = meta.icon;
  const status = getNodeStatus(nodeId, pipeline);
  const duration = pipeline.timings[nodeId];

  return (
    <div className={`timeline-node node-${status}`}>
      <div className="timeline-node-left">
        <span className="node-icon-wrap" aria-hidden="true">
          {status === "running" ? (
            <Loader2 size={16} className="spin-icon" />
          ) : status === "completed" ? (
            <CheckCircle2 size={16} />
          ) : status === "skipped" ? (
            <SkipForward size={15} />
          ) : (
            <Circle size={15} />
          )}
        </span>
        <div className="node-text">
          <span className="node-title">
            <Icon size={14} aria-hidden="true" />
            <span>{meta.title}</span>
          </span>
          <span className="node-subtitle">
            {status === "running" && "Executing..."}
            {status === "completed" &&
              (typeof duration === "number" ? `Done in ${duration.toFixed(2)}s` : "Done")}
            {status === "skipped" && "Reused from thread"}
            {status === "pending" && "Waiting"}
          </span>
        </div>
      </div>
    </div>
  );
}

export default function AgentTimeline({ pipeline }) {
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  useEffect(() => {
    if (!pipeline?.isRunning || !pipeline.startedAt) {
      return undefined;
    }

    setElapsedSeconds((Date.now() - pipeline.startedAt) / 1000);
    const interval = setInterval(() => {
      setElapsedSeconds((Date.now() - pipeline.startedAt) / 1000);
    }, 100);

    return () => clearInterval(interval);
  }, [pipeline?.isRunning, pipeline?.startedAt]);

  if (!pipeline || (!pipeline.isRunning && pipeline.completedNodes.length === 0)) {
    return null;
  }

  const isParallel =
    pipeline.plannedNodes.includes("flight_agent") &&
    pipeline.plannedNodes.includes("hotel_agent");

  const displayElapsed = pipeline.isRunning
    ? `${elapsedSeconds.toFixed(1)}s`
    : typeof pipeline.totalDuration === "number"
      ? `${pipeline.totalDuration.toFixed(2)}s`
      : null;

  return (
    <section className="timeline-card" aria-live="polite">
      <div className="timeline-header">
        <div className="timeline-title-group">
          <Zap size={16} className="timeline-accent-icon" aria-hidden="true" />
          <h3>Live LangGraph Execution</h3>
          {pipeline.intent && (
            <span className="intent-badge">
              {INTENT_LABELS[pipeline.intent] || pipeline.intent}
            </span>
          )}
        </div>

        <div className="timeline-meta">
          {displayElapsed && (
            <span className="elapsed-pill">
              {pipeline.isRunning ? `Elapsed: ${displayElapsed}` : `Total: ${displayElapsed}`}
            </span>
          )}
        </div>
      </div>

      <div className="timeline-grid">
        <StepNode nodeId="router_agent" pipeline={pipeline} />

        <div className={`parallel-branch-box ${isParallel ? "is-parallel" : ""}`}>
          <div className="parallel-label">
            {isParallel ? "Parallel Fan-Out" : "Conditional Research"}
          </div>
          <div className="parallel-nodes">
            <StepNode nodeId="flight_agent" pipeline={pipeline} />
            <StepNode nodeId="hotel_agent" pipeline={pipeline} />
          </div>
        </div>

        <StepNode nodeId="itinerary_agent" pipeline={pipeline} />
        <StepNode nodeId="final_agent" pipeline={pipeline} />
      </div>
    </section>
  );
}
