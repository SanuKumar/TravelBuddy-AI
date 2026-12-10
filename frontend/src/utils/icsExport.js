function formatIcsDate(date) {
  const y = date.getUTCFullYear();
  const m = String(date.getUTCMonth() + 1).padStart(2, "0");
  const d = String(date.getUTCDate()).padStart(2, "0");
  return `${y}${m}${d}`;
}

function escapeIcsText(text) {
  return String(text || "")
    .replace(/\\/g, "\\\\")
    .replace(/\r?\n/g, "\\n")
    .replace(/,/g, "\\,")
    .replace(/;/g, "\\;");
}

function parseDaysFromMarkdown(markdown) {
  const dayRegex = /(?:^|\n)(?:#{1,4}\s*|\*{2})?Day\s+(\d+)\s*[:\-–—]?\s*([^\n*]*)/gi;
  const matches = [...markdown.matchAll(dayRegex)];

  if (matches.length === 0) {
    return [
      {
        day: 1,
        title: "AI Travel Plan",
        details: markdown.slice(0, 1200).trim(),
      },
    ];
  }

  return matches.map((match, idx) => {
    const start = match.index + match[0].length;
    const end = idx + 1 < matches.length ? matches[idx + 1].index : markdown.length;
    const rawBody = markdown.slice(start, end).trim();
    const cleanedBody = rawBody
      .replace(/[#*_`]/g, "")
      .replace(/\n{3,}/g, "\n\n")
      .slice(0, 1500);

    const dayNum = Number(match[1]) || idx + 1;
    const suffix = (match[2] || "").replace(/\*+$/g, "").trim();

    return {
      day: dayNum,
      title: suffix ? `Day ${dayNum}: ${suffix}` : `Trip Day ${dayNum}`,
      details: cleanedBody || `Planned activities for Day ${dayNum}.`,
    };
  });
}

export function downloadItineraryIcs({ markdown, tripTitle = "TravelBuddy Trip" }) {
  const days = parseDaysFromMarkdown(markdown || "");
  const nowStamp =
    new Date().toISOString().replace(/[-:]/g, "").split(".")[0] + "Z";

  // Start calendar events 7 days from today so user can move them easily
  const baseDate = new Date();
  baseDate.setUTCDate(baseDate.getUTCDate() + 7);

  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//TravelBuddy AI//LangGraph Itinerary//EN",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH",
  ];

  days.forEach((entry, index) => {
    const startDate = new Date(baseDate.getTime());
    startDate.setUTCDate(baseDate.getUTCDate() + index);
    const endDate = new Date(startDate.getTime());
    endDate.setUTCDate(startDate.getUTCDate() + 1);

    lines.push(
      "BEGIN:VEVENT",
      `UID:travelbuddy-${Date.now()}-${index}@travelbuddy.ai`,
      `DTSTAMP:${nowStamp}`,
      `DTSTART;VALUE=DATE:${formatIcsDate(startDate)}`,
      `DTEND;VALUE=DATE:${formatIcsDate(endDate)}`,
      `SUMMARY:${escapeIcsText(`${tripTitle} — ${entry.title}`)}`,
      `DESCRIPTION:${escapeIcsText(entry.details)}`,
      "END:VEVENT"
    );
  });

  lines.push("END:VCALENDAR");

  const blob = new Blob([lines.join("\r\n")], {
    type: "text/calendar;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "travelbuddy-itinerary.ics";
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
