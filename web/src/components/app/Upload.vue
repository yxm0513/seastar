<template>
  <div class="upload-page">
    <div class="page-head">
      <div>
        <h3 class="page-title">{{ $t('upload.title') }}</h3>
        <div class="muted">{{ $t('upload.subtitle') }}</div>
      </div>
      <div class="head-actions">
        <el-button size="small" :loading="loadingSessions" @click="refresh">
          {{ $t('common.refresh') }}
        </el-button>
        <el-button size="small" type="primary" :disabled="uploadsDisabled" @click="pickFiles">
          {{ $t('upload.chooseFiles') }}
        </el-button>
      </div>
    </div>

    <input
      ref="fileInput"
      type="file"
      multiple
      class="hidden-input"
      :accept="accept"
      @change="onFileInput"
    />

    <el-alert
      v-if="uploadsDisabled"
      type="warning"
      :title="$t('upload.alerts.disabled')"
      :closable="false"
      show-icon
      class="mb"
    >
    </el-alert>
    <el-alert
      v-if="loadError"
      type="error"
      :title="loadError"
      :closable="false"
      show-icon
      class="mb"
    />

    <div
      class="drop-zone"
      :class="{ dragging: dragOver, disabled: uploadsDisabled }"
      @dragenter.prevent="onDragEnter"
      @dragover.prevent="onDragOver"
      @dragleave.prevent="onDragLeave"
      @drop.prevent="onDrop"
      @click="onZoneClick"
    >
      <i class="fas fa-upload drop-icon"></i>
      <div class="drop-title">{{ $t('upload.dropTitle') }}</div>
      <div class="muted drop-hint">{{ $t('upload.dropHint') }}</div>
      <el-button
        size="small"
        type="primary"
        plain
        :disabled="uploadsDisabled"
        @click.stop="pickFiles"
      >{{ $t('upload.chooseFiles') }}</el-button>
      <div class="drop-limits muted">{{ limitsText }}</div>
    </div>

    <div class="queue-head">
      <span class="queue-title">{{ $t('upload.queue') }}</span>
      <span class="muted">{{ $t('upload.queueCount', [String(items.length)]) }}</span>
    </div>

    <div v-if="!items.length && !loadingSessions" class="empty-state">
      <i class="fas fa-folder-plus"></i>
      <div class="empty-title">{{ $t('upload.emptyTitle') }}</div>
      <div class="muted">{{ $t('upload.emptyHint') }}</div>
    </div>

    <div v-loading="loadingSessions && !items.length" class="upload-list">
      <div
        v-for="item in items"
        :key="item.uid"
        class="upload-item"
        :class="'item-' + item.state"
      >
        <div class="upload-top">
          <div class="upload-file">
            <i class="fas fa-video file-icon"></i>
            <div class="file-text">
              <div class="file-name" :title="item.name">{{ item.name }}</div>
              <div class="file-meta muted">
                {{ formatBytes(item.size) }}
                <span v-if="item.targetName && item.targetName !== item.name"> → {{ item.targetName }}</span>
              </div>
            </div>
          </div>
          <el-tag :type="stateTagType(item)" size="small" effect="plain">{{ stateLabel(item) }}</el-tag>
        </div>

        <el-progress
          :percentage="pct(item)"
          :status="progressStatus(item)"
          :stroke-width="8"
          :show-text="false"
          class="item-progress"
        ></el-progress>

        <div class="upload-bottom">
          <div class="progress-text muted">
            {{ formatBytes(Math.min(item.offset, item.size)) }} / {{ formatBytes(item.size) }} · {{ pct(item) }}%
            <span v-if="item.state === 'uploading'"> · {{ $t('upload.chunkHint') }}</span>
          </div>
          <div class="upload-actions">
            <template v-if="item.state === 'waiting' || item.state === 'uploading'">
              <el-button size="small" plain @click="pauseItem(item)">
                {{ $t('upload.actions.pause') }}
              </el-button>
              <el-button size="small" plain @click="cancelItem(item)">
                {{ $t('upload.actions.cancel') }}
              </el-button>
            </template>
            <template v-else-if="item.state === 'paused'">
              <el-button size="small" type="primary" plain @click="resumeItem(item)">
                {{ $t('upload.actions.resume') }}
              </el-button>
              <el-button size="small" plain @click="cancelItem(item)">
                {{ $t('upload.actions.cancel') }}
              </el-button>
            </template>
            <template v-else-if="item.state === 'incomplete'">
              <el-button size="small" type="primary" plain :disabled="uploadsDisabled" @click="pickResumeFile(item)">
                {{ $t('upload.actions.selectFile') }}
              </el-button>
              <el-button size="small" plain @click="cancelItem(item)">
                {{ $t('upload.actions.cancel') }}
              </el-button>
            </template>
            <template v-else-if="item.state === 'error'">
              <el-button size="small" type="primary" plain @click="retryItem(item)">
                {{ $t('upload.actions.retry') }}
              </el-button>
              <el-button size="small" plain @click="removeItem(item)">
                {{ $t('upload.actions.remove') }}
              </el-button>
            </template>
            <template v-else-if="item.state === 'failed'">
              <el-button
                v-if="item.file"
                size="small"
                type="primary"
                plain
                @click="retryItem(item)"
              >{{ $t('upload.actions.retry') }}</el-button>
              <el-button size="small" plain @click="removeItem(item)">
                {{ $t('upload.actions.remove') }}
              </el-button>
            </template>
            <template v-else-if="item.state === 'queued' || item.state === 'ingesting'">
              <el-button size="small" plain @click="syncItem(item)">
                {{ $t('upload.actions.refresh') }}
              </el-button>
              <el-button
                v-if="item.state === 'queued'"
                size="small"
                plain
                @click="cancelItem(item)"
              >{{ $t('upload.actions.cancel') }}</el-button>
            </template>
            <template v-else-if="item.state === 'ingested'">
              <el-button size="small" type="primary" plain @click="openVideos(item)">
                {{ $t('upload.actions.openVideos') }}
              </el-button>
              <el-button size="small" plain @click="removeItem(item)">
                {{ $t('upload.actions.remove') }}
              </el-button>
            </template>
            <template v-else>
              <el-button size="small" plain @click="removeItem(item)">
                {{ $t('upload.actions.remove') }}
              </el-button>
            </template>
          </div>
        </div>

        <div v-if="item.error" class="item-error">
          <i class="fas fa-exclamation-triangle"></i> {{ item.error }}
        </div>
        <div v-if="item.state === 'incomplete'" class="item-hint muted">
          {{ $t('upload.hints.incomplete') }}
        </div>
        <div v-if="item.state === 'ingesting' || item.state === 'queued'" class="item-hint muted">
          {{ $t('upload.hints.ingesting') }}
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import {
  ACCEPTED_EXTENSIONS,
  DEFAULT_CHUNK_SIZE,
  cancelUpload,
  completeUpload,
  createUpload,
  extensionOf,
  getUpload,
  listUploads,
  uploadChunk,
} from "../../utils/uploader";
import { apiError, errorMessage, formatBytes, unwrap } from "../../utils/api";

let uidSeq = 0;

export default {
  name: "Upload",
  data() {
    return {
      items: [],
      dragOver: false,
      dragDepth: 0,
      loadingSessions: false,
      loadError: "",
      pumping: false,
      activeUid: null,
      destroying: false,
      configLoaded: false,
      uploadEnabled: true,
      maxFileSizeGb: 0,
      resumeTarget: null,
    };
  },
  computed: {
    accept() {
      return ACCEPTED_EXTENSIONS.map((e) => "." + e).join(",");
    },
    uploadsDisabled() {
      return this.configLoaded && this.uploadEnabled === false;
    },
    acceptedText() {
      return ACCEPTED_EXTENSIONS.map((e) => e.toUpperCase()).join(", ");
    },
    maxSizeText() {
      return this.maxFileSizeGb > 0 ? this.maxFileSizeGb + " GB" : "";
    },
    limitsText() {
      if (this.maxSizeText) return this.$t('upload.limits', [this.acceptedText, this.maxSizeText]);
      return this.$t('upload.accepted', [this.acceptedText]);
    },
  },
  created() {
    this.loadConfig();
    this.loadSessions();
  },
  beforeUnmount() {
    this.destroying = true;
    this.items.forEach((it) => {
      if (it.pollTimer) clearTimeout(it.pollTimer);
    });
  },
  methods: {
    formatBytes,
    // ---- i18n / presentation ------------------------------------------------
    stateLabel(item) {
      const key = "upload.states." + (item.state || "waiting");
      return this.$te(key) ? this.$t(key) : (item.state || "waiting");
    },
    stateTagType(item) {
      const map = {
        waiting: "info",
        uploading: "",
        paused: "warning",
        incomplete: "warning",
        completing: "warning",
        queued: "info",
        ingesting: "warning",
        ingested: "success",
        failed: "danger",
        error: "danger",
        cancelled: "info",
        expired: "info",
      };
      return map[item.state] !== undefined ? map[item.state] : "info";
    },
    pct(item) {
      if (item.state === "ingested") return 100;
      if (!item.size) return 0;
      return Math.max(0, Math.min(100, Math.round((Number(item.offset) || 0) / item.size * 100)));
    },
    progressStatus(item) {
      if (item.state === "ingested") return "success";
      if (item.state === "failed" || item.state === "error") return "exception";
      if (item.state === "paused" || item.state === "incomplete") return "warning";
      return undefined;
    },
    uploadErrorText(e) {
      if (!e) return this.$t('upload.errors.generic');
      const code = e.code || "";
      const keyMap = {
        uploads_disabled: "upload.errors.disabled",
        upload_disabled: "upload.errors.disabled",
        unsupported_format: "upload.errors.unsupported",
        invalid_size: "upload.errors.invalidSize",
        file_too_large: "upload.errors.tooLarge",
        too_large: "upload.errors.tooLarge",
        insufficient_space: "upload.errors.noSpace",
        root_unavailable: "upload.errors.rootUnavailable",
        invalid_state: "upload.errors.invalidState",
        checksum_mismatch: "upload.errors.checksum",
        not_found: "upload.errors.notFound",
        forbidden: "upload.errors.admin",
        unauthenticated: "upload.errors.auth",
        invalid_offset: "upload.errors.offset",
        validation_error: "upload.errors.validation",
        network_error: "upload.errors.network",
        http_413: "upload.errors.tooLarge",
      };
      if (e.errors && e.errors.length) {
        const msg = e.errors.map((x) => x.msg || "").filter(Boolean).join(" ");
        if (msg) return msg;
      }
      if (code && keyMap[code]) return this.$t(keyMap[code]);
      if (e.status === 413) return this.$t('upload.errors.tooLarge');
      if (e.network) return this.$t('upload.errors.network');
      return e.message || this.$t('upload.errors.generic');
    },
    // ---- config / sessions --------------------------------------------------
    loadConfig() {
      this.$axios
        .get("settings")
        .then((res) => {
          const d = unwrap(res.data || {});
          const values = (d && d.values) || {};
          if (values["upload.enabled"] !== undefined) this.uploadEnabled = values["upload.enabled"] !== false;
          if (values["upload.max_file_size_gb"] !== undefined) {
            const n = Number(values["upload.max_file_size_gb"]);
            if (isFinite(n) && n > 0) this.maxFileSizeGb = n;
          }
          this.configLoaded = true;
        })
        .catch(() => {
          // Non-fatal: the server still validates uploads on create.
        });
    },
    newLocalItem(file) {
      uidSeq += 1;
      return {
        uid: "u" + uidSeq,
        sessionId: "",
        file: file,
        name: file.name,
        targetName: "",
        size: file.size,
        offset: 0,
        chunkSize: DEFAULT_CHUNK_SIZE,
        state: "waiting",
        error: "",
        errorCode: "",
        videoId: null,
        pauseRequested: false,
        cancelRequested: false,
        polling: false,
        pollTimer: null,
        fromServer: false,
      };
    },
    itemFromSession(s) {
      uidSeq += 1;
      const map = {
        uploading: "incomplete",
        queued: "queued",
        ingesting: "ingesting",
        ingested: "ingested",
        failed: "failed",
        cancelled: "cancelled",
        expired: "expired",
      };
      const state = map[s.state] || "incomplete";
      return {
        uid: "s" + uidSeq,
        sessionId: s.id,
        file: null,
        name: s.filename || s.target_name || ("upload " + s.id),
        targetName: s.target_name || "",
        size: s.size,
        offset: s.offset,
        chunkSize: s.chunk_size || DEFAULT_CHUNK_SIZE,
        state: state,
        error: s.error || (state === "failed" ? this.$t('upload.errors.generic') : ""),
        errorCode: "",
        videoId: s.video_id !== undefined ? s.video_id : null,
        pauseRequested: false,
        cancelRequested: false,
        polling: false,
        pollTimer: null,
        fromServer: true,
      };
    },
    applySession(item, s) {
      if (!item || !s) return;
      const map = {
        uploading: item.file ? "uploading" : "incomplete",
        queued: "queued",
        ingesting: "ingesting",
        ingested: "ingested",
        failed: "failed",
        cancelled: "cancelled",
        expired: "expired",
      };
      if (s.state && map[s.state]) {
        const next = map[s.state];
        // Never move an actively uploading local item backwards from server state.
        if (!(item.state === "uploading" && item.file && next === "uploading")) {
          item.state = next;
        }
      }
      if (s.offset !== undefined && s.offset !== null && isFinite(Number(s.offset))) {
        if (item.state !== "uploading" || !item.file) item.offset = Number(s.offset);
      }
      if (s.size) item.size = Number(s.size) || item.size;
      if (s.chunk_size) item.chunkSize = Number(s.chunk_size) || item.chunkSize;
      if (s.target_name) item.targetName = s.target_name;
      if (s.video_id !== undefined && s.video_id !== null) item.videoId = s.video_id;
      if (s.error) item.error = s.error;
      if (item.state === "ingested") {
        item.offset = item.size;
        item.error = "";
        item.errorCode = "";
      }
    },
    loadSessions() {
      if (this.loadingSessions) return;
      this.loadingSessions = true;
      this.loadError = "";
      listUploads(this.$axios)
        .then((list) => {
          const seen = {};
          (list || []).forEach((s) => {
            if (s.state === "cancelled" || s.state === "expired") return;
            seen[s.id] = true;
            const existing = this.items.find((it) => it.sessionId === s.id);
            if (!existing) {
              const it = this.itemFromSession(s);
              this.items.push(it);
              if (it.state === "queued" || it.state === "ingesting") this.startPolling(it);
              return;
            }
            if (existing.file && ["waiting", "uploading", "paused", "completing", "error"].indexOf(existing.state) !== -1) {
              if (existing.state === "paused" && s.state === "uploading") {
                existing.offset = Math.max(Number(existing.offset) || 0, Number(s.offset) || 0);
              }
              return;
            }
            this.applySession(existing, s);
            if (existing.state === "queued" || existing.state === "ingesting") this.startPolling(existing);
          });
          // Drop stale server-only placeholders that the server no longer lists.
          this.items = this.items.filter((it) => {
            if (it.file || !it.sessionId) return true;
            if (seen[it.sessionId]) return true;
            if (["ingested", "cancelled", "expired"].indexOf(it.state) !== -1) return true;
            return false;
          });
        })
        .catch((error) => {
          this.loadError = errorMessage(error, this.$t('upload.loadError'));
        })
        .then(() => {
          this.loadingSessions = false;
        });
    },
    refresh() {
      this.loadConfig();
      this.loadSessions();
    },
    // ---- file selection / drag&drop ----------------------------------------
    pickFiles() {
      if (this.uploadsDisabled) {
        this.$Message.warning(this.$t('upload.alerts.disabled'));
        return;
      }
      this.resumeTarget = null;
      if (this.$refs.fileInput) this.$refs.fileInput.click();
    },
    pickResumeFile(item) {
      if (this.uploadsDisabled) {
        this.$Message.warning(this.$t('upload.alerts.disabled'));
        return;
      }
      this.resumeTarget = item;
      if (this.$refs.fileInput) this.$refs.fileInput.click();
    },
    resumeFile(item, file) {
      if (!file || !item) return;
      if (!this.items.some((it) => it.uid === item.uid)) return;
      if (file.name !== item.name || Number(file.size) !== Number(item.size)) {
        this.$Message.warning(this.$t('upload.errors.resumeMismatch'));
        return;
      }
      item.file = file;
      item.pauseRequested = false;
      item.cancelRequested = false;
      item.error = "";
      item.errorCode = "";
      item.state = "waiting";
      this.$Message.info(this.$t('upload.resumed', [file.name]));
      this.pump();
    },
    onZoneClick() {
      if (this.uploadsDisabled) return;
      this.pickFiles();
    },
    onFileInput(event) {
      const files = event.target && event.target.files ? event.target.files : [];
      const target = this.resumeTarget;
      this.resumeTarget = null;
      if (target) {
        this.resumeFile(target, files && files[0]);
      } else {
        this.addFiles(files);
      }
      if (event.target) event.target.value = "";
    },
    onDragEnter() {
      this.dragDepth += 1;
      this.dragOver = true;
    },
    onDragOver() {
      this.dragOver = true;
    },
    onDragLeave() {
      this.dragDepth = Math.max(0, this.dragDepth - 1);
      if (this.dragDepth === 0) this.dragOver = false;
    },
    onDrop(event) {
      this.dragDepth = 0;
      this.dragOver = false;
      if (this.uploadsDisabled) {
        this.$Message.warning(this.$t('upload.alerts.disabled'));
        return;
      }
      const files = event.dataTransfer && event.dataTransfer.files ? event.dataTransfer.files : [];
      this.addFiles(files);
    },
    async addFiles(fileList) {
      const files = Array.prototype.slice.call(fileList || []);
      if (!files.length) return;
      for (let i = 0; i < files.length; i += 1) {
        const file = files[i];
        const ext = extensionOf(file.name);
        if (ACCEPTED_EXTENSIONS.indexOf(ext) === -1) {
          uidSeq += 1;
          this.items.push({
            uid: "u" + uidSeq,
            sessionId: "",
            file: null,
            name: file.name,
            targetName: "",
            size: file.size,
            offset: 0,
            chunkSize: DEFAULT_CHUNK_SIZE,
            state: "failed",
            error: this.$t('upload.errors.unsupported'),
            errorCode: "unsupported_format",
            videoId: null,
            pauseRequested: false,
            cancelRequested: false,
            polling: false,
            pollTimer: null,
            fromServer: false,
          });
          continue;
        }
        // Reload/resume: an incomplete session for the same name+size exists.
        const incomplete = this.items.find(
          (it) => !it.file && it.state === "incomplete" && it.sessionId && it.name === file.name && it.size === file.size
        );
        if (incomplete) {
          incomplete.file = file;
          incomplete.pauseRequested = false;
          incomplete.cancelRequested = false;
          incomplete.error = "";
          incomplete.errorCode = "";
          incomplete.state = "waiting";
          this.$Message.info(this.$t('upload.resumed', [file.name]));
          this.pump();
          continue;
        }
        const dup = this.items.find(
          (it) => it.file && it.name === file.name && it.size === file.size &&
            ["waiting", "uploading", "paused", "error"].indexOf(it.state) !== -1
        );
        if (dup) {
          this.$Message.info(this.$t('upload.duplicate', [file.name]));
          continue;
        }
        const item = this.newLocalItem(file);
        this.items.push(item);
        try {
          const session = await createUpload(this.$axios, file);
          if (!session || !session.id) throw { code: "invalid_response", message: "No upload session returned." };
          item.sessionId = session.id;
          item.offset = Number(session.offset) || 0;
          item.chunkSize = session.chunk_size || DEFAULT_CHUNK_SIZE;
          item.size = Number(session.size) || file.size;
          item.targetName = session.target_name || "";
          item.state = "waiting";
          this.pump();
        } catch (error) {
          const e = apiError(error);
          item.errorCode = e.code || "";
          item.error = this.uploadErrorText(e);
          item.state = "failed";
          item.sessionId = "";
          if (e.code === "uploads_disabled" || e.code === "upload_disabled") {
            this.uploadEnabled = false;
            this.configLoaded = true;
          }
        }
      }
    },
    // ---- upload engine -----------------------------------------------------
    pump() {
      if (this.pumping) return;
      this.pumping = true;
      const next = async () => {
        const item = this.items.find((it) => it.state === "waiting" && it.file && it.sessionId);
        if (!item || this.destroying) {
          this.pumping = false;
          return;
        }
        await this.runItem(item);
        this.pumpNext();
      };
      next();
    },
    pumpNext() {
      // Called from pump's loop; re-enters iff pumping flag is still set.
      const item = this.items.find((it) => it.state === "waiting" && it.file && it.sessionId);
      if (!item || this.destroying) {
        this.pumping = false;
        return;
      }
      this.runItem(item).then(() => this.pumpNext());
    },
    async runItem(item) {
      this.activeUid = item.uid;
      item.state = "uploading";
      item.error = "";
      item.errorCode = "";
      try {
        while (item.offset < item.size) {
          if (item.cancelRequested) {
            await this.finishCancel(item);
            return;
          }
          if (item.pauseRequested || this.destroying) {
            item.state = "paused";
            return;
          }
          const end = Math.min(item.offset + item.chunkSize, item.size);
          const buffer = await item.file.slice(item.offset, end).arrayBuffer();
          const chunkOffset = item.offset;
          let data;
          try {
            data = await uploadChunk(this.$axios, item.sessionId, chunkOffset, buffer);
          } catch (error) {
            const e = apiError(error);
            if (e.code === "invalid_offset") {
              let serverOffset = e.data && e.data.offset !== undefined ? Number(e.data.offset) : NaN;
              if (!isFinite(serverOffset)) {
                try {
                  const s = await getUpload(this.$axios, item.sessionId);
                  serverOffset = s ? Number(s.offset) : NaN;
                } catch (e2) {}
              }
              if (isFinite(serverOffset) && serverOffset >= 0 && serverOffset <= item.size && serverOffset !== chunkOffset) {
                item.offset = serverOffset;
                continue;
              }
            }
            throw error;
          }
          const newOffset = Number(data && data.offset);
          item.offset = isFinite(newOffset) ? newOffset : chunkOffset + buffer.byteLength;
          if (data && Number(data.chunk_size) > 0) item.chunkSize = Number(data.chunk_size);
        }
        if (item.cancelRequested) {
          await this.finishCancel(item);
          return;
        }
        // The pause may have been requested during the final chunk (or for a
        // single-chunk file): honour it before completing the session.
        if (item.pauseRequested || this.destroying) {
          item.state = "paused";
          return;
        }
        item.state = "completing";
        const session = await completeUpload(this.$axios, item.sessionId);
        if (item.cancelRequested) {
          await this.finishCancel(item);
          return;
        }
        this.applySession(item, session);
        if (item.state === "queued" || item.state === "ingesting") {
          item.offset = item.size;
          this.startPolling(item);
        }
      } catch (error) {
        if (item.cancelRequested) {
          await this.finishCancel(item);
          return;
        }
        const e = apiError(error);
        item.errorCode = e.code || "";
        item.error = this.uploadErrorText(e);
        item.state = "error";
        // Reconcile with the server so Resume continues from the real offset.
        if (item.sessionId) {
          try {
            const s = await getUpload(this.$axios, item.sessionId);
            if (s) {
              if (s.state === "uploading") {
                item.offset = s.offset;
                item.state = "error";
              } else {
                this.applySession(item, s);
                if (item.state === "queued" || item.state === "ingesting") {
                  item.offset = item.size;
                  this.startPolling(item);
                }
              }
            }
          } catch (e2) {}
        }
      } finally {
        if (this.activeUid === item.uid) this.activeUid = null;
      }
    },
    pauseItem(item) {
      if (item.state === "waiting") {
        item.state = "paused";
        return;
      }
      if (item.state === "uploading") {
        item.pauseRequested = true;
      }
    },
    resumeItem(item) {
      if (item.state !== "paused" || !item.file) return;
      item.pauseRequested = false;
      item.cancelRequested = false;
      item.error = "";
      item.errorCode = "";
      item.state = "waiting";
      this.pump();
    },
    async finishCancel(item) {
      item.cancelRequested = false;
      item.pauseRequested = false;
      if (item.pollTimer) {
        clearTimeout(item.pollTimer);
        item.pollTimer = null;
      }
      item.polling = false;
      try {
        if (item.sessionId) await cancelUpload(this.$axios, item.sessionId);
        item.state = "cancelled";
        item.error = "";
        item.videoId = null;
      } catch (error) {
        const e = apiError(error);
        item.error = this.uploadErrorText(e);
        item.errorCode = e.code || "";
        if (item.sessionId) {
          try {
            const s = await getUpload(this.$axios, item.sessionId);
            if (s) {
              this.applySession(item, s);
              if (item.state === "queued" || item.state === "ingesting") this.startPolling(item);
              return;
            }
          } catch (e2) {}
        }
        item.state = "error";
      }
    },
    async cancelItem(item) {
      if (item.state === "uploading" && this.activeUid === item.uid) {
        item.cancelRequested = true;
        item.pauseRequested = false;
        return;
      }
      if (item.state === "completing") {
        item.cancelRequested = true;
        return;
      }
      // Block the pump from picking a waiting item while deletion is in flight.
      if (item.state === "waiting") item.state = "cancelled";
      item.cancelRequested = true;
      item.pauseRequested = false;
      await this.finishCancel(item);
    },
    async removeItem(item) {
      if (item.pollTimer) {
        clearTimeout(item.pollTimer);
        item.pollTimer = null;
      }
      item.polling = false;
      if (item.sessionId) {
        try {
          await cancelUpload(this.$axios, item.sessionId);
        } catch (error) {
          const e = apiError(error);
          if (e.status !== 404) {
            this.$Message.error(this.uploadErrorText(e));
            if (e.code === "invalid_state") return;
          }
        }
      }
      const idx = this.items.findIndex((it) => it.uid === item.uid);
      if (idx !== -1) this.items.splice(idx, 1);
    },
    async retryItem(item) {
      if (!item.file) return;
      if (item.state === "error" && item.sessionId) {
        try {
          const s = await getUpload(this.$axios, item.sessionId);
          if (s && s.state === "uploading") {
            item.offset = s.offset;
            item.chunkSize = s.chunk_size || item.chunkSize;
            item.error = "";
            item.errorCode = "";
            item.pauseRequested = false;
            item.cancelRequested = false;
            item.state = "waiting";
            this.pump();
            return;
          }
        } catch (e) {}
      }
      // Restart from scratch with a fresh session for failed/expired sessions.
      if (item.pollTimer) {
        clearTimeout(item.pollTimer);
        item.pollTimer = null;
      }
      item.polling = false;
      const oldId = item.sessionId;
      if (oldId) {
        try {
          await cancelUpload(this.$axios, oldId);
        } catch (e) {}
      }
      try {
        const session = await createUpload(this.$axios, item.file);
        if (!session || !session.id) throw { code: "invalid_response", message: "No upload session returned." };
        item.sessionId = session.id;
        item.offset = Number(session.offset) || 0;
        item.chunkSize = session.chunk_size || DEFAULT_CHUNK_SIZE;
        item.size = Number(session.size) || item.size;
        item.targetName = session.target_name || "";
        item.videoId = null;
        item.error = "";
        item.errorCode = "";
        item.pauseRequested = false;
        item.cancelRequested = false;
        item.state = "waiting";
        this.pump();
      } catch (error) {
        const e = apiError(error);
        item.errorCode = e.code || "";
        item.error = this.uploadErrorText(e);
        item.state = "failed";
        item.sessionId = "";
      }
    },
    startPolling(item) {
      if (item.polling || this.destroying) return;
      item.polling = true;
      const poll = () => {
        if (this.destroying) {
          item.polling = false;
          return;
        }
        getUpload(this.$axios, item.sessionId)
          .then((s) => {
            if (s) this.applySession(item, s);
            if (item.state === "queued" || item.state === "ingesting") {
              item.pollTimer = setTimeout(poll, 2000);
            } else {
              item.polling = false;
              item.pollTimer = null;
              if (item.state === "ingested") {
                this.$Message.success(this.$t('upload.toast.ingested', [item.name]));
              } else if (item.state === "failed") {
                this.$Message.error(this.$t('upload.toast.failed', [item.name]));
              }
            }
          })
          .catch(() => {
            if (this.destroying) {
              item.polling = false;
              return;
            }
            item.pollTimer = setTimeout(poll, 4000);
          });
      };
      poll();
    },
    syncItem(item) {
      if (!item.sessionId) return;
      getUpload(this.$axios, item.sessionId)
        .then((s) => {
          if (!s) return;
          this.applySession(item, s);
          if (item.state === "queued" || item.state === "ingesting") this.startPolling(item);
        })
        .catch((error) => {
          this.$Message.error(this.uploadErrorText(apiError(error)));
        });
    },
    openVideos(item) {
      this.$router
        .push({ path: "/media", query: { search_value: item.name } })
        .catch(() => {});
    },
  },
};
</script>

<style scoped>
.upload-page {
  width: 100%;
  padding-bottom: 24px;
}
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.page-title {
  margin: 0 0 4px 0;
}
.head-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.muted {
  color: var(--sf-text-secondary);
  font-size: 12px;
}
.mb {
  margin-bottom: 10px;
}
.hidden-input {
  display: none;
}
.drop-zone {
  border: 2px dashed var(--sf-ash);
  border-radius: 10px;
  padding: 22px 16px;
  text-align: center;
  background: var(--sf-surface-2);
  transition: all 0.2s ease;
  cursor: pointer;
  margin-bottom: 16px;
}
.drop-zone:hover {
  border-color: var(--sf-success);
  background: var(--sf-success-soft);
}
.drop-zone.dragging {
  border-color: var(--sf-lime);
  background: rgba(20, 184, 166, 0.08);
}
.drop-zone.disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
.drop-icon {
  font-size: 34px;
  color: var(--sf-fog);
}
.drop-title {
  font-size: 14px;
  font-weight: 500;
  color: var(--sf-ink);
  margin: 8px 0 2px;
}
.drop-hint {
  margin-bottom: 10px;
}
.drop-limits {
  margin-top: 8px;
  font-size: 11px;
}
.queue-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 8px;
}
.queue-title {
  font-weight: 500;
  font-size: 14px;
  color: var(--sf-ink);
}
.upload-list {
  min-height: 60px;
}
.upload-item {
  border: 1px solid var(--sf-border);
  border-radius: 10px;
  padding: 10px 12px;
  margin-bottom: 10px;
  background: var(--sf-surface);
}
.item-ingested {
  border-color: rgba(20, 184, 166, 0.3);
  background: var(--sf-success-soft);
}
.item-failed,
.item-error {
  border-color: rgba(220, 38, 38, 0.25);
  background: var(--sf-danger-soft);
}
.upload-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 10px;
  margin-bottom: 8px;
}
.upload-file {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  min-width: 0;
}
.file-icon {
  font-size: 20px;
  color: var(--sf-success);
  margin-top: 2px;
}
.file-text {
  min-width: 0;
}
.file-name {
  font-weight: 500;
  font-size: 13px;
  color: var(--sf-ink);
  word-break: break-all;
}
.file-meta {
  margin-top: 1px;
}
.item-progress {
  margin-bottom: 6px;
}
.upload-bottom {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.progress-text {
  font-size: 12px;
}
.upload-actions {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-left: auto;
}
.upload-actions .el-button {
  margin-left: 0;
}
.item-error {
  color: var(--sf-danger);
  font-size: 12px;
  margin-top: 8px;
  word-break: break-word;
}
.item-hint {
  margin-top: 6px;
}
.empty-state {
  text-align: center;
  color: var(--sf-ink);
  padding: 30px 16px;
  border: 1px dashed var(--sf-border);
  border-radius: 8px;
}
.empty-state i {
  font-size: 34px;
  color: var(--sf-ash);
}
.empty-title {
  font-size: 15px;
  margin: 8px 0 4px;
}
@media (max-width: 600px) {
  .upload-bottom {
    align-items: flex-start;
  }
  .upload-actions {
    margin-left: 0;
  }
  .drop-zone {
    padding: 16px 10px;
  }
}
</style>
