<template>
  <el-drawer
    v-model="visibleProxy"
    :title="$t('video.info')"
    size="min(480px, 100vw)"
  >
    <pre class="details">{{ detail || '—' }}</pre>
  </el-drawer>
</template>

<script>
// Detail drawer extracted from Video.vue. The parent keeps the open/detail state
// and the rtsp/<id> fetch; this component only renders the drawer.
export default {
  name: "VideoDetailDrawer",
  props: {
    visible: { type: Boolean, default: false },
    detail: { type: String, default: "" },
  },
  computed: {
    visibleProxy: {
      get() {
        return this.visible;
      },
      set(value) {
        this.$emit("update:visible", value);
      },
    },
  },
};
</script>

<style scoped>
.details {
  margin: 0;
  padding: 10px 12px;
  white-space: pre-wrap;
  word-break: break-word;
  background: var(--sf-surface-2);
  border: 1px solid var(--sf-border);
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--sf-ink);
}
</style>
