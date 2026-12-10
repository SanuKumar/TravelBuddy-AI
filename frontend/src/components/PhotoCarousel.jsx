import { useEffect, useMemo, useState } from "react";
import {
  Camera,
  ChevronLeft,
  ChevronRight,
  Maximize2,
  X,
} from "lucide-react";

function normalizePhotos(photos) {
  if (!Array.isArray(photos)) return [];
  const seen = new Set();
  const list = [];
  for (const item of photos) {
    const url = typeof item === "string" ? item.trim() : (item?.url || "").trim();
    const caption =
      typeof item === "string" ? "" : (item?.caption || "").trim();
    if (!url || seen.has(url)) continue;
    seen.add(url);
    list.push({ url, caption });
  }
  return list;
}

export default function PhotoCarousel({
  photos,
  title = "Trip Photo Highlights",
  compact = false,
}) {
  const [failedUrls, setFailedUrls] = useState({});
  const [activeIndex, setActiveIndex] = useState(0);
  const [lightboxOpen, setLightboxOpen] = useState(false);

  const normalized = useMemo(() => normalizePhotos(photos), [photos]);
  const validPhotos = useMemo(
    () => normalized.filter((p) => !failedUrls[p.url]),
    [normalized, failedUrls]
  );

  useEffect(() => {
    setActiveIndex(0);
  }, [photos]);

  const safeIndex =
    validPhotos.length > 0 ? Math.min(activeIndex, validPhotos.length - 1) : 0;

  const goPrev = () => {
    setActiveIndex((prev) =>
      prev <= 0 ? validPhotos.length - 1 : prev - 1
    );
  };

  const goNext = () => {
    setActiveIndex((prev) =>
      prev >= validPhotos.length - 1 ? 0 : prev + 1
    );
  };

  useEffect(() => {
    if (!lightboxOpen || validPhotos.length === 0) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        setLightboxOpen(false);
      } else if (event.key === "ArrowLeft") {
        goPrev();
      } else if (event.key === "ArrowRight") {
        goNext();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  if (validPhotos.length === 0) {
    return null;
  }

  const current = validPhotos[safeIndex];

  const handleImageError = (url) => {
    setFailedUrls((prev) => ({ ...prev, [url]: true }));
  };

  return (
    <>
      <section
        className={`carousel-card ${compact ? "carousel-compact" : ""}`}
        aria-label={title}
      >
        <div className="carousel-header">
          <div className="carousel-title-group">
            <Camera size={16} className="carousel-icon" aria-hidden="true" />
            <h3>{title}</h3>
          </div>
          <span className="carousel-counter">
            {safeIndex + 1} / {validPhotos.length}
          </span>
        </div>

        <div className="carousel-stage">
          <img
            src={current.url}
            alt={current.caption || `${title} photo ${safeIndex + 1}`}
            className="carousel-main-img"
            loading="lazy"
            referrerPolicy="no-referrer"
            onError={() => handleImageError(current.url)}
            onClick={() => setLightboxOpen(true)}
          />

          <button
            type="button"
            className="carousel-expand-btn"
            onClick={() => setLightboxOpen(true)}
            aria-label="Open photo fullscreen"
            title="View fullscreen"
          >
            <Maximize2 size={15} aria-hidden="true" />
          </button>

          {validPhotos.length > 1 && (
            <>
              <button
                type="button"
                className="carousel-nav-btn carousel-prev"
                onClick={goPrev}
                aria-label="Previous photo"
              >
                <ChevronLeft size={20} aria-hidden="true" />
              </button>
              <button
                type="button"
                className="carousel-nav-btn carousel-next"
                onClick={goNext}
                aria-label="Next photo"
              >
                <ChevronRight size={20} aria-hidden="true" />
              </button>
            </>
          )}

          {current.caption && (
            <div className="carousel-caption">{current.caption}</div>
          )}
        </div>

        {validPhotos.length > 1 && (
          <div className="carousel-thumbs" role="list">
            {validPhotos.map((photo, idx) => (
              <button
                key={photo.url}
                type="button"
                className={`carousel-thumb-btn ${
                  idx === safeIndex ? "active" : ""
                }`}
                onClick={() => setActiveIndex(idx)}
                aria-label={`View photo ${idx + 1}`}
              >
                <img
                  src={photo.url}
                  alt=""
                  loading="lazy"
                  referrerPolicy="no-referrer"
                  onError={() => handleImageError(photo.url)}
                />
              </button>
            ))}
          </div>
        )}
      </section>

      {lightboxOpen && (
        <div
          className="lightbox-backdrop"
          onClick={() => setLightboxOpen(false)}
          role="dialog"
          aria-modal="true"
          aria-label="Fullscreen photo viewer"
        >
          <div
            className="lightbox-content"
            onClick={(event) => event.stopPropagation()}
          >
            <button
              type="button"
              className="lightbox-close-btn"
              onClick={() => setLightboxOpen(false)}
              aria-label="Close photo viewer"
            >
              <X size={20} />
            </button>

            <img
              src={current.url}
              alt={current.caption || title}
              className="lightbox-img"
              referrerPolicy="no-referrer"
            />

            {validPhotos.length > 1 && (
              <>
                <button
                  type="button"
                  className="carousel-nav-btn carousel-prev"
                  onClick={goPrev}
                  aria-label="Previous photo"
                >
                  <ChevronLeft size={22} />
                </button>
                <button
                  type="button"
                  className="carousel-nav-btn carousel-next"
                  onClick={goNext}
                  aria-label="Next photo"
                >
                  <ChevronRight size={22} />
                </button>
              </>
            )}

            <div className="lightbox-footer">
              <span>{current.caption || title}</span>
              <span>
                {safeIndex + 1} / {validPhotos.length}
              </span>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
