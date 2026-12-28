<template>
  <div class="auth-page">
    <el-card class="auth-card">
      <LanguageSelector class="language-select"></LanguageSelector>
      <div class="auth-brand">
        <span class="auth-brand-mark"><i class="fas fa-satellite-dish"></i></span>
        <span>SeaStar</span>
      </div>
      <h2>{{ $t('auth.register.title') }}</h2>
      <p class="auth-sub">{{ $t('auth.register.subtitle') }}</p>
      <el-form
        class="auth-form"
        :model="model"
        :rules="rules"
        ref="form"
        @submit.prevent="handleSubmit('form')"
      >
        <el-form-item prop="username">
          <el-input
            v-model="model.username"
            :placeholder="$t('auth.register.usernamePlaceholder')"
            autocomplete="username"
            :aria-label="$t('auth.register.username')"
          ><template #prefix><i class="fas fa-user"></i></template></el-input>
        </el-form-item>
        <el-form-item prop="password">
          <el-input
            v-model="model.password"
            :placeholder="$t('auth.register.passwordPlaceholder')"
            type="password"
            autocomplete="new-password"
            :aria-label="$t('auth.register.password')"
          ><template #prefix><i class="fas fa-lock"></i></template></el-input>
        </el-form-item>
        <el-form-item prop="confirm">
          <el-input
            v-model="model.confirm"
            :placeholder="$t('auth.register.confirmPlaceholder')"
            type="password"
            autocomplete="new-password"
            :aria-label="$t('auth.register.confirmPassword')"
          ><template #prefix><i class="fas fa-lock"></i></template></el-input>
        </el-form-item>
        <div class="auth-hint">{{ $t('auth.register.hint') }}</div>
        <el-alert
          v-if="error"
          type="error"
          :title="error"
          :closable="false"
          show-icon
          class="auth-error"
        ></el-alert>
        <el-form-item>
          <el-button
            :loading="loading"
            class="auth-button"
            type="primary"
            native-type="submit"
            block
          >{{ $t('auth.register.submit') }}</el-button>
        </el-form-item>
      </el-form>
      <div class="auth-links">
        <router-link to="/login">{{ $t('auth.register.haveAccount') }}</router-link>
      </div>
    </el-card>
  </div>
</template>

<script>
import LanguageSelector from "../LangSelect.vue";
import { errorMessage, apiError } from "../../utils/api";

export default {
  name: "Register",
  components: { LanguageSelector },
  data() {
    return {
      model: { username: "", password: "", confirm: "" },
      loading: false,
      error: "",
    };
  },
  computed: {
    rules() {
      const validateConfirm = (rule, value, callback) => {
        if (!value) callback(new Error(this.$t("auth.register.confirmRequired")));
        else if (value !== this.model.password) callback(new Error(this.$t("auth.register.mismatch")));
        else callback();
      };
      return {
        username: [
          { required: true, message: this.$t("auth.register.usernameRequired"), trigger: "blur" },
        ],
        password: [
          { required: true, message: this.$t("auth.register.passwordRequired"), trigger: "blur" },
          { min: 8, message: this.$t("auth.register.passwordMin"), trigger: "blur" },
        ],
        confirm: [{ validator: validateConfirm, trigger: "blur" }],
      };
    },
  },
  methods: {
    handleSubmit(name) {
      this.$refs[name].validate((valid) => {
        if (!valid || this.loading) return;
        this.loading = true;
        this.error = "";
        this.$axios
          .post("register", {
            username: (this.model.username || "").trim(),
            password: this.model.password,
          })
          .then((response) => {
            const body = response.data || {};
            const payload = body.data || {};
            if (!payload.token) {
              this.error = this.$t("auth.register.failed");
              return;
            }
            this.$store.commit("set_token", {
              token: payload.token,
              user: {
                name: payload.username || this.model.username,
                admin: !!payload.admin,
              },
            });
            this.$Message.success(this.$t("auth.register.success"));
            this.$router.replace({ path: "/vms" }).catch(() => {});
          })
          .catch((error) => {
            const e = apiError(error);
            if (e.code === "already_exists") this.error = this.$t("auth.register.exists");
            else if (e.code === "registration_disabled") this.error = this.$t("auth.register.disabled");
            else if (e.errors && e.errors.length) {
              this.error = this.$t("auth.register.usernameInvalid");
            } else this.error = errorMessage(e, this.$t("auth.register.failed"));
          })
          .then(() => {
            this.loading = false;
          });
      });
    },
  },
};
</script>

<style scoped>
.auth-page {
  flex: 1;
  display: flex;
  justify-content: center;
  align-items: center;
  min-height: 70vh;
  padding: 24px 12px;
}
.auth-card {
  width: 400px;
  max-width: 100%;
}
.auth-brand {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 700;
  color: var(--sf-brand);
  margin-bottom: 12px;
}
.auth-brand-mark {
  width: 30px;
  height: 30px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background: var(--sf-brand-soft);
}
.auth-card h2 {
  margin: 0 0 4px;
  font-size: 20px;
  color: var(--sf-text);
}
.auth-sub {
  margin: 0 0 16px;
  font-size: 13px;
  color: var(--sf-text-secondary);
}
.auth-form :deep(.el-input__prefix) {
  color: var(--sf-text-muted);
}
.auth-hint {
  font-size: 12px;
  color: var(--sf-text-muted);
  line-height: 1.5;
  margin: -4px 0 12px;
}
.auth-error {
  margin-bottom: 12px;
}
.auth-button {
  width: 100%;
  margin-top: 4px;
}
.auth-links {
  margin-top: 12px;
  text-align: center;
  font-size: 13px;
}
.auth-links a {
  color: var(--sf-brand);
  text-decoration: none;
}
.auth-links a:hover {
  text-decoration: underline;
}
.language-select {
  float: right;
}
</style>
