import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowLeft,
  ArrowRight,
  ExternalLink,
  Globe,
  Hotel,
  Loader2,
  Search,
  Sparkles,
  Star,
} from "lucide-react";
import { searchHotels } from "../api.js";

const QUICK_DESTINATIONS = [
  "Tokyo",
  "Dubai",
  "Bangkok",
  "Paris",
  "Singapore",
  "London",
];

const PRICE_TIERS = ["All", "Budget", "Mid-Range", "Luxury", "Flexible"];

export default function HotelsPage({
  hotels,
  onHotelsUpdate,
  activeTripTitle,
  activeThreadId,
  onNotify,
}) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [selectedTier, setSelectedTier] = useState("All");
  const [isSearching, setIsSearching] = useState(false);
  const [searchError, setSearchError] = useState("");
  const [lastSearchedLabel, setLastSearchedLabel] = useState("");

  const filteredHotels = useMemo(() => {
    if (selectedTier === "All") return hotels;
    return hotels.filter(
      (h) => (h.price_tier || "Flexible").toLowerCase() === selectedTier.toLowerCase()
    );
  }, [hotels, selectedTier]);

  const runSearch = async (destinationQuery) => {
    const cleaned = destinationQuery.trim();
    if (!cleaned) return;

    setSearchError("");
    setIsSearching(true);
    setSelectedTier("All");
    try {
      const results = await searchHotels(cleaned, 8);
      onHotelsUpdate(results);
      setLastSearchedLabel(cleaned);
      if (results.length === 0) {
        setSearchError(`No hotels found for "${cleaned}". Try another city.`);
      } else {
        onNotify?.(`Found ${results.length} hotel picks for ${cleaned}`);
      }
    } catch (err) {
      setSearchError(err.message || "Could not search hotels.");
    } finally {
      setIsSearching(false);
    }
  };

  return (
    <main className="app-container">
      <div className="page-breadcrumb-row">
        <Link to="/" className="back-link">
          <ArrowLeft size={15} aria-hidden="true" />
          <span>Back to Trip Planner</span>
        </Link>

        {activeThreadId && (
          <Link to={`/trips/${activeThreadId}`} className="trip-context-pill">
            <Sparkles size={13} aria-hidden="true" />
            <span>Active Trip: {activeTripTitle || activeThreadId}</span>
          </Link>
        )}
      </div>

      <section className="hotels-hero-card">
        <div className="hotels-hero-top">
          <div>
            <div className="badge badge-compact">
              <Hotel size={15} aria-hidden="true" />
              <span>Hotel Explorer</span>
            </div>
            <h1>Explore & Compare Hotels</h1>
            <p>
              Inspect hotels discovered by the multi-agent planner or search any
              destination directly via Tavily.
            </p>
          </div>
        </div>

        <form
          className="hotel-search-bar"
          onSubmit={(e) => {
            e.preventDefault();
            runSearch(query);
          }}
        >
          <div className="hotel-search-input-wrap">
            <Search size={17} aria-hidden="true" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search hotels by city or neighborhood (e.g., Shinjuku Tokyo, Downtown Dubai)..."
              aria-label="Search hotels"
              disabled={isSearching}
            />
          </div>
          <button
            type="submit"
            className="hotel-search-btn"
            disabled={isSearching || !query.trim()}
          >
            {isSearching ? (
              <>
                <Loader2 size={16} className="spin-icon" aria-hidden="true" />
                <span>Searching...</span>
              </>
            ) : (
              <span>Search Hotels</span>
            )}
          </button>
        </form>

        <div className="hotel-quick-row">
          <div className="quick-prompts">
            <span className="prompts-label">Popular cities:</span>
            {QUICK_DESTINATIONS.map((city) => (
              <button
                key={city}
                type="button"
                disabled={isSearching}
                onClick={() => {
                  setQuery(city);
                  runSearch(city);
                }}
              >
                {city}
              </button>
            ))}
          </div>
        </div>
      </section>

      {searchError && (
        <section className="error-box" role="alert">
          <span>{searchError}</span>
        </section>
      )}

      {hotels.length > 0 ? (
        <section className="hotels-results-section">
          <div className="hotels-toolbar">
            <div>
              <h2>
                {lastSearchedLabel
                  ? `Hotel Picks for "${lastSearchedLabel}"`
                  : "Hotels From Your Trip"}
              </h2>
              <p className="hotels-count-sub">
                Showing {filteredHotels.length} of {hotels.length} researched options
              </p>
            </div>

            <div className="tier-filter-pills" role="group" aria-label="Filter by price tier">
              {PRICE_TIERS.map((tier) => (
                <button
                  key={tier}
                  type="button"
                  className={`tier-pill ${selectedTier === tier ? "active" : ""}`}
                  onClick={() => setSelectedTier(tier)}
                >
                  {tier}
                </button>
              ))}
            </div>
          </div>

          {filteredHotels.length === 0 ? (
            <div className="hotels-empty-card">
              <p>No hotels match the &ldquo;{selectedTier}&rdquo; price tier filter.</p>
              <button
                type="button"
                className="reset-thread-btn"
                onClick={() => setSelectedTier("All")}
              >
                Show All Hotels
              </button>
            </div>
          ) : (
            <div className="hotels-grid">
              {filteredHotels.map((hotel) => (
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
                    <span className={`price-tier-badge tier-${(hotel.price_tier || "flexible").toLowerCase().replace(/\s+/g, "-")}`}>
                      {hotel.price_tier || "Flexible"}
                    </span>
                    <span className="match-score-pill">
                      <Star size={12} aria-hidden="true" />
                      <span>{hotel.match_score || 86}% match</span>
                    </span>
                  </div>

                  <h3 className="hotel-card-title">{hotel.name}</h3>

                  <div className="hotel-domain-row">
                    <Globe size={13} aria-hidden="true" />
                    <span>{hotel.source_domain || "travel-guide"}</span>
                  </div>

                  <p className="hotel-card-summary">{hotel.summary}</p>

                  {Array.isArray(hotel.amenities) && hotel.amenities.length > 0 && (
                    <div className="hotel-amenities">
                      {hotel.amenities.slice(0, 4).map((amenity) => (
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
          )}
        </section>
      ) : (
        <section className="hotels-empty-card">
          <Hotel size={36} className="empty-icon" aria-hidden="true" />
          <h3>No hotels loaded yet</h3>
          <p>
            Search any destination above (or click a popular city pill) to
            explore hotels, or generate a trip in the Planner to see its matched
            stays here.
          </p>
        </section>
      )}
    </main>
  );
}
