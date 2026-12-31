import i18n from '../lang/index.js';

// Shared API/media helpers. Runtime contract:
// - same-origin API base in production
// - in Vite dev, /__api is proxied to http://127.0.0.1:3700
const DEV =
  typeof import.meta !== "undefined" &&
  import.meta.env &&
  import.meta.env.DEV;
export const NODE_ENV = DEV ? "development" : "production";
export const IS_DEV = !!DEV;
export const API_BASE = DEV
  ? "/__api"
  : (typeof window !== "undefined" && window.__SEASTART_API_BASE__) ||
    (typeof window !== "undefined" ? window.location.origin : "");

export function apiBase() {
  return String(API_BASE || "").replace(/\/+$/, "");
}

export function encodePath(path) {
  return String(path == null ? "" : path)
    .split("/")
    .map((seg) => encodeURIComponent(seg))
    .join("/");
}

export function mediaUrl(path, token) {
  const tok = token || localStorage.getItem("token") || "";
  const p = String(path || "");
  const full = /^https?:\/\//i.test(p) ? p : apiBase() + (p.charAt(0) === "/" ? p : "/" + p);
  if (!tok) return full;
  return full + (full.indexOf("?") === -1 ? "?" : "&") + "jwt=" + encodeURIComponent(tok);
}

export function joinApi(path) {
  const p = String(path || "");
  return /^https?:\/\//i.test(p) ? p : apiBase() + (p.charAt(0) === "/" ? p : "/" + p);
}

export function unwrap(body) {
  if (body && typeof body === "object" && body.data !== undefined) return body.data;
  return body;
}

export function apiError(error) {
  const res = error && error.response;
  const status = res ? res.status : 0;
  const body =
    res && res.data && typeof res.data === "object" ? res.data : {};
  const payload =
    body.data !== undefined ? body.data : body;
  const code =
    body.code ||
    (body.error && body.error.code) ||
    (payload && payload.code) ||
    (status === 401
      ? "unauthenticated"
      : status === 403
      ? "forbidden"
      : status === 404
      ? "not_found"
      : status === 409
      ? "conflict"
      : status === 422
      ? "validation_error"
      : status === 0
      ? "network_error"
      : "http_" + status);
  let errors = body.errors || (body.data && body.data.errors) || (payload && payload.errors) || [];
  if (!Array.isArray(errors)) {
    errors = Object.keys(errors).map((k) => ({
      field: k,
      msg: String(errors[k]),
    }));
  }
  errors = errors.map((e) => {
    if (typeof e === "string") return { field: "", msg: e, code: "" };
    return {
      field: e.field || e.key || "",
      msg: e.msg || e.message || "",
      code: e.code || "",
    };
  });
  const message =
    body.msg ||
    body.message ||
    (body.error && body.error.message) ||
    (error && error.message) ||
    "";
  return {
    status,
    code,
    message,
    data: payload,
    errors,
    raw: body,
    network: !res,
    error,
  };
}

const CODE_TEXT = {
  network_error: "Network error — could not reach the server.",
  unauthenticated: "Your session has expired. Please sign in again.",
  unauthorized: "Your session has expired. Please sign in again.",
  forbidden: "Admin permission required.",
  not_found: "The requested item no longer exists.",
  state_conflict: "State changed elsewhere. The list has been refreshed.",
  resource_critical: "Resource limits currently block this action.",
  capacity_full: "Engine capacity is full.",
  agent_unavailable: "The engine agent is unavailable.",
  scan_already_running: "A scan is already running.",
  no_active_scan: "No scan is currently running.",
  revision_conflict: "These values were changed elsewhere. Reload and try again.",
  validation_error: "Some values are invalid.",
  invalid_setup_token: "Invalid setup token.",
  invalid_action: "This action is not valid for the selected instance.",
  invalid_mode: "Invalid mode.",
};

export function errorMessage(error, fallback) {
  const e = error && error.code !== undefined ? error : apiError(error);
  if (e.code && i18n.global.te("apiErrors." + e.code)) {
    return i18n.global.t("apiErrors." + e.code);
  }
  if (CODE_TEXT[e.code]) return CODE_TEXT[e.code];
  return e.message || fallback || i18n.global.t("apiErrors.generic");
}

export function requestId() {
  try {
    if (typeof crypto !== "undefined" && crypto.randomUUID) return crypto.randomUUID();
  } catch (e) {}
  return "r-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
}

export function toMs(value) {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value === "number") {
    if (!isFinite(value)) return null;
    return value < 1e12 ? value * 1000 : value;
  }
  const d = new Date(value);
  const t = d.getTime();
  return isNaN(t) ? null : t;
}

export function formatDate(value) {
  const t = toMs(value);
  if (t === null) return "—";
  const d = new Date(t);
  const pad = (n) => (n < 10 ? "0" + n : "" + n);
  return (
    d.getFullYear() +
    "-" +
    pad(d.getMonth() + 1) +
    "-" +
    pad(d.getDate()) +
    " " +
    pad(d.getHours()) +
    ":" +
    pad(d.getMinutes()) +
    ":" +
    pad(d.getSeconds())
  );
}

export function formatAgo(value) {
  const t = toMs(value);
  if (t === null) return "—";
  const s = Math.max(0, Math.floor((Date.now() - t) / 1000));
  if (s < 5) return i18n.global.t("time.justNow");
  if (s < 60) return i18n.global.t("time.secondsAgo", [String(s)]);
  const m = Math.floor(s / 60);
  if (m < 60) return i18n.global.t("time.minutesAgo", [String(m)]);
  const h = Math.floor(m / 60);
  if (h < 24) return i18n.global.t("time.hoursAgo", [String(h)]);
  return i18n.global.t("time.daysAgo", [String(Math.floor(h / 24))]);
}

export function formatBytes(value) {
  const n = Number(value);
  if (!isFinite(n) || n < 0) return "—";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  let v = n;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i += 1;
  }
  return (i === 0 ? Math.round(v) : v.toFixed(v >= 100 ? 0 : v >= 10 ? 1 : 2)) + " " + units[i];
}

export function clampPct(value) {
  const n = Number(value);
  if (!isFinite(n)) return 0;
  return Math.max(0, Math.min(100, n));
}

export function fmtNum(value, digits) {
  const n = Number(value);
  if (value === null || value === undefined || value === "" || !isFinite(n)) return "—";
  return n.toFixed(digits === undefined ? 1 : digits).replace(/\.0+$/, "").replace(/(\.\d*?)0+$/, "$1");
}

export function parsePct(value) {
  if (typeof value === "number" && isFinite(value)) return value;
  if (typeof value === "string") {
    const n = parseFloat(value.replace("%", "").trim());
    return isFinite(n) ? n : null;
  }
  return null;
}

export function asArray(value) {
  return Array.isArray(value) ? value : [];
}
