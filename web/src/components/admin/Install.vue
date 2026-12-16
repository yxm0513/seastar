<template>
  <div class="install-page">
    <el-steps :active="activeStep" finish-status="success" align-center>
      <el-step title="Administrator"></el-step>
      <el-step title="Network & RTSP"></el-step>
      <el-step title="Finish"></el-step>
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
          <h4>Administrator already configured</h4>
          <p class="muted">
            An administrator account exists, but setup is not marked finished. Sign in, then reopen
            <code>/install</code> to finish the remaining steps.
          </p>
          <el-button type="primary" @click="goLogin">Go to sign in</el-button>
        </div>
        <el-form
          v-else
          ref="adminForm"
          :model="adduser"
          :rules="addRules"
          label-width="140px"
          size="mini"
          @submit.native.prevent="submitAdmin"
        >
          <h4>Create the first administrator</h4>
          <p class="muted">
            The setup token is printed by the server on first start: environment
            <code>SEASTART_SETUP_TOKEN</code> or file <code>data/setup_token.txt</code> (mode 0600).
            It is required only for this initial account.
          </p>
          <el-form-item v-if="setupTokenRequired" label="Setup token" prop="setupToken">
            <el-input
              v-model="setupToken"
              size="mini"
              autocomplete="off"
              placeholder="Paste the setup token"
              clearable
            ></el-input>
          </el-form-item>
          <el-form-item label="Username" prop="username">
            <el-input v-model="adduser.username" size="mini" autocomplete="username" placeholder="admin"></el-input>
          </el-form-item>
          <el-form-item label="Password" prop="password">
            <el-input
              v-model="adduser.password"
              size="mini"
              type="password"
              autocomplete="new-password"
              placeholder="At least 6 characters"
            ></el-input>
          </el-form-item>
          <el-form-item label="Confirm password" prop="confirm">
            <el-input
              v-model="adduser.confirm"
              size="mini"
              type="password"
              autocomplete="new-password"
            ></el-input>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="submitting" native-type="submit">
              Create administrator &amp; continue
            </el-button>
          </el-form-item>
        </el-form>
      </el-card>

      <!-- Step 1: network -->
      <el-card v-if="activeStep === 1" class="step-card">
        <h4>Network &amp; RTSP</h4>
        <p class="muted">
          These values are saved through <code>PUT /settings</code>. You can change them later in
          Settings; RTSP port changes apply to new engine instances, and public IP changes to newly
          generated URLs.
        </p>
        <el-form
          ref="networkForm"
          :model="sysinfo"
          :rules="networkRules"
          label-width="160px"
          size="mini"
          @submit.native.prevent="submitNetwork"
        >
          <el-form-item label="Public IP / hostname" prop="public_ip">
            <el-input
              v-model="sysinfo.public_ip"
              size="mini"
              placeholder="e.g. 192.168.1.100"
              autocomplete="off"
            ></el-input>
            <div class="muted small">
              Advertised hostname in <code>rtsp://</code> URLs. No scheme, port or path. Use an
              address clients can reach — not 127.0.0.1 in most deployments.
            </div>
          </el-form-item>
          <el-form-item label="First RTSP port" prop="rtsp_port_start">
            <el-input-number
              v-model="sysinfo.rtsp_port_start"
              :min="1024"
              :max="65000"
              controls-position="right"
              size="mini"
            ></el-input-number>
            <div class="muted small">
              Engine instances use consecutive ports starting here (default 9100). Status API ports
              start at 10100 by default.
            </div>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="submitting" native-type="submit">
              Save and continue
            </el-button>
          </el-form-item>
        </el-form>
      </el-card>

      <!-- Step 2: finish -->
      <el-card v-if="activeStep === 2" class="step-card">
        <h4>Finish setup</h4>
        <p class="muted">
          Network settings saved. Mark the installation as finished to lock the setup wizard and
          open the app. You can sign in any time with the administrator account you created.
        </p>
        <el-button type="primary" :loading="finishing" @click="finishSetup">Finish setup</el-button>
      </el-card>
    </div>
  </div>
</template>

<script>
import { apiError, errorMessage } from "../../utils/api";

export default {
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
              if (!value || !String(value).trim()) return callback(new Error("Username is required."));
              if (String(value).trim().length < 3) return callback(new Error("Username must be at least 3 characters."));
              return callback();
            },
            trigger: "blur",
          },
        ],
        password: [
          {
            validator: (rule, value, callback) => {
              if (!value) return callback(new Error("Password is required."));
              if (String(value).length < 6) return callback(new Error("Password must be at least 6 characters."));
              return callback();
            },
            trigger: "blur",
          },
        ],
        confirm: [
          {
            validator: (rule, value, callback) => {
              if (!value) return callback(new Error("Please confirm the password."));
              if (value !== this.adduser.password) return callback(new Error("Passwords do not match."));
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
              if (!s) return callback(new Error("A public IP or hostname is required."));
              if (/[:/\s]/.test(s)) return callback(new Error("Use a hostname or IP only — no scheme, port or path."));
              if (!/^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$/.test(s)) {
                return callback(new Error("Please enter a valid IP address or hostname."));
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
                return callback(new Error("Port is required and must be a number."));
              }
              if (Math.floor(n) !== n) return callback(new Error("Port must be a whole number."));
              if (n < 1024 || n > 65000) return callback(new Error("Port must be between 1024 and 65000."));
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
        return (
          "Setup authentication failed. Check the setup token (SEASTART_SETUP_TOKEN or " +
          "data/setup_token.txt on the server), or sign in if an administrator already exists. " +
          (e.message ? "Server said: " + e.message : "")
        );
      }
      if (e.errors && e.errors.length) {
        return e.errors.map((x) => x.msg).filter(Boolean).join(" ") || errorMessage(e);
      }
      return errorMessage(e, "Request failed.");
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
        this.error = "The setup token is required for the initial administrator account.";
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
              throw new Error("The server did not return a session token.");
            }
            this.$store.commit("set_token", {
              token: d.token,
              user: {
                name: d.username || d.name || body.username,
                admin: d.admin !== false,
              },
            });
            this.$Message.success("Administrator created.");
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
            this.$Message.success("Network settings saved.");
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
          this.$Message.success("Setup complete.");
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
  color: #909399;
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
  background: #f5f7fa;
  padding: 1px 4px;
  border-radius: 3px;
}
</style>
