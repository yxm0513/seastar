<template>
  <div class="stat-container">
    <el-row :gutter="12">
      <el-col :span="4">
        <el-card shadow="always" class="stat-item clickable" @click.native="emitChangeComponent(0)">
          <i class="el-icon-files stat-icon"></i>
          <span class="stat-value">{{$t('文件')}}: <span class="stat-value-num">{{ filesText }}</span></span>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="always" class="stat-item clickable" :class="capacityClass" @click.native="go('/vms/ffservers')">
          <i class="el-icon-s-platform stat-icon"></i>
          <div class="stat-body">
            <span class="stat-value">{{ $t('engines.title') }}: <span class="stat-value-num">{{ ffText }}</span></span>
            <span class="stat-sub">{{ capacitySub }}</span>
          </div>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="always" class="stat-item clickable" @click.native="go('/vms/tags')">
          <i class="el-icon-collection-tag stat-icon"></i>
          <span class="stat-value">{{$t('标签')}}: <span class="stat-value-num">{{ tagsText }}</span></span>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="always" class="stat-item" :class="levelClass(cpu)">
          <i class="el-icon-cpu stat-icon"></i>
          <div class="stat-body">
            <span class="stat-value">{{ $t('stats.cpu') }}: <span class="stat-value-num">{{ pctText(cpuPct) }}</span></span>
            <span class="stat-sub">{{ thresholdSub(cpu) }}</span>
          </div>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="always" class="stat-item" :class="levelClass(mem)">
          <i class="el-icon-c-scale-to-original stat-icon"></i>
          <div class="stat-body">
            <span class="stat-value">{{ $t('stats.mem') }}: <span class="stat-value-num">{{ pctText(memPct) }}</span></span>
            <span class="stat-sub">{{ memSub }}</span>
          </div>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="always" class="stat-item" :class="levelClass(disk)">
          <i class="el-icon-coin stat-icon"></i>
          <div class="stat-body">
            <span class="stat-value">{{ $t('stats.disk') }}: <span class="stat-value-num">{{ pctText(diskPct) }}</span></span>
            <span class="stat-sub">{{ diskSub }}</span>
          </div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script>
import { EventBus } from "components/app/event-bus";
import { formatBytes, parsePct } from "../../utils/api";

export default {
  name: "Stat",
  data() {
    return {};
  },
  computed: {
    stats() {
      return this.$store.state.system.stats || {};
    },
    loading() {
      return !!this.$store.state.system.loading;
    },
    hasStats() {
      return !!this.$store.state.system.stats;
    },
    error() {
      return this.$store.state.system.error || "";
    },
    cpu() {
      return this.stats.cpu || {};
    },
    mem() {
      return this.stats.mem || this.stats.memory || {};
    },
    disk() {
      return this.stats.disk || {};
    },
    capacity() {
      return this.stats.capacity || {};
    },
    filesText() {
      const v = this.stats.rtsp;
      return v === undefined || v === null ? "—" : v;
    },
    tagsText() {
      const v = this.stats.tags;
      return v === undefined || v === null ? "—" : v;
    },
    ffLive() {
      const v = this.capacity.live_instances;
      if (v !== undefined && v !== null) return v;
      return this.stats.ffserver_live !== undefined ? this.stats.ffserver_live : null;
    },
    ffMax() {
      const v = this.capacity.max_instances;
      if (v !== undefined && v !== null) return v;
      return this.stats.ffserver_all !== undefined ? this.stats.ffserver_all : null;
    },
    ffText() {
      if (this.ffLive === null && this.ffMax === null) return "—";
      return (this.ffLive === null ? "—" : this.ffLive) + "/" + (this.ffMax === null ? "—" : this.ffMax);
    },
    capacitySub() {
      if (!this.hasStats) return this.error && !this.loading ? this.$t('stats.unavailable') : this.$t('stats.loading');
      const used = this.capacity.used;
      const max = this.capacity.max;
      const pending = Number(this.capacity.pending) || 0;
      let text = "";
      if (used !== undefined && max !== undefined) text = this.$t('stats.streams') + " " + used + "/" + max;
      if (pending > 0) text += (text ? " · " : "") + pending + " " + this.$t('stats.pending');
      if (!text && this.capacity.full) text = this.$t('stats.capacityFull');
      return text;
    },
    cpuPct() {
      return this.pctOf(this.cpu, this.stats.cpu_usage);
    },
    memPct() {
      return this.pctOf(this.mem, this.stats.mem_usage);
    },
    diskPct() {
      return this.pctOf(this.disk, this.stats.disk_usage);
    },
    memSub() {
      const used = Number(this.mem.used_bytes);
      const total = Number(this.mem.total_bytes);
      if (this.mem.used_bytes !== undefined && this.mem.total_bytes !== undefined && isFinite(used) && isFinite(total) && total > 0) {
        return formatBytes(used) + " / " + formatBytes(total);
      }
      if (this.stats.mem_used && this.stats.mem_total) {
        return this.stats.mem_used + " / " + this.stats.mem_total;
      }
      return this.thresholdSub(this.mem);
    },
    diskSub() {
      const used = Number(this.disk.used_bytes);
      const total = Number(this.disk.total_bytes);
      if (this.disk.used_bytes !== undefined && this.disk.total_bytes !== undefined && isFinite(used) && isFinite(total) && total > 0) {
        return formatBytes(used) + " / " + formatBytes(total) + (this.disk.mount ? " (" + this.disk.mount + ")" : "");
      }
      return this.thresholdSub(this.disk);
    },
    capacityClass() {
      const level = this.capacity.level || (this.capacity.full ? "critical" : "");
      return this.levelClass({ level: level });
    },
  },
  mounted() {
    if (this.$store.state.token && !this.hasStats) {
      this.$store.dispatch("fetchStats").catch(() => {});
    }
  },
  methods: {
    emitChangeComponent(index) {
      EventBus.$emit("change-component", index);
    },
    go(path) {
      if (this.$route.path !== path) this.$router.push(path).catch(() => {});
    },
    pctOf(block, legacy) {
      if (block && typeof block.usage_pct === "number" && isFinite(block.usage_pct)) {
        return block.usage_pct;
      }
      return parsePct(legacy);
    },
    pctText(value) {
      if (value === null || value === undefined || !isFinite(Number(value))) return "—";
      const n = Number(value);
      return (Math.round(n * 10) / 10).toFixed(Math.round(n * 10) % 10 === 0 ? 0 : 1) + "%";
    },
    levelClass(block) {
      const level = block && block.level;
      if (level === "critical") return "stat-crit";
      if (level === "warning" || level === "warn") return "stat-warn";
      return "";
    },
    thresholdSub(block) {
      if (!block) return "";
      const warn = block.warn_pct;
      const crit = block.crit_pct;
      if (warn === undefined && crit === undefined) return "";
      return this.$t('stats.warn') + " " + (warn === undefined ? "—" : warn) + "% · " + this.$t('stats.crit') + " " + (crit === undefined ? "—" : crit) + "%";
    },
  },
};
</script>

<style scoped>
.stat-container {
  padding-bottom: 20px;
}
.stat-item {
  border-radius: 10px;
  display: flex;
  justify-content: center;
  align-items: center;
  min-height: 64px;
}
.stat-item.clickable {
  cursor: pointer;
}
.stat-item:hover {
  background-color: #7ec699;
  border: #3c763d 1px solid;
  color: white;
}
.stat-item:hover .stat-sub {
  color: #f0fff0;
}
.stat-item.stat-warn {
  border-left: 4px solid #e6a23c;
}
.stat-item.stat-crit {
  border-left: 4px solid #f56c6c;
  background-color: #fef0f0;
}
.stat-item.stat-crit:hover {
  background-color: #fde2e2;
  color: #c45656;
}
.stat-value {
  font-family: "Tsukimi Rounded", serif;
  font-style: normal;
}
.stat-value-num {
  font-weight: 900;
}
.stat-body {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  line-height: 1.25;
}
.stat-sub {
  color: #909399;
  font-size: 11px;
  margin-top: 2px;
  white-space: nowrap;
}
.stat-icon {
  color: #67b168;
  font-weight: 900;
  font-size: large;
  margin-right: 8px;
}
</style>
