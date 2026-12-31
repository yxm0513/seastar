<template>
  <div class="host-ip-select">
    <el-select
      :model-value="modelValue"
      size="small"
      filterable
      allow-create
      default-first-option
      :reserve-keyword="false"
      class="host-ip-input"
      :placeholder="placeholder"
      @update:model-value="onChange"
    >
      <el-option
        v-for="opt in options"
        :key="opt.value"
        :label="opt.label"
        :value="opt.value"
      />
    </el-select>
    <el-button
      size="small"
      class="host-ip-refresh"
      :loading="loading"
      :title="$t('settings.detectInterfaces')"
      :aria-label="$t('settings.detectInterfaces')"
      @click="load"
    >
      <i class="fas fa-sync-alt"></i>
    </el-button>
  </div>
</template>

<script>
export default {
  name: "HostIpSelect",
  props: {
    modelValue: { type: String, default: "" },
    placeholder: { type: String, default: "" },
  },
  emits: ["update:modelValue", "change"],
  data() {
    return {
      addresses: [],
      loading: false,
    };
  },
  computed: {
    options() {
      const out = [];
      const seen = new Set();
      const primaryLabel = this.$t("settings.suggestedAddress");
      (this.addresses || []).forEach((item) => {
        const address = String(item.address || "");
        if (!address || seen.has(address)) return;
        seen.add(address);
        let label = address;
        if (item.interface === "loopback") {
          label += " (localhost)";
        } else if (item.interface) {
          label += " · " + item.interface;
        }
        if (item.primary) label += " · " + primaryLabel;
        out.push({ value: address, label });
      });
      const current = String(this.modelValue || "").trim();
      if (current && !seen.has(current)) {
        out.unshift({ value: current, label: current + " · " + this.$t("settings.currentAddress") });
      }
      return out;
    },
  },
  created() {
    this.load();
  },
  methods: {
    async load() {
      this.loading = true;
      try {
        const res = await this.$axios.get("settings/interfaces");
        const body = (res && res.data) || {};
        const data = body.data !== undefined && body.data !== null ? body.data : body;
        this.addresses = Array.isArray(data.addresses) ? data.addresses : [];
      } catch (e) {
        // Keep the manual input usable even if discovery fails.
      } finally {
        this.loading = false;
      }
    },
    onChange(value) {
      this.$emit("update:modelValue", value);
      this.$emit("change", value);
    },
  },
};
</script>

<style scoped>
.host-ip-select {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
}
.host-ip-input {
  flex: 1 1 auto;
  min-width: 0;
}
.host-ip-refresh {
  flex: none;
  padding: 0 9px;
}
</style>
