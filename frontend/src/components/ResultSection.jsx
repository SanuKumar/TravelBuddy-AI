import { useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Check, Copy, Download, FileText, Hotel, Map, Plane } from "lucide-react";

const TABS = [
  { id: "answer", label: "Full Plan", icon: FileText },
  { id: "flight_results", label: "Flights", icon: Plane },
  { id: "hotel_results", label: "Hotels", icon: Hotel },
  { id: "itinerary", label: "Itinerary", icon: Map },
];

export default function ResultSection({ result, sectionRef, onError }) {
  const [activeTab, setActiveTab] = useState("answer");
  const [copied, setCopied] = useState(false);
  const [isDownloading, setIsDownloading] = useState(false);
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

  if (!result) {
    return null;
  }

  const handleCopy = async () => {
    const text = resultBoxRef.current?.innerText || activeContent;
    if (!text) return;

    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      onError?.("Could not copy result to clipboard.");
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
    } catch {
      onError?.("Could not download PDF.");
    } finally {
      setIsDownloading(false);
    }
  };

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
            className="download-btn"
            onClick={handleDownloadPDF}
            disabled={isDownloading}
          >
            <Download size={15} aria-hidden="true" />
            <span>{isDownloading ? "Preparing PDF..." : "Download PDF"}</span>
          </button>
        </div>
      </div>

      {availableTabs.length > 1 && (
        <div className="result-tabs" role="tablist" aria-label="Travel plan sections">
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
      )}

      <div ref={pdfContentRef} id="pdfContent" className="pdf-content">
        <h1 className="pdf-title">AI Travel Plan</h1>
        <div ref={resultBoxRef} id="resultBox" className="result-box">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>
            {activeContent}
          </ReactMarkdown>
        </div>
      </div>
    </section>
  );
}
