<template>
  <div class="user-menu">
    <el-dropdown class="avatar-container" trigger="click">
      <div class="avatar-initials" :title="displayName" :aria-label="displayName">
        {{ initials }}
      </div>
      <template #dropdown>
      <el-dropdown-menu class="dropdown-menu">
        <div class="username">
          <span class="user-name">{{ $t('用户：{0}', [displayName]) }}</span>
          <el-tag v-if="isAdmin" size="small" type="success" effect="plain" class="role-tag">
            {{ $t('account.admin') }}
          </el-tag>
          <el-tag v-else size="small" type="info" effect="plain" class="role-tag">
            {{ $t('account.user') }}
          </el-tag>
        </div>
        <el-dropdown-item divided>
          <div class="menu-row" @click="openPassword">
            <i class="fas fa-key"></i> {{ $t('account.changePassword') }}
          </div>
        </el-dropdown-item>
        <el-dropdown-item>
          <div class="menu-row" @click="logout">
            <i class="fas fa-power-off"></i> {{ $t('account.logout') }}
          </div>
        </el-dropdown-item>
      </el-dropdown-menu>
      </template>
    </el-dropdown>

    <el-dialog
      :title="$t('account.dialogTitle')"
      v-model="pwdVisible"
      width="440px"
      :close-on-click-modal="false"
      custom-class="password-dialog"
      @closed="resetPasswordForm"
    >
      <el-alert
        v-if="pwdError"
        type="error"
        :title="pwdError"
        :closable="false"
        show-icon
        class="mb"
      />
      <el-form
        ref="pwdForm"
        :model="pwd"
        :rules="pwdRules"
        label-position="top"
        size="small"
        @submit.prevent="submitPassword"
      >
        <el-form-item :label="$t('account.currentPassword')" prop="current_password">
          <el-input
            v-model="pwd.current_password"
            type="password"
            autocomplete="current-password"
            :placeholder="$t('account.placeholderCurrent')"
          ></el-input>
        </el-form-item>
        <el-form-item :label="$t('account.newPassword')" prop="new_password">
          <el-input
            v-model="pwd.new_password"
            type="password"
            autocomplete="new-password"
            :placeholder="$t('account.placeholderNew')"
          ></el-input>
          <div class="muted small">{{ $t('account.passwordHint') }}</div>
        </el-form-item>
        <el-form-item :label="$t('account.confirmPassword')" prop="confirm">
          <el-input
            v-model="pwd.confirm"
            type="password"
            autocomplete="new-password"
            :placeholder="$t('account.placeholderConfirm')"
          ></el-input>
        </el-form-item>
      </el-form>
      <template #footer><div class="dialog-footer">
        <el-button size="small" @click="pwdVisible = false">{{ $t('common.cancel') }}</el-button>
        <el-button type="primary" size="small" :loading="saving" @click="submitPassword">
          {{ $t('account.savePassword') }}
        </el-button>
      </div></template>
    </el-dialog>
  </div>
</template>

<script>
import { apiError, errorMessage, unwrap } from "../../utils/api";

export default {
  data() {
    const minLen = 8;
    const validateNew = (rule, value, callback) => {
      if (!value) return callback(new Error(this.$t('account.newRequired')));
      if (String(value).length < minLen) return callback(new Error(this.$t('account.minLength')));
      if (String(value).length > 256) return callback(new Error(this.$t('account.maxLength')));
      return callback();
    };
    const validateConfirm = (rule, value, callback) => {
      if (!value) return callback(new Error(this.$t('account.confirmRequired')));
      if (value !== this.pwd.new_password) return callback(new Error(this.$t('account.mismatch')));
      return callback();
    };
    return {
      pwdVisible: false,
      saving: false,
      pwdError: "",
      pwd: { current_password: "", new_password: "", confirm: "" },
      pwdRules: {
        current_password: [
          {
            validator: (rule, value, callback) => {
              if (!value) return callback(new Error(this.$t('account.currentRequired')));
              return callback();
            },
            trigger: "blur",
          },
        ],
        new_password: [{ validator: validateNew, trigger: "blur" }],
        confirm: [{ validator: validateConfirm, trigger: "blur" }],
      },
    };
  },
  computed: {
    user() {
      return this.$store.state.user || null;
    },
    isAdmin() {
      return this.$store.getters.isAdmin;
    },
    displayName() {
      return this.user && this.user.name ? this.user.name : "—";
    },
    initials() {
      const name = String(this.displayName || "").trim();
      if (!name || name === "—") return "?";
      const parts = name.split(/[\s._-]+/).filter(Boolean);
      if (parts.length >= 2) return (parts[0].charAt(0) + parts[1].charAt(0)).toUpperCase();
      const chars = Array.from(name);
      return chars.slice(0, 2).join("").toUpperCase();
    },
  },
  methods: {
    openPassword() {
      this.pwdError = "";
      this.pwd = { current_password: "", new_password: "", confirm: "" };
      this.pwdVisible = true;
      this.$nextTick(() => {
        if (this.$refs.pwdForm) this.$refs.pwdForm.clearValidate();
      });
    },
    resetPasswordForm() {
      this.pwd = { current_password: "", new_password: "", confirm: "" };
      this.pwdError = "";
      if (this.$refs.pwdForm) this.$refs.pwdForm.clearValidate();
    },
    submitPassword() {
      if (this.saving) return;
      this.$refs.pwdForm.validate((valid) => {
        if (!valid) return;
        this.saving = true;
        this.pwdError = "";
        this.$axios
          .post("me/password", {
            current_password: this.pwd.current_password,
            new_password: this.pwd.new_password,
          })
          .then((res) => {
            const d = unwrap(res.data || {});
            const cur = this.user || {};
            const fresh = d.user || {};
            const user = {
              name: fresh.name || fresh.username || cur.name || "",
              admin: fresh.admin !== undefined ? !!fresh.admin : !!cur.admin,
            };
            if (d.token) {
              this.$store.commit("set_token", { token: d.token, user: user });
            } else if (d.user) {
              this.$store.commit("set_token", {
                token: this.$store.state.token,
                user: user,
              });
            }
            this.$Message.success(this.$t('account.updated'));
            this.pwdVisible = false;
          })
          .catch((error) => {
            const e = apiError(error);
            if (e.code === "invalid_password" || e.code === "invalid_current_password") {
              this.pwdError = this.$t('account.wrongCurrent');
            } else if (e.errors && e.errors.length) {
              this.pwdError = e.errors.map((x) => x.msg).filter(Boolean).join(" ");
            } else {
              this.pwdError = errorMessage(e, this.$t('account.failed'));
            }
          })
          .then(() => {
            this.saving = false;
          });
      });
    },
    logout() {
      const token = localStorage.getItem("token");
      if (token) {
        // Explicit header: the local token is cleared immediately below, and the
        // request interceptor only reads localStorage. This lets the server
        // revoke the jti without delaying the UI.
        this.$axios
          .post("logout", {}, { headers: { Authorization: "Bearer " + token } })
          .catch(() => {});
      }
      this.$store.commit("del_token");
      this.$Message.success(this.$t('登出成功'));
      this.$router.replace("/login").catch(() => {});
    },
  },
};
</script>

<style scoped>
.user-menu {
  display: inline-block;
}
.avatar-container {
  cursor: pointer;
}
.avatar-initials {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: var(--sf-surface-2);
  color: var(--sf-ink);
  font-weight: 500;
  font-size: 12px;
  line-height: 30px;
  text-align: center;
  user-select: none;
  letter-spacing: 0.3px;
  border: 1px solid var(--sf-border-strong);
  box-sizing: border-box;
}
.dropdown-menu {
  min-width: 190px;
}
.dropdown-menu * {
  font-size: small;
}
.username {
  padding: 4px 16px 8px;
  font-weight: 500;
  color: var(--sf-ink);
  white-space: nowrap;
}
.role-tag {
  margin-left: 6px;
}
.menu-row {
  cursor: pointer;
  min-width: 150px;
}
.mb {
  margin-bottom: 10px;
}
.muted {
  color: var(--sf-text-secondary);
}
.small {
  font-size: 11px;
  line-height: 1.5;
  margin-top: 2px;
}
</style>
