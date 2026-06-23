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

  if (key === "Created" || key === "Modified") {
    return formatDateTime(value);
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

