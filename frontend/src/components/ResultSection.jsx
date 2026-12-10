import { useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  ArrowRight,
  CalendarPlus,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  ExternalLink,
  FileText,
  Hotel,
  Map,
  Plane,
  Sparkles,
  Star,
} from "lucide-react";
import BudgetBreakdown from "./BudgetBreakdown.jsx";
import PhotoCarousel from "./PhotoCarousel.jsx";
import { downloadItineraryIcs } from "../utils/icsExport.js";

const TABS = [
  { id: "answer", label: "Full Plan", icon: FileText },
  { id: "flight_results", label: "Flights", icon: Plane },
  { id: "hotel_results", label: "Hotels", icon: Hotel },
  { id: "itinerary", label: "Itinerary", icon: Map },
];

function extractDayCards(markdown) {
  if (!markdown) return [];
  const regex = /(?:^|\n)(?:#{1,4}\s*|\*{2})?Day\s+(\d+)\s*[:\-–—]?\s*([^\n*]*)/gi;
  const matches = [...markdown.matchAll(regex)];
  if (matches.length < 2) return [];

  return matches.map((match, idx) => {
    const start = match.index + match[0].length;
    const end = idx + 1 < matches.length ? matches[idx + 1].index : markdown.length;
    const dayNum = Number(match[1]) || idx + 1;
    const heading = (match[2] || "").replace(/\*+$/g, "").trim();
    const content = markdown.slice(start, end).trim();

    return {
      day: dayNum,
      title: heading || `Schedule & Highlights`,
      content,
    };
  });
}

export default function ResultSection({
  result,
  sectionRef,
  onError,
  onNotify,
  onRefineDay,
}) {
  const navigate = useNavigate();
  const [activeTab, setActiveTab] = useState("answer");
  const [copied, setCopied] = useState(false);
  const [isDownloading, setIsDownloading] = useState(false);
  const [itineraryView, setItineraryView] = useState("cards");
  const [collapsedDays, setCollapsedDays] = useState({});
  const pdfContentRef = useRef(null);
  const resultBoxRef = useRef(null);

  const availableTabs = useMemo(() => {
    if (!result) return [];
    return TABS.filter((tab) => {
      const value = result[tab.id];
      return typeof value === "string" && value.trim().length > 0;
    });
  }, [result]);

  const effectiveTab = availableTabs.some((t) => t.id === activeTab)
    ? activeTab
    : "answer";

  const activeContent = result?.[effectiveTab] || "";

  const dayCards = useMemo(
    () => extractDayCards(result?.itinerary || ""),
    [result?.itinerary]
  );

  if (!result) {
    return null;
  }

  const totalTokens = result?.token_usage?.total_tokens || 0;

  const toggleDay = (dayNum) => {
    setCollapsedDays((prev) => ({
      ...prev,
      [dayNum]: !prev[dayNum],
    }));
  };

  const handleCopy = async () => {
    const text = resultBoxRef.current?.innerText || activeContent;
    if (!text) return;

    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      onNotify?.("Copied travel plan to clipboard");
      setTimeout(() => setCopied(false), 1500);
    } catch {
      onError?.("Could not copy result to clipboard.");
    }
  };

  const handleExportIcs = () => {
    const itinerarySource = result.itinerary || result.answer;
    if (!itinerarySource) {
      onError?.("No itinerary available to export.");
      return;
    }
    try {
      downloadItineraryIcs({
        markdown: itinerarySource,
        tripTitle: result.title || "TravelBuddy AI Trip",
      });
      onNotify?.("Calendar (.ics) file downloaded");
    } catch {
      onError?.("Could not generate calendar file.");
    }
  };

  const handleDownloadPDF = async () => {
    if (!activeContent || !pdfContentRef.current) {
      onError?.("No travel plan available to download.");
      return;
    }

    setIsDownloading(true);
    try {
      const html2pdfModule = await import("html2pdf.js");
      const html2pdf = html2pdfModule.default || html2pdfModule;

      const options = {
        margin: 0.5,
        filename: "ai-travel-plan.pdf",
        image: {
          type: "jpeg",
          quality: 0.98,
        },
        html2canvas: {
          scale: 2,
          useCORS: true,
          backgroundColor: "#ffffff",
        },
        jsPDF: {
          unit: "in",
          format: "a4",
          orientation: "portrait",
        },
        pagebreak: {
          mode: ["avoid-all", "css", "legacy"],
        },
      };

      await html2pdf().set(options).from(pdfContentRef.current).save();
      onNotify?.("PDF downloaded successfully");
    } catch {
      onError?.("Could not download PDF.");
    } finally {
      setIsDownloading(false);
    }
  };

  const showDayCards =
    effectiveTab === "itinerary" &&
    itineraryView === "cards" &&
    dayCards.length > 0;

  const hotelItems = Array.isArray(result?.hotel_items) ? result.hotel_items : [];
  const showHotelCards = effectiveTab === "hotel_results" && hotelItems.length > 0;

  return (
    <section ref={sectionRef} id="resultSection" className="result-section">
      <div className="result-header">
        <div>
          <h2>Your AI Travel Plan</h2>
          <p id="threadInfo">
            Thread ID: <code>{result.thread_id || "-"}</code>
            {typeof result.llm_calls === "number" && (
              <span className="meta-pill">Agent Steps: {result.llm_calls}</span>
            )}
            {typeof result.total_duration_s === "number" && (
              <span className="meta-pill">
                Latency: {result.total_duration_s.toFixed(2)}s
              </span>
            )}
            {totalTokens > 0 && (
              <span className="meta-pill">
                Tokens: {totalTokens.toLocaleString()}
              </span>
            )}
          </p>
        </div>

        <div className="result-actions">
          <button type="button" className="copy-btn" onClick={handleCopy}>
            {copied ? (
              <>
                <Check size={15} aria-hidden="true" />
                <span>Copied!</span>
              </>
            ) : (
              <>
                <Copy size={15} aria-hidden="true" />
                <span>Copy</span>
              </>
            )}
          </button>

          <button
            type="button"
            className="ics-btn"
            onClick={handleExportIcs}
            title="Export day-by-day schedule to Google/Apple Calendar"
          >
            <CalendarPlus size={15} aria-hidden="true" />
            <span>Export .ics</span>
          </button>

          <button
            type="button"
            className="download-btn"
            onClick={handleDownloadPDF}
            disabled={isDownloading}
          >
            <Download size={15} aria-hidden="true" />
            <span>{isDownloading ? "Preparing PDF..." : "Download PDF"}</span>
          </button>
        </div>
      </div>

      <PhotoCarousel
        photos={result.trip_photos}
        title="Destination & Stay Highlights"
      />

      <BudgetBreakdown budget={result.budget_breakdown} />

      {availableTabs.length > 1 && (
        <div className="tabs-toolbar">
          <div
            className="result-tabs"
            role="tablist"
            aria-label="Travel plan sections"
          >
            {availableTabs.map((tab) => {
              const Icon = tab.icon;
              const isActive = tab.id === effectiveTab;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  className={`result-tab ${isActive ? "active" : ""}`}
                  onClick={() => setActiveTab(tab.id)}
                >
                  <Icon size={15} aria-hidden="true" />
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </div>

          {effectiveTab === "itinerary" && dayCards.length > 0 && (
            <div className="view-mode-toggle" role="group" aria-label="Itinerary layout">
              <button
                type="button"
                className={itineraryView === "cards" ? "active" : ""}
                onClick={() => setItineraryView("cards")}
              >
                Day Cards
              </button>
              <button
                type="button"
                className={itineraryView === "document" ? "active" : ""}
                onClick={() => setItineraryView("document")}
              >
                Document
              </button>
            </div>
          )}
        </div>
      )}

      {showHotelCards ? (
        <div className="embedded-hotels-section">
          <div className="embedded-hotels-bar">
            <span className="embedded-hotels-caption">
              Click any hotel to inspect full details, amenities, and quick
              actions.
            </span>
            <Link to="/hotels" className="explore-hotels-link">
              <span>Open Hotel Explorer</span>
              <ArrowRight size={14} aria-hidden="true" />
            </Link>
          </div>
          <div className="hotels-grid">
            {hotelItems.map((hotel) => (
              <article key={hotel.id} className="hotel-card">
                {hotel.image_url && (
                  <div className="hotel-card-thumb">
                    <img
                      src={hotel.image_url}
                      alt={hotel.name}
                      loading="lazy"
                      referrerPolicy="no-referrer"
                      onError={(e) => {
                        e.currentTarget.parentElement.style.display = "none";
                      }}
                    />
                  </div>
                )}
                <div className="hotel-card-top">
                  <span
                    className={`price-tier-badge tier-${(
                      hotel.price_tier || "flexible"
                    )
                      .toLowerCase()
                      .replace(/\s+/g, "-")}`}
                  >
                    {hotel.price_tier || "Flexible"}
                  </span>
                  <span className="match-score-pill">
                    <Star size={12} aria-hidden="true" />
                    <span>{hotel.match_score || 86}% match</span>
                  </span>
                </div>
                <h3 className="hotel-card-title">{hotel.name}</h3>
                <p className="hotel-card-summary">{hotel.summary}</p>
                {Array.isArray(hotel.amenities) && hotel.amenities.length > 0 && (
                  <div className="hotel-amenities">
                    {hotel.amenities.slice(0, 3).map((amenity) => (
                      <span key={amenity} className="amenity-chip">
                        {amenity}
                      </span>
                    ))}
                  </div>
                )}
                <div className="hotel-card-actions">
                  <button
                    type="button"
                    className="hotel-detail-btn"
                    onClick={() =>
                      navigate(`/hotels/${encodeURIComponent(hotel.id)}`, {
                        state: { hotel },
                      })
                    }
                  >
                    <span>View Details</span>
                    <ArrowRight size={14} aria-hidden="true" />
                  </button>
                  {hotel.url && (
                    <a
                      href={hotel.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="hotel-ext-link"
                      title="Open external listing"
                    >
                      <ExternalLink size={15} aria-hidden="true" />
                    </a>
                  )}
                </div>
              </article>
            ))}
          </div>
        </div>
      ) : showDayCards ? (
        <div className="day-cards-list">
          {dayCards.map((card) => {
            const isCollapsed = Boolean(collapsedDays[card.day]);
            return (
              <article key={card.day} className="day-card">
                <div className="day-card-header">
                  <button
                    type="button"
                    className="day-card-toggle"
                    onClick={() => toggleDay(card.day)}
                    aria-expanded={!isCollapsed}
                  >
                    <span className="day-badge">Day {card.day}</span>
                    <span className="day-card-title">{card.title}</span>
                    {isCollapsed ? (
                      <ChevronDown size={16} aria-hidden="true" />
                    ) : (
                      <ChevronUp size={16} aria-hidden="true" />
                    )}
                  </button>

                  {onRefineDay && (
                    <button
                      type="button"
                      className="refine-day-btn"
                      onClick={() => onRefineDay(card.day)}
                    >
                      <Sparkles size={13} aria-hidden="true" />
                      <span>Refine Day {card.day}</span>
                    </button>
                  )}
                </div>

                {!isCollapsed && (
                  <div className="day-card-body result-box">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>
                      {card.content}
                    </ReactMarkdown>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      ) : (
        <div ref={pdfContentRef} id="pdfContent" className="pdf-content">
          <h1 className="pdf-title">AI Travel Plan</h1>
          <div ref={resultBoxRef} id="resultBox" className="result-box">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>
              {activeContent}
            </ReactMarkdown>
          </div>
        </div>
      )}
    </section>
  );
}
