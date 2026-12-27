<template>
  <div>
    <div class="sf-page-header">
      <div>
        <h1 class="sf-page-title">System Settings</h1>
        <p class="sf-page-subtitle">Current deployment configuration and service information</p>
      </div>
    </div>
    <div class="md-container" v-loading="loading">
      <h3 class="sf-toolbar-title">Runtime Configuration</h3>
      <span class="sf-toolbar-sub">Values loaded from the backend service</span>
      <el-descriptions :column="2" border size="small" class="setting-desc">
        <el-descriptions-item label="Service Status">
          <el-tag type="success" size="small">Running</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="Installed">
          {{ config.installed || 'OK' }}
        </el-descriptions-item>
        <el-descriptions-item label="Bind IP">
          <span class="sf-mono">{{ config.ip_address || '0.0.0.0' }}</span>
        </el-descriptions-item>
        <el-descriptions-item label="RTSP Start Port">
          <span class="sf-mono">{{ config.ff_port || 9100 }}</span>
        </el-descriptions-item>
        <el-descriptions-item label="API Base URL">
          <span class="sf-mono">http://{{ $config.ip }}:{{ $config.port }}</span>
        </el-descriptions-item>
        <el-descriptions-item label="Frontend Version">
          <span class="sf-mono">3.0.0</span>
        </el-descriptions-item>
      </el-descriptions>
    </div>
  </div>
</template>

<script>
export default {
  name: 'Setting',
  data() {
    return {
      config: {},
      loading: false,
    };
  },
  methods: {
    getConfig() {
      this.loading = true;
      this.$axios
        .get('sysinfo')
        .then((res) => {
          this.config = res.data.config || res.data.data || {};
        })
        .catch((error) => {
          console.log(error);
        })
        .finally(() => {
          this.loading = false;
        });
    },
  },
  created() {
    this.getConfig();
  },
};
</script>

<style scoped>
.setting-desc {
  margin-top: 18px;
}
.setting-desc >>> .el-descriptions__label {
  font-weight: 600;
  color: var(--sf-text-secondary);
  width: 160px;
}
</style>
