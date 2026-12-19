// Human-readable labels for raw stored values, plus the one friendly
// AI-failure message users may ever see (never raw provider errors).

const SOURCE_LABELS = {
  csv_import: "CSV import",
  smart_import: "Smart import",
  manual: "Added manually",
  crm: "CRM",
  website: "Website",
  public_webhook: "Website form",
  whatsapp: "WhatsApp",
  referral: "Referral",
  walk_in: "Walk-in",
  walkin: "Walk-in",
  google_ads: "Google Ads",
  meta_ads: "Meta Ads",
  facebook: "Facebook",
  instagram: "Instagram",
};

export function sourceLabel(source) {
  if (!source) return "—";
  const key = String(source).trim().toLowerCase().replace(/[\s-]+/g, "_");
  if (SOURCE_LABELS[key]) return SOURCE_LABELS[key];
  // Unknown values (e.g. whatever an imported sheet contained): turn
  // "some_raw_value" into "Some raw value" instead of showing the enum.
  const words = key.replace(/_/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "—";
}

export const AI_UNAVAILABLE_MESSAGE =
  "AI is temporarily unavailable. Please try again in a few minutes. " +
  "If it keeps happening, contact support.";

// For AI calls only: always the friendly message, whatever the server
// or provider said. Defence in depth behind the backend's own masking.
export function friendlyAiError() {
  return AI_UNAVAILABLE_MESSAGE;
}
