<template>
  <div class="login">
    <el-card class="login-card">
      <LanguageSelector class="language-select"></LanguageSelector>
      <div class="auth-brand">
        <span class="auth-brand-mark"><i class="fas fa-satellite-dish"></i></span>
        <span>SeaStar</span>
      </div>
      <h2>{{$t('登录')}}</h2>
      <el-alert
        v-if="expired"
        type="warning"
        :title="$t('auth.expired')"
        :closable="false"
        show-icon
        class="login-expired"
      ></el-alert>
      <el-form
        class="login-form"
        :model="model"
        :rules="rules"
        ref="form"
        @submit.prevent="handleSubmit('form')"
      >
        <el-form-item prop="username">
          <el-input
            v-model="model.username"
            :placeholder="$t('用户名')"
            autocomplete="username"
          ><template #prefix><i class="fas fa-user"></i></template></el-input>
        </el-form-item>
        <el-form-item prop="password">
          <el-input
            v-model="model.password"
            :placeholder="$t('密码')"
            type="password"
            autocomplete="current-password"
          ><template #prefix><i class="fas fa-lock"></i></template></el-input>
        </el-form-item>
        <el-alert
          v-if="error"
          type="error"
          :title="error"
          :closable="false"
          show-icon
          class="login-error"
        ></el-alert>
        <el-form-item>
          <el-button
            :loading="loading"
            class="login-button"
            type="primary"
            native-type="submit"
            block
            >{{$t('登录')}}</el-button
          >
        </el-form-item>
      </el-form>
      <div v-if="registrationEnabled" class="login-links">
        <router-link to="/register">{{ $t('auth.register.noAccount') }}</router-link>
      </div>
    </el-card>
  </div>
</template>

<script>
import i18n from '../../lang/index'
import LanguageSelector from "../LangSelect.vue";
import { errorMessage, apiError } from "../../utils/api";

export default {
  name: "login",
  components: {
    LanguageSelector,
  },
  data() {
    return {
      model: {
        username: "",
        password: "",
      },
      loading: false,
      error: "",
      expired: false,
    };
  },
  computed: {
    registrationEnabled() {
      return !!this.$store.state.install.registrationEnabled;
    },
    rules() {
      return {
        username: [
          {
            required: true,
            message: this.$t("auth.register.usernameRequired"),
            trigger: "blur",
          },
        ],
        password: [
          { required: true, message: this.$t("auth.register.passwordRequired"), trigger: "blur" },
        ],
      };
    },
  },
  created() {
    this.expired = !!(this.$route.query && this.$route.query.expired);
  },
  methods: {
    safeRedirect() {
      const r = this.$route.query && this.$route.query.redirect;
      return typeof r === "string" && r.charAt(0) === "/" && r.indexOf("//") !== 0
        ? r
        : "/";
    },
    handleSubmit(name) {
      this.$refs[name].validate((valid) => {
        if (!valid) {
          this.$Message.error(i18n.t('表单验证失败!'));
          return;
        }
        if (this.loading) return;
        this.loading = true;
        this.error = "";
        const username = (this.model.username || "").trim();
        const data = {
          username: username,
          password: this.model.password,
        };
        this.$axios
          .post("login", data)
          .then((response) => {
            const body = response.data || {};
            const payload = body.data || body || {};
            const token = payload.token;
            if (!token) {
              this.error = this.$t('auth.noToken');
              return;
            }
            this.$store.commit("set_token", {
              token: token,
              user: {
                name: payload.username || username,
                admin: !!payload.admin,
              },
            });
            this.$Message.success(this.$t('auth.loginSuccess'));
            this.$router.replace(this.safeRedirect()).catch(() => {});
          })
          .catch((error) => {
            const e = apiError(error);
            const headers = (error.response && error.response.headers) || {};
            if (e.status === 429 || e.code === "too_many_attempts") {
              const d = e.data || {};
              const retry =
                d.retry_after_s || d.retry_after || headers["retry-after"] || 60;
              this.error = this.$t('auth.tooManyAttempts', [String(retry)]);
            } else if (
              e.status === 401 ||
              e.code === "unauthenticated" ||
              e.code === "invalid_credentials"
            ) {
              this.error = this.$t('auth.invalid');
            } else {
              this.error = errorMessage(e, this.$t('auth.loginFailed'));
            }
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
.login {
  flex: 1;
  display: flex;
  justify-content: center;
  align-items: center;
  margin-top: 72px;
}
.login-button {
  width: 100%;
  margin-top: 20px;
}
.login-form {
  width: 290px;
}
.login-error,
.login-expired {
  margin-bottom: 10px;
  text-align: left;
}
.login h2 {
  font-family: inherit;
  font-weight: 500;
  font-size: 22px;
  letter-spacing: -0.022em;
  color: #ffffff;
  padding-bottom: 20px;
}
.login .el-card {
  padding-top: 0;
  padding-bottom: 30px;
  width: 360px;
  max-width: calc(100vw - 24px);
  display: flex;
  justify-content: center;
  position: relative;
  background: var(--sf-surface);
  border: 1px solid var(--sf-border);
  border-radius: var(--sf-radius-lg);
}
@media (max-width: 480px) {
  .login {
    margin-top: 32px;
    padding: 0 12px;
    align-items: flex-start;
  }
  .login-form {
    width: 100%;
    max-width: 290px;
  }
}
.login .language-select {
  position: absolute;
  right: 30px;
  top: 1px;
}
.login .language-select select {
  color: var(--sf-mist);
}
.login-links {
  margin-top: 12px;
  text-align: center;
  font-size: 13px;
}
.login-links a {
  color: var(--sf-brand);
  text-decoration: none;
}
.login-links a:hover {
  text-decoration: underline;
}
.auth-brand {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 500;
  font-size: 15px;
  letter-spacing: -0.011em;
  color: #ffffff;
  margin-bottom: 10px;
}
.auth-brand-mark {
  width: 30px;
  height: 30px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background: var(--sf-surface-2);
  border: 1px solid var(--sf-border-strong);
  color: var(--sf-paper);
}
.login .el-button--primary {
  background: var(--sf-lime);
  border-color: var(--sf-lime);
  color: #08090a;
}
.login .el-button--primary:hover,
.login .el-button--primary:focus {
  background: var(--sf-brand-hover);
  border-color: var(--sf-brand-hover);
  color: #08090a;
}
.login .el-input__prefix {
  background: transparent;
  color: var(--sf-fog);
  left: 1px;
  top: 1px;
  height: calc(100% - 2px);
  border-radius: 6px;
}
.login .el-input__prefix .el-input__icon {
  width: 30px;
}
.login .el-input input {
  padding-left: 35px;
}
</style>
