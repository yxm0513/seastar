<template>
  <div class="login">
    <div class="login-aside">
      <div class="login-brand">
        <span class="login-brand-mark"><i class="fas fa-satellite-dish"></i></span>
        <span>
          <span class="login-brand-name">Streamify</span>
          <span class="login-brand-sub">RTSP STREAMING CONSOLE</span>
        </span>
      </div>
      <div class="login-hero">
        <h1>Manage video files.<br />Stream RTSP at scale.</h1>
        <p>
          A unified console for media scanning, tag management, live stream
          orchestration and real-time service monitoring.
        </p>
        <div class="login-features">
          <div><i class="fas fa-check-circle"></i> Centralized RTSP endpoints</div>
          <div><i class="fas fa-check-circle"></i> Automated media discovery</div>
          <div><i class="fas fa-check-circle"></i> Live service health metrics</div>
        </div>
      </div>
      <div class="login-aside-footer">Streamify v3.0 · Local Deployment</div>
    </div>

    <div class="login-panel">
      <div class="login-panel-top">
        <LanguageSelector class="language-select"></LanguageSelector>
      </div>
      <div class="login-card">
        <div class="login-card-icon"><i class="fas fa-lock"></i></div>
        <h2>{{ $t('登录') }}</h2>
        <p class="login-subtitle">Sign in to your streaming console</p>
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
              size="large"
            >
              <template #prefix><i class="fas fa-user"></i></template>
            </el-input>
          </el-form-item>
          <el-form-item prop="password">
            <el-input
              v-model="model.password"
              :placeholder="$t('密码')"
              type="password"
              size="large"
              @keyup.enter="handleSubmit('form')"
            >
              <template #prefix><i class="fas fa-lock"></i></template>
            </el-input>
          </el-form-item>
          <el-form-item>
            <el-button
              :loading="loading"
              class="login-button"
              type="primary"
              native-type="submit"
              size="medium"
              >{{ $t('登录') }}</el-button
            >
          </el-form-item>
        </el-form>
      </div>
    </div>
  </div>
</template>

<script>
import i18n from '../../lang/index'

import LanguageSelector from "../LangSelect.vue";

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
      rules: {
        username: [
          {
            required: true,
            message: i18n.t('需要用户名'),
            trigger: "blur",
          },
          {
            min: 4,
            message: i18n.t('用户名需要大于 4 字符'),
            trigger: "blur",
          },
        ],
        password: [
          { required: true, message: i18n.t('密码是必须项'), trigger: "blur" },
          {
            min: 4,
            message: i18n.t('密码需要大于 4 字符'),
            trigger: "blur",
          },
        ],
      },
    };
  },
  methods: {
    handleSubmit(name) {
      this.$refs[name].validate((valid) => {
        if (valid) {
          let data = {
            username: this.model.username,
            password: this.model.password,
          };
          this.$axios
            .post("login", data)
            .then((response) => {
              let token = response.data.data.token;
              let user = data.username;
              if (token) {
                this.$Message.success(i18n.t('登录成功'));
                this.$store.commit("set_token", { token, user });
                this.$router.push("/vms");
              } else {
                this.$Message.error(i18n.t('登录失败'));
                this.$router.push("/login");
              }
            })
            .catch((error) => {
              this.$Message.error(i18n.t('登录失败'));
            });
        } else {
          this.$Message.error(i18n.t('表单验证失败!'));
        }
      });
    },
  },
};
</script>

<style scoped>
.login {
  min-height: 100vh;
  display: flex;
  background: var(--sf-surface);
}

.login-aside {
  width: 46%;
  background: radial-gradient(circle at 20% 20%, #1e3a8a 0%, #0f172a 60%);
  color: #f8fafc;
  padding: 36px 48px;
  display: flex;
  flex-direction: column;
  position: relative;
  overflow: hidden;
}
.login-aside::after {
  content: '';
  position: absolute;
  width: 460px;
  height: 460px;
  border-radius: 50%;
  right: -180px;
  bottom: -220px;
  background: radial-gradient(circle, rgba(13, 148, 136, 0.32), transparent 70%);
}

.login-brand {
  display: flex;
  align-items: center;
  gap: 12px;
  z-index: 1;
}
.login-brand-mark {
  width: 40px;
  height: 40px;
  border-radius: 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #2563eb, #0d9488);
  font-size: 19px;
  box-shadow: 0 4px 14px rgba(37, 99, 235, 0.4);
}
.login-brand-name {
  display: block;
  font-size: 18px;
  font-weight: 700;
  letter-spacing: -0.02em;
}
.login-brand-sub {
  display: block;
  font-size: 9px;
  font-weight: 600;
  letter-spacing: 0.14em;
  color: #94a3b8;
  margin-top: 3px;
}

.login-hero {
  margin: auto 0;
  z-index: 1;
  max-width: 440px;
}
.login-hero h1 {
  font-size: 34px;
  line-height: 1.25;
  letter-spacing: -0.03em;
  margin: 0 0 18px;
  font-weight: 700;
}
.login-hero p {
  color: #94a3b8;
  font-size: 14px;
  line-height: 1.75;
  margin: 0 0 32px;
}
.login-features {
  display: flex;
  flex-direction: column;
  gap: 12px;
  font-size: 13px;
  color: #cbd5e1;
}
.login-features i {
  color: #2dd4bf;
  margin-right: 10px;
}
.login-aside-footer {
  z-index: 1;
  font-size: 11px;
  font-family: var(--sf-font-mono);
  color: #64748b;
}

.login-panel {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 32px;
  position: relative;
}
.login-panel-top {
  position: absolute;
  top: 24px;
  right: 28px;
}
.login-card {
  width: 100%;
  max-width: 380px;
  text-align: center;
}
.login-card-icon {
  width: 52px;
  height: 52px;
  margin: 0 auto 20px;
  border-radius: 14px;
  background: var(--sf-brand-soft);
  color: var(--sf-brand);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 20px;
}
.login-card h2 {
  margin: 0 0 6px;
  font-size: 24px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--sf-text);
}
.login-subtitle {
  margin: 0 0 28px;
  color: var(--sf-text-secondary);
  font-size: 13px;
}
.login-form {
  text-align: left;
}
.login-form >>> .el-input__inner {
  height: 44px;
  font-size: 14px;
}
.login-form >>> .el-input__prefix {
  left: 4px;
  display: flex;
  align-items: center;
  color: var(--sf-text-muted);
}
.login-form >>> .el-input__icon {
  width: 38px;
  line-height: 44px;
}
.login-form >>> .el-input input {
  padding-left: 38px;
}
.login-button {
  width: 100%;
  height: 44px;
  margin-top: 8px;
  font-size: 14px;
  font-weight: 600;
  border-radius: var(--sf-radius);
  box-shadow: 0 4px 12px rgba(37, 99, 235, 0.22);
}

@media (max-width: 820px) {
  .login-aside {
    display: none;
  }
}
</style>
