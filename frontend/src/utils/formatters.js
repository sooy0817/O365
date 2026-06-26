export function formatDateTime(value) {
  if (!value) return "-";

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;

  const yyyy = date.getFullYear();
  const mm = String(date.getMonth() + 1).padStart(2, "0");
  const dd = String(date.getDate()).padStart(2, "0");
  const hh = String(date.getHours()).padStart(2, "0");
  const min = String(date.getMinutes()).padStart(2, "0");

  return `${yyyy}-${mm}-${dd} ${hh}:${min}`;
}

function formatKstDateOnly(date) {
  const formatter = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  const parts = formatter.formatToParts(date);
  const year = parts.find((part) => part.type === "year")?.value;
  const month = parts.find((part) => part.type === "month")?.value;
  const day = parts.find((part) => part.type === "day")?.value;

  if (!year || !month || !day) return null;
  return `${year}-${month}-${day}`;
}

function formatExcelSerialDate(value) {
  const serial = Number(value);
  if (!Number.isFinite(serial) || serial === 0) return null;

  const base = Date.UTC(1899, 11, 30);
  const date = new Date(base + serial * 24 * 60 * 60 * 1000);
  if (Number.isNaN(date.getTime())) return null;

  const yyyy = date.getUTCFullYear();
  const mm = String(date.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(date.getUTCDate()).padStart(2, "0");
  return `${yyyy}-${mm}-${dd}`;
}

function isListDateField(key) {
  const normalized = String(key ?? "").trim().toLowerCase();
  return (
    normalized === "created" ||
    normalized === "modified" ||
    normalized.endsWith("date") ||
    normalized.endsWith("datetime") ||
    normalized.includes("날짜") ||
    normalized.includes("일자") ||
    normalized.includes("예정일") ||
    normalized.includes("수금일") ||
    normalized.includes("마감일") ||
    normalized.includes("제출일") ||
    normalized.includes("계약일") ||
    normalized.includes("착수일") ||
    normalized.includes("종료일") ||
    normalized.includes("발행일") ||
    normalized.includes("기한")
  );
}

function formatListDate(value) {
  if (value === null || value === undefined || value === "") return "";

  if (typeof value === "number") {
    return formatExcelSerialDate(value) || String(value);
  }

  if (typeof value === "string") {
    const trimmed = value.trim();
    if (!trimmed) return "";

    if (/^\d+(\.\d+)?$/.test(trimmed)) {
      return formatExcelSerialDate(trimmed) || trimmed;
    }

    const isoDateMatch = trimmed.match(/^(\d{4}-\d{2}-\d{2})/);
    if (isoDateMatch) {
      return isoDateMatch[1];
    }

    const date = new Date(trimmed);
    if (!Number.isNaN(date.getTime())) {
      return formatKstDateOnly(date) || trimmed;
    }

    return trimmed;
  }

  const date = new Date(value);
  if (!Number.isNaN(date.getTime())) {
    return formatKstDateOnly(date) || String(value);
  }

  return String(value);
}

export function formatTimeRange(start, end) {
  return `${formatDateTime(start)} ~ ${formatDateTime(end)}`;
}

export function formatPeople(attendees = []) {
  if (!Array.isArray(attendees) || attendees.length === 0) return "";

  return attendees
    .map((attendee) => attendee.name || attendee.email || attendee.address)
    .filter(Boolean)
    .join(", ");
}

export function formatListValue(key, value) {
  if (value === null || value === undefined || value === "") return "";

  if (isListDateField(key)) {
    return formatListDate(value);
  }

  if (key === "Attachments") {
    return value ? "있음" : "없음";
  }

  if (typeof value === "boolean") {
    return value ? "예" : "아니오";
  }

  if (typeof value === "object") {
    return JSON.stringify(value);
  }

  return String(value);
}

