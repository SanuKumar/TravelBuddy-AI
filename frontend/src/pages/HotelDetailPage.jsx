import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  Globe,
  Hotel,
  MapPin,
  Sparkles,
  Star,
} from "lucide-react";
import { fetchTripHotels } from "../api.js";
import PhotoCarousel from "../components/PhotoCarousel.jsx";

export default function HotelDetailPage({
  hotels,
  onHotelsUpdate,
  activeThreadId,
  hasActiveTrip,
  onPlanWithHotel,
}) {
  const { hotelId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();

  const stateHotel = location.state?.hotel || null;
  const matchedFromProps = hotels.find((h) => h.id === hotelId) || null;
  const [hotel, setHotel] = useState(stateHotel || matchedFromProps);
  const [isLoading, setIsLoading] = useState(!stateHotel && !matchedFromProps);

  useEffect(() => {
    if (stateHotel) {
      setHotel(stateHotel);
      setIsLoading(false);
      return;
    }
    const found = hotels.find((h) => h.id === hotelId);
    if (found) {
      setHotel(found);
      setIsLoading(false);
      return;
    }

    let cancelled = false;
    async function recoverFromActiveTrip() {
      if (!activeThreadId) {
        setIsLoading(false);
        return;
      }
      try {
        const tripHotels = await fetchTripHotels(activeThreadId);
        if (!cancelled) {
          if (tripHotels.length > 0) {
            onHotelsUpdate(tripHotels);
          }
          const recovered = tripHotels.find((h) => h.id === hotelId) || null;
          setHotel(recovered);
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    }

    recoverFromActiveTrip();
    return () => {
      cancelled = true;
    };
  }, [hotelId, stateHotel, hotels, activeThreadId, onHotelsUpdate]);

  const relatedHotels = hotels
    .filter((h) => h.id !== hotel?.id)
    .slice(0, 3);

  if (isLoading) {
    return (
      <main className="app-container">
        <section className="skeleton-card" aria-hidden="true">
          <div className="skeleton-line skeleton-title" />
          <div className="skeleton-line skeleton-sub" />
          <div className="skeleton-block" />
        </section>
      </main>
    );
  }

  if (!hotel) {
    return (
      <main className="app-container">
        <div className="page-breadcrumb-row">
          <Link to="/hotels" className="back-link">
            <ArrowLeft size={15} aria-hidden="true" />
            <span>Back to Hotel Explorer</span>
          </Link>
        </div>

        <section className="hotels-empty-card">
          <Hotel size={36} className="empty-icon" aria-hidden="true" />
          <h3>Hotel details not found</h3>
          <p>
            This hotel may be from an older session. Search again in the Hotel
            Explorer or open one of your saved trips.
          </p>
          <Link to="/hotels" className="hotel-detail-btn">
            <span>Browse Hotels</span>
            <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </section>
      </main>
    );
  }

  const score = hotel.match_score || 86;
  const hotelGallery =
    Array.isArray(hotel.images) && hotel.images.length > 0
      ? hotel.images
      : hotel.image_url
        ? [{ url: hotel.image_url, caption: hotel.name }]
        : [];

  return (
    <main className="app-container">
      <div className="page-breadcrumb-row">
        <Link to="/hotels" className="back-link">
          <ArrowLeft size={15} aria-hidden="true" />
          <span>All Hotels</span>
        </Link>
        <Link to="/" className="back-link">
          <span>Trip Planner</span>
        </Link>
      </div>

      <article className="hotel-detail-card">
        <div className="hotel-detail-header">
          <div className="hotel-detail-badges">
            <span
              className={`price-tier-badge tier-${(hotel.price_tier || "flexible")
                .toLowerCase()
                .replace(/\s+/g, "-")}`}
            >
              {hotel.price_tier || "Flexible"}
            </span>
            <span className="match-score-pill">
              <Star size={13} aria-hidden="true" />
              <span>{score}% Relevance Match</span>
            </span>
            <span className="hotel-domain-pill">
              <Globe size={13} aria-hidden="true" />
              <span>{hotel.source_domain || "travel-guide"}</span>
            </span>
          </div>

          <h1>{hotel.name}</h1>

          {hotel.query && (
            <p className="hotel-detail-query">
              <MapPin size={15} aria-hidden="true" />
              <span>Researched for: {hotel.query}</span>
            </p>
          )}
        </div>

        <PhotoCarousel
          photos={hotelGallery}
          title="Hotel & Area Photo Gallery"
          compact
        />

        <div className="hotel-detail-grid">
          <div className="hotel-detail-main">
            <div className="detail-section-block">
              <h2>Overview & Highlights</h2>
              <p className="hotel-detail-description">
                {hotel.details || hotel.summary}
              </p>
            </div>

            {Array.isArray(hotel.amenities) && hotel.amenities.length > 0 && (
              <div className="detail-section-block">
                <h2>Detected Amenities & Features</h2>
                <div className="detail-amenities-grid">
                  {hotel.amenities.map((amenity) => (
                    <div key={amenity} className="detail-amenity-item">
                      <CheckCircle2 size={15} aria-hidden="true" />
                      <span>{amenity}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          <aside className="hotel-detail-sidebar">
            <div className="detail-action-panel">
              <h3>Use This Hotel</h3>
              <p>
                Jump straight into the LangGraph planner with this stay
                pre-selected.
              </p>

              <div className="score-meter-box">
                <div className="score-meter-top">
                  <span>AI Match Score</span>
                  <strong>{score}%</strong>
                </div>
                <div className="budget-bar-track">
                  <div
                    className="budget-bar-fill"
                    style={{ width: `${score}%`, backgroundColor: "#3b82f6" }}
                  />
                </div>
              </div>

              <button
                type="button"
                className="detail-primary-cta"
                onClick={() => {
                  onPlanWithHotel(hotel, false);
                  navigate("/");
                }}
              >
                <Sparkles size={15} aria-hidden="true" />
                <span>Plan New Trip With This Hotel</span>
              </button>

              {hasActiveTrip && (
                <button
                  type="button"
                  className="detail-secondary-cta"
                  onClick={() => {
                    onPlanWithHotel(hotel, true);
                    navigate("/");
                  }}
                >
                  <Hotel size={15} aria-hidden="true" />
                  <span>Swap Into Current Trip</span>
                </button>
              )}

              {hotel.url && (
                <a
                  href={hotel.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="detail-external-cta"
                >
                  <ExternalLink size={15} aria-hidden="true" />
                  <span>Open Original Source</span>
                </a>
              )}
            </div>
          </aside>
        </div>
      </article>

      {relatedHotels.length > 0 && (
        <section className="related-hotels-section">
          <h2>Other Researched Stays</h2>
          <div className="hotels-grid">
            {relatedHotels.map((item) => (
              <article key={item.id} className="hotel-card">
                <div className="hotel-card-top">
                  <span
                    className={`price-tier-badge tier-${(
                      item.price_tier || "flexible"
                    )
                      .toLowerCase()
                      .replace(/\s+/g, "-")}`}
                  >
                    {item.price_tier || "Flexible"}
                  </span>
                  <span className="match-score-pill">
                    <Star size={12} aria-hidden="true" />
                    <span>{item.match_score || 85}%</span>
                  </span>
                </div>
                <h3 className="hotel-card-title">{item.name}</h3>
                <p className="hotel-card-summary">{item.summary}</p>
                <div className="hotel-card-actions">
                  <button
                    type="button"
                    className="hotel-detail-btn"
                    onClick={() =>
                      navigate(`/hotels/${encodeURIComponent(item.id)}`, {
                        state: { hotel: item },
                      })
                    }
                  >
                    <span>View Details</span>
                    <ArrowRight size={14} aria-hidden="true" />
                  </button>
                </div>
              </article>
            ))}
          </div>
        </section>
      )}
    </main>
  );
}
