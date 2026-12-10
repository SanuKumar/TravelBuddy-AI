import { PiggyBank, TrendingDown, TrendingUp } from "lucide-react";

const CATEGORY_COLORS = [
  "#3b82f6",
  "#8b5cf6",
  "#14b8a6",
  "#f59e0b",
  "#ec4899",
  "#22c55e",
];

function formatMoney(amount, currency) {
  const num = Number(amount || 0);
  const formatted = num.toLocaleString(undefined, {
    maximumFractionDigits: 0,
  });
  return `${currency || "USD"} ${formatted}`;
}

export default function BudgetBreakdown({ budget }) {
  if (!budget || !Array.isArray(budget.items) || budget.items.length === 0) {
    return null;
  }

  const currency = budget.currency || "USD";
  const items = budget.items.filter((item) => Number(item.amount) > 0);
  if (items.length === 0) {
    return null;
  }

  const computedTotal = items.reduce((sum, item) => sum + Number(item.amount), 0);
  const totalEstimated = Number(budget.total_estimated) || computedTotal;
  const targetBudget =
    typeof budget.target_budget === "number" && budget.target_budget > 0
      ? budget.target_budget
      : null;

  const isUnderBudget = targetBudget !== null && totalEstimated <= targetBudget;
  const delta = targetBudget !== null ? Math.abs(targetBudget - totalEstimated) : 0;

  // Build SVG donut chart segments
  const radius = 56;
  const circumference = 2 * Math.PI * radius;
  let cumulativeFraction = 0;

  const segments = items.map((item, idx) => {
    const fraction = computedTotal > 0 ? Number(item.amount) / computedTotal : 0;
    const dashLength = fraction * circumference;
    const dashOffset = -cumulativeFraction * circumference;
    cumulativeFraction += fraction;

    return {
      ...item,
      color: CATEGORY_COLORS[idx % CATEGORY_COLORS.length],
      percent: Math.round(fraction * 100),
      dashArray: `${dashLength} ${circumference - dashLength}`,
      dashOffset,
    };
  });

  return (
    <div className="budget-card">
      <div className="budget-header">
        <div className="budget-title-group">
          <PiggyBank size={18} className="budget-icon" aria-hidden="true" />
          <h3>Estimated Budget Breakdown</h3>
        </div>

        {targetBudget !== null && (
          <div
            className={`budget-status-pill ${
              isUnderBudget ? "budget-under" : "budget-over"
            }`}
          >
            {isUnderBudget ? (
              <>
                <TrendingDown size={14} aria-hidden="true" />
                <span>
                  Under budget by {formatMoney(delta, currency)} (Target:{" "}
                  {formatMoney(targetBudget, currency)})
                </span>
              </>
            ) : (
              <>
                <TrendingUp size={14} aria-hidden="true" />
                <span>
                  Over target by {formatMoney(delta, currency)} (Target:{" "}
                  {formatMoney(targetBudget, currency)})
                </span>
              </>
            )}
          </div>
        )}
      </div>

      <div className="budget-body">
        <div className="budget-donut-wrap">
          <svg viewBox="0 0 148 148" className="budget-donut" role="img" aria-label="Budget breakdown donut chart">
            <circle
              cx="74"
              cy="74"
              r={radius}
              fill="none"
              stroke="rgba(148, 163, 184, 0.16)"
              strokeWidth="16"
            />
            {segments.map((seg) => (
              <circle
                key={seg.category}
                cx="74"
                cy="74"
                r={radius}
                fill="none"
                stroke={seg.color}
                strokeWidth="16"
                strokeDasharray={seg.dashArray}
                strokeDashoffset={seg.dashOffset}
                transform="rotate(-90 74 74)"
              />
            ))}
          </svg>
          <div className="budget-donut-center">
            <span className="budget-center-label">Total Est.</span>
            <strong className="budget-center-value">
              {formatMoney(totalEstimated, currency)}
            </strong>
          </div>
        </div>

        <div className="budget-bars">
          {segments.map((seg) => (
            <div key={seg.category} className="budget-row">
              <div className="budget-row-top">
                <span className="budget-cat">
                  <span
                    className="budget-swatch"
                    style={{ backgroundColor: seg.color }}
                  />
                  <strong>{seg.category}</strong>
                  {seg.notes && <span className="budget-notes">— {seg.notes}</span>}
                </span>
                <span className="budget-amount">
                  {formatMoney(seg.amount, currency)} ({seg.percent}%)
                </span>
              </div>
              <div className="budget-bar-track">
                <div
                  className="budget-bar-fill"
                  style={{
                    width: `${Math.max(seg.percent, 3)}%`,
                    backgroundColor: seg.color,
                  }}
                />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
