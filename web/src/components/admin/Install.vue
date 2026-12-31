<template>
  <div class="install-page">
    <el-steps :active="activeStep" finish-status="success" align-center>
      <el-step :title="$t('install.stepAdmin')"></el-step>
      <el-step :title="$t('install.stepNetwork')"></el-step>
      <el-step :title="$t('install.stepFinish')"></el-step>
    </el-steps>

    <div class="content">
      <el-alert
        v-if="error"
        type="error"
        :title="error"
        :closable="false"
        show-icon
        class="mb"
      />

      <!-- Step 0: administrator (setup token) -->
      <el-card v-if="activeStep === 0" class="step-card" v-loading="loading">
        <div v-if="adminExists">
          <h4>{{ $t('install.adminExistsTitle') }}</h4>
          <p class="muted">
            {{ $t('install.adminExistsBody') }}
          </p>
          <el-button type="primary" @click="goLogin">{{ $t('install.goSignIn') }}</el-button>
        </div>
        <el-form
          v-else
          ref="adminForm"
          :model="adduser"
          :rules="addRules"
          label-position="top"
          size="small"
          @submit.prevent="submitAdmin"
        >
          <h4>{{ $t('install.createTitle') }}</h4>
          <p class="muted">
            {{ $t('install.createHelp') }}
          </p>
          <el-form-item v-if="setupTokenRequired" :label="$t('install.setupToken')" prop="setupToken">
            <el-input
              v-model="setupToken"
              size="small"
              autocomplete="off"
              :placeholder="$t('install.setupTokenPlaceholder')"
              clearable
            ></el-input>
          </el-form-item>
          <el-form-item :label="$t('install.username')" prop="username">
            <el-input v-model="adduser.username" size="small" autocomplete="username" placeholder="admin"></el-input>
          </el-form-item>
          <el-form-item :label="$t('install.password')" prop="password">
            <el-input
              v-model="adduser.password"
              size="small"
              type="password"
              autocomplete="new-password"
              :placeholder="$t('install.passwordPlaceholder')"
            ></el-input>
          </el-form-item>
          <el-form-item :label="$t('install.confirmPassword')" prop="confirm">
            <el-input
              v-model="adduser.confirm"
              size="small"
              type="password"
              autocomplete="new-password"
            ></el-input>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="submitting" native-type="submit">
              {{ $t('install.createContinue') }}
            </el-button>
          </el-form-item>
        </el-form>
      </el-card>

      <!-- Step 1: network -->
      <el-card v-if="activeStep === 1" class="step-card">
        <h4>{{ $t('install.networkTitle') }}</h4>
        <p class="muted">
          {{ $t('install.networkHelp') }}
        </p>
        <el-form
          ref="networkForm"
          :model="sysinfo"
          :rules="networkRules"
          label-position="top"
          size="small"
          @submit.prevent="submitNetwork"
        >
          <el-form-item :label="$t('install.publicIp')" prop="public_ip">
            <HostIpSelect
              v-model="sysinfo.public_ip"
              :placeholder="$t('install.publicIpPlaceholder')"
            />
            <div class="muted small">
              {{ $t('install.publicIpHint') }}
            </div>
          </el-form-item>
          <el-form-item :label="$t('install.firstRtspPort')" prop="rtsp_port_start">
            <el-input-number
              v-model="sysinfo.rtsp_port_start"
              :min="1024"
              :max="65000"
              controls-position="right"
              size="small"
            ></el-input-number>
            <div class="muted small">
              {{ $t('install.firstRtspPortHint') }}
            </div>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="submitting" native-type="submit">
              {{ $t('install.saveContinue') }}
            </el-button>
          </el-form-item>
        </el-form>
      </el-card>

      <!-- Step 2: finish -->
      <el-card v-if="activeStep === 2" class="step-card">
        <h4>{{ $t('install.finishTitle') }}</h4>
        <p class="muted">
          {{ $t('install.finishHelp') }}
        </p>
        <el-button type="primary" :loading="finishing" @click="finishSetup">{{ $t('install.finishButton') }}</el-button>
      </el-card>
    </div>
  </div>
</template>

<script>
import { apiError, errorMessage } from "../../utils/api";
import HostIpSelect from "../HostIpSelect.vue";

export default {
  components: { HostIpSelect },
  name: "Install",
  data() {
    return {
      activeStep: 0,
      loading: true,
      submitting: false,
      finishing: false,
      error: "",
      installed: false,
      setupRequired: true,
      setupTokenRequired: true,
      adminExists: false,
      setupToken: "",
      adduser: { username: "admin", password: "", confirm: "" },
      sysinfo: { public_ip: "127.0.0.1", rtsp_port_start: 9100 },
      revision: null,
      addRules: {
        username: [
          {
            validator: (rule, value, callback) => {
              if (!value || !String(value).trim()) return callback(new Error(this.$t('install.err.usernameRequired')));
              if (String(value).trim().length < 3) return callback(new Error(this.$t('install.err.usernameMin')));
              return callback();
            },
            trigger: "blur",
          },
        ],
        password: [
          {
            validator: (rule, value, callback) => {
              if (!value) return callback(new Error(this.$t('install.err.passwordRequired')));
              if (String(value).length < 8) return callback(new Error(this.$t('auth.passwordMin')));
              return callback();
            },
            trigger: "blur",
          },
        ],
        confirm: [
          {
            validator: (rule, value, callback) => {
              if (!value) return callback(new Error(this.$t('install.err.confirmRequired')));
              if (value !== this.adduser.password) return callback(new Error(this.$t('install.err.mismatch')));
              return callback();
            },
            trigger: "blur",
          },
        ],
      },
      networkRules: {
        public_ip: [
          {
            validator: (rule, value, callback) => {
              const s = String(value || "").trim();
              if (!s) return callback(new Error(this.$t('install.err.ipRequired')));
              if (/[:/\s]/.test(s)) return callback(new Error(this.$t('install.err.ipNoScheme')));
              if (!/^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$/.test(s)) {
                return callback(new Error(this.$t('install.err.ipInvalid')));
              }
              return callback();
            },
            trigger: "blur",
          },
        ],
        rtsp_port_start: [
          {
            validator: (rule, value, callback) => {
              const n = Number(value);
              if (value === "" || value === null || value === undefined || !isFinite(n)) {
                return callback(new Error(this.$t('install.err.portRequired')));
              }
              if (Math.floor(n) !== n) return callback(new Error(this.$t('install.err.portInt')));
              if (n < 1024 || n > 65000) return callback(new Error(this.$t('install.err.portRange')));
              return callback();
            },
            trigger: "change",
          },
        ],
      },
    };
  },
  computed: {
    isAdmin() {
      return this.$store.getters.isAdmin;
    },
  },
  mounted() {
    this.boot();
  },
  methods: {
    installError(error) {
      const e = apiError(error);
      const msg = (e.message || "").toLowerCase();
      if (
        e.status === 401 ||
        e.status === 403 ||
        e.code === "invalid_setup_token" ||
        /setup[_ ]?token/.test(msg)
      ) {
        let msg = this.$t('install.authFailed');
        if (e.message) msg += " " + this.$t('install.serverSaid', [String(e.message)]);
        return msg;
      }
      if (e.errors && e.errors.length) {
        return e.errors.map((x) => x.msg).filter(Boolean).join(" ") || errorMessage(e);
      }
      return errorMessage(e, this.$t('install.requestFailed'));
    },
    async boot() {
      this.loading = true;
      this.error = "";
      let info = null;
      try {
        info = await this.$store.dispatch("fetchInstalled", true);
      } catch (e) {
        info = this.$store.state.install;
      }
      info = info || {};
      this.installed = !!info.installed;
      this.setupRequired = !!info.setupRequired;
      this.setupTokenRequired = info.setupTokenRequired !== false;
      if (this.installed) {
        this.loading = false;
        this.$router.replace(this.$store.state.token ? "/" : "/login").catch(() => {});
        return;
      }
      if (this.setupRequired) {
        // Fresh install: create the first administrator with the setup token.
        this.activeStep = 0;
        this.adminExists = false;
      } else if (this.$store.state.token && this.isAdmin) {
        // Administrator exists and we are signed in: resume at the remaining steps.
        this.activeStep = 1;
        await this.loadSettings();
      } else {
        this.activeStep = 0;
        this.adminExists = true;
      }
      this.loading = false;
    },
    async loadSettings() {
      try {
        const res = await this.$axios.get("settings");
        const body = res.data || {};
        const d = body.data !== undefined ? body.data : body;
        const values = d.values || {};
        if (typeof values["network.public_ip"] === "string" && values["network.public_ip"]) {
          this.sysinfo.public_ip = values["network.public_ip"];
        }
        if (values["network.rtsp_port_start"] !== undefined) {
          this.sysinfo.rtsp_port_start = Number(values["network.rtsp_port_start"]) || 9100;
        }
        if (d.revision !== undefined) this.revision = d.revision;
      } catch (e) {
        // Non-fatal: the user can still enter values manually.
      }
    },
    submitAdmin() {
      if (this.submitting) return;
      this.error = "";
      if (this.setupTokenRequired && !String(this.setupToken || "").trim()) {
        this.error = this.$t('install.setupTokenRequired');
        return;
      }
      this.$refs.adminForm.validate((valid) => {
        if (!valid) return;
        this.submitting = true;
        const body = {
          install: true,
          username: this.adduser.username.trim(),
          password: this.adduser.password,
        };
        if (String(this.setupToken || "").trim()) {
          body.setup_token = this.setupToken.trim();
        }
        this.$axios
          .post("user", body)
          .then(async (res) => {
            const rb = res.data || {};
            const d = rb.data || rb || {};
            if (!d.token) {
              throw new Error(this.$t('install.tokenMissing'));
            }
            this.$store.commit("set_token", {
              token: d.token,
              user: {
                name: d.username || d.name || body.username,
                admin: d.admin !== false,
              },
            });
            this.$Message.success(this.$t('install.adminCreated'));
            this.activeStep = 1;
            await this.loadSettings();
          })
          .catch((error) => {
            this.error = this.installError(error);
          })
          .then(() => {
            this.submitting = false;
          });
      });
    },
    submitNetwork() {
      if (this.submitting) return;
      this.error = "";
      this.$refs.networkForm.validate((valid) => {
        if (!valid) return;
        this.submitting = true;
        const payload = {
          values: {
            "network.public_ip": String(this.sysinfo.public_ip || "").trim(),
            "network.rtsp_port_start": Number(this.sysinfo.rtsp_port_start),
          },
        };
        if (this.revision !== null && this.revision !== undefined) {
          payload.revision = this.revision;
        }
        this.$axios
          .put("settings", payload)
          .then((res) => {
            const body = res.data || {};
            const d = body.data !== undefined ? body.data : body;
            if (d.revision !== undefined) this.revision = d.revision;
            this.$Message.success(this.$t('install.networkSaved'));
            this.activeStep = 2;
          })
          .catch((error) => {
            this.error = this.installError(error);
          })
          .then(() => {
            this.submitting = false;
          });
      });
    },
    finishSetup() {
      if (this.finishing) return;
      this.error = "";
      this.finishing = true;
      this.$axios
        .post("finish", {})
        .then(async () => {
          this.$store.commit("set_install_state", {
            loaded: true,
            installed: true,
            setupRequired: false,
          });
          this.$Message.success(this.$t('install.complete'));
          const target = this.$store.state.token ? "/" : "/login";
          this.$router.replace(target).catch(() => {});
        })
        .catch((error) => {
          this.error = this.installError(error);
        })
        .then(() => {
          this.finishing = false;
        });
    },
    goLogin() {
      this.$router.push("/login").catch(() => {});
    },
  },
};
</script>

<style scoped>
.install-page {
  padding: 20px 0;
}
.content {
  width: 66%;
  margin: 24px auto 0;
}
.step-card {
  padding: 6px 8px 12px;
}
.mb {
  margin-bottom: 12px;
}
.muted {
  color: var(--sf-text-secondary);
  font-size: 12px;
  line-height: 1.6;
}
.small {
  font-size: 11px;
  margin-top: 4px;
}
h4 {
  margin: 6px 0 8px;
}
code {
  background: var(--sf-surface-2);
  padding: 1px 4px;
  border-radius: 3px;
}
@media (max-width: 640px) {
  .install-page {
    padding: 12px 0;
  }
  .content {
    width: 100%;
    margin-top: 16px;
  }
  .step-card {
    padding: 4px 2px 10px;
  }
}
</style>
