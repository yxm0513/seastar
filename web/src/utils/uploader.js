// Resumable chunked upload API helpers (Phase 2, admin-only).
// Contract: POST /uploads, GET /uploads[/id], PATCH /uploads/<id> with raw bytes
// + Upload-Offset header, POST /uploads/<id>/complete, DELETE /uploads/<id>.
import { apiError, unwrap } from "./api";

export const DEFAULT_CHUNK_SIZE = 4 * 1024 * 1024;
export const ACCEPTED_EXTENSIONS = ["mp4", "avi", "ts", "mkv", "flv", "mov", "264"];

export function normalizeSession(raw) {
  if (!raw || typeof raw !== "object") return null;
  const size = Number(raw.size);
  const offset = Number(raw.offset);
  return {
    id: String(raw.id || ""),
    filename: raw.filename || raw.name || "",
    target_name: raw.target_name || raw.filename || "",
    size: isFinite(size) ? size : 0,
    offset: isFinite(offset) ? offset : 0,
    chunk_size: Number(raw.chunk_size) > 0 ? Number(raw.chunk_size) : DEFAULT_CHUNK_SIZE,
    sha256: raw.sha256 || "",
    state: raw.state || "uploading",
    error: raw.error || "",
    video_id: raw.video_id !== undefined ? raw.video_id : null,
    created_by: raw.created_by,
    created_at: raw.created_at || null,
    updated_at: raw.updated_at || null,
    completed_at: raw.completed_at || null,
  };
}

export async function listUploads(axios) {
  const res = await axios.get("uploads");
  const d = unwrap(res.data || {});
  const arr = Array.isArray(d) ? d : (d && Array.isArray(d.items) ? d.items : []);
  return arr.map(normalizeSession).filter((s) => s && s.id);
}

export async function getUpload(axios, id) {
  const res = await axios.get("uploads/" + encodeURIComponent(id));
  return normalizeSession(unwrap(res.data || {}));
}

export async function createUpload(axios, file) {
  const res = await axios.post("uploads", { filename: file.name, size: file.size });
  return normalizeSession(unwrap(res.data || {}));
}

export async function uploadChunk(axios, id, offset, buffer) {
  const res = await axios.patch("uploads/" + encodeURIComponent(id), buffer, {
    headers: {
      "Content-Type": "application/octet-stream",
      "Upload-Offset": String(offset),
    },
  });
  return unwrap(res.data || {}) || {};
}

export async function completeUpload(axios, id, sha256) {
  const body = sha256 ? { sha256: sha256 } : {};
  const res = await axios.post("uploads/" + encodeURIComponent(id) + "/complete", body);
  return normalizeSession(unwrap(res.data || {}));
}

export async function cancelUpload(axios, id) {
  const res = await axios.delete("uploads/" + encodeURIComponent(id));
  return unwrap(res.data || {});
}

export function extensionOf(name) {
  const s = String(name || "");
  const idx = s.lastIndexOf(".");
  return idx === -1 ? "" : s.slice(idx + 1).toLowerCase();
}

export function mediaSizeError(err) {
  return apiError(err);
}
