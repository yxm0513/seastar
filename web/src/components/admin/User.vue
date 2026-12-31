<template>
  <div class="md-container users-page">
    <div class="page-head">
      <div>
        <h3 class="page-title">{{ $t('users.title') }}</h3>
        <div class="muted">{{ $t('users.subtitle') }}</div>
      </div>
      <el-button type="primary" size="small" @click="openAdd">{{ $t('users.addUser') }}</el-button>
    </div>

    <el-alert v-if="loadError" type="error" :title="loadError" :closable="false" show-icon class="mb" />
    <el-alert v-if="actionError && !addVisible && !pwdVisible" type="error" :title="actionError" :closable="false" show-icon class="mb" />

    <el-table :data="users" v-loading="loading" stripe class="users-table">
      <el-table-column prop="id" label="ID" width="52" sortable></el-table-column>
      <el-table-column prop="name" :label="$t('users.username')" min-width="108" sortable></el-table-column>
      <el-table-column :label="$t('users.role')" width="92">
        <template #default="{ row }">
          <el-tag :type="row.admin ? 'success' : 'info'" size="small" effect="plain">
            {{ row.admin ? $t('account.admin') : $t('account.user') }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column :label="$t('users.actions')" min-width="210">
        <template #default="{ row }">
          <div class="row-actions">
            <el-button text size="small" @click="openPassword(row)">
              <i class="fas fa-key"></i> {{ $t('users.passwordBtn') }}
            </el-button>
            <el-button
              v-if="row.name !== currentUserName"
              text
              size="small"
              :class="row.admin ? 'warn-link' : 'ok-link'"
              @click="toggleRole(row)"
            >
              <i :class="row.admin ? 'fas fa-arrow-down' : 'fas fa-arrow-up'"></i>
              {{ row.admin ? $t('users.demote') : $t('users.promote') }}
            </el-button>
            <el-button
              v-if="row.name !== currentUserName"
              text
              size="small"
              class="danger-link"
              @click="removeUser(row)"
            >
              <i class="fas fa-trash"></i> {{ $t('users.deleteBtn') }}
            </el-button>
            <span v-else class="muted self-hint">{{ $t('users.selfHint') }}</span>
          </div>
        </template>
      </el-table-column>
      <template #empty>
        <div v-if="!loadError" class="empty-state">{{ $t('users.empty') }}</div>
      </template>
    </el-table>

    <!-- Add user -->
    <el-dialog
      :title="$t('users.addTitle')"
      :close-on-click-modal="false"
      v-model="addVisible"
      width="460px"
      custom-class="users-dialog"
    >
      <el-alert v-if="actionError" type="error" :title="actionError" :closable="false" show-icon class="mb" />
      <el-alert type="info" :title="$t('users.addInfo')" :closable="false" class="mb" />
      <el-form :model="addForm" :rules="addRules" ref="addForm" label-position="top" size="small" @submit.prevent="submitAdd" @keyup.enter="submitAdd">
        <el-form-item :label="$t('users.username')" prop="username">
          <el-input v-model="addForm.username" autocomplete="off" />
        </el-form-item>
        <el-form-item :label="$t('users.password')" prop="password">
          <el-input v-model="addForm.password" type="password" autocomplete="new-password" />
          <div class="muted small">{{ $t('users.passwordHint') }}</div>
        </el-form-item>
        <el-form-item :label="$t('users.confirm')" prop="confirm">
          <el-input v-model="addForm.confirm" type="password" autocomplete="new-password" />
        </el-form-item>
        <el-form-item :label="$t('users.role')">
          <el-checkbox v-model="addForm.admin">{{ $t('users.adminCheckbox') }}</el-checkbox>
          <div class="muted small">{{ $t('users.adminHint') }}</div>
        </el-form-item>
      </el-form>
      <template #footer><div class="dialog-footer">
        <el-button size="small" @click="addVisible = false">{{ $t('common.cancel') }}</el-button>
        <el-button type="primary" size="small" :loading="submitting" @click="submitAdd">{{ $t('users.createUser') }}</el-button>
      </div></template>
    </el-dialog>

    <!-- Update password -->
    <el-dialog
      :title="$t('users.passwordTitle')"
      :close-on-click-modal="false"
      v-model="pwdVisible"
      width="460px"
      custom-class="users-dialog"
    >
      <el-alert v-if="actionError" type="error" :title="actionError" :closable="false" show-icon class="mb" />
      <el-form :model="pwdForm" :rules="pwdRules" ref="pwdForm" label-position="top" size="small" @submit.prevent="submitPassword" @keyup.enter="submitPassword">
        <el-form-item :label="$t('users.user')">
          <el-input :value="pwdForm.name" disabled />
        </el-form-item>
        <el-form-item :label="$t('users.newPassword')" prop="password">
          <el-input v-model="pwdForm.password" type="password" autocomplete="new-password" />
          <div class="muted small">{{ $t('users.passwordHint') }}</div>
        </el-form-item>
        <el-form-item :label="$t('users.confirm')" prop="confirm">
          <el-input v-model="pwdForm.confirm" type="password" autocomplete="new-password" />
        </el-form-item>
      </el-form>
      <template #footer><div class="dialog-footer">
        <el-button size="small" @click="pwdVisible = false">{{ $t('common.cancel') }}</el-button>
        <el-button type="primary" size="small" :loading="submitting" @click="submitPassword">{{ $t('users.updatePassword') }}</el-button>
      </div></template>
    </el-dialog>
  </div>
</template>

<script>
import { apiError, errorMessage, unwrap } from "../../utils/api";

export default {
  name: "UserAdmin",
  data() {
    const ruleRequired = (label, min) => ({
      validator: (rule, value, callback) => {
        if (value === undefined || value === null || String(value).length === 0) {
          callback(new Error(this.$t('users.fieldRequired', [label])));
        } else if (String(value).length < min) {
          callback(new Error(this.$t('users.minChars', [label, String(min)])));
        } else {
          callback();
        }
      },
      trigger: "blur",
    });
    return {
      users: [],
      loading: true,
      loadError: "",
      actionError: "",
      addVisible: false,
      pwdVisible: false,
      submitting: false,
      addForm: { username: "", password: "", confirm: "", admin: false },
      pwdForm: { name: "", password: "", confirm: "" },
      addRules: {
        username: [ruleRequired(this.$t('users.username'), 3)],
        password: [ruleRequired(this.$t('users.password'), 8)],
        confirm: [ruleRequired(this.$t('users.confirm'), 1)],
      },
      pwdRules: {
        password: [ruleRequired(this.$t('users.newPassword'), 8)],
        confirm: [ruleRequired(this.$t('users.confirm'), 1)],
      },
    };
  },
  computed: {
    currentUserName() {
      return (this.$store.state.user && this.$store.state.user.name) || "";
    },
  },
  created() {
    this.getUsers();
  },
  methods: {
    getUsers() {
      this.loading = true;
      this.loadError = "";
      this.$axios
        .get("user")
        .then((res) => {
          const d = unwrap(res.data || {});
          this.users = Array.isArray(d) ? d : [];
        })
        .catch((error) => {
          this.loadError = errorMessage(error, this.$t('users.loadError'));
        })
        .then(() => {
          this.loading = false;
        });
    },
    openAdd() {
      this.actionError = "";
      this.addForm = { username: "", password: "", confirm: "", admin: false };
      this.addVisible = true;
      this.$nextTick(() => {
        if (this.$refs.addForm) this.$refs.addForm.clearValidate();
      });
    },
    openPassword(row) {
      this.actionError = "";
      this.pwdForm = { name: row.name, password: "", confirm: "" };
      this.pwdVisible = true;
      this.$nextTick(() => {
        if (this.$refs.pwdForm) this.$refs.pwdForm.clearValidate();
      });
    },
    submitAdd() {
      if (this.submitting) return;
      this.actionError = "";
      this.$refs.addForm.validate((valid) => {
        if (!valid) return;
        if (this.addForm.password !== this.addForm.confirm) {
          this.actionError = this.$t('users.mismatch');
          return;
        }
        this.submitting = true;
        this.$axios
          .post("user", {
            username: this.addForm.username.trim(),
            password: this.addForm.password,
            admin: !!this.addForm.admin,
          })
          .then((res) => {
            const body = res.data || {};
            if (body.status === "fail") throw new Error(body.msg || this.$t('users.createError'));
            this.$Message.success(this.$t('users.created'));
            this.addVisible = false;
            this.getUsers();
          })
          .catch((error) => {
            this.actionError = this.userActionError(error, this.$t('users.createError'));
          })
          .then(() => {
            this.submitting = false;
          });
      });
    },
    submitPassword() {
      if (this.submitting) return;
      this.actionError = "";
      this.$refs.pwdForm.validate((valid) => {
        if (!valid) return;
        if (this.pwdForm.password !== this.pwdForm.confirm) {
          this.actionError = this.$t('users.mismatch');
          return;
        }
        this.submitting = true;
        this.$axios
          .post("user/" + encodeURIComponent(this.pwdForm.name), {
            password: this.pwdForm.password,
          })
          .then((res) => {
            const body = res.data || {};
            if (body.status === "fail") throw new Error(body.msg || this.$t('users.updatePwdError'));
            this.$Message.success(this.$t('users.passwordUpdated'));
            this.pwdVisible = false;
            if (this.pwdForm.name === this.currentUserName) {
              // The backend bumps token_version; use the self-service dialog to
              // rotate a session in place, or sign in again here.
              this.$store.commit("del_token");
              this.$router.replace("/login").catch(() => {});
              return;
            }
            this.getUsers();
          })
          .catch((error) => {
            this.actionError = this.userActionError(error, this.$t('users.updatePwdError'));
          })
          .then(() => {
            this.submitting = false;
          });
      });
    },
    toggleRole(row) {
      const promote = !row.admin;
      this.actionError = "";
      const title = promote ? this.$t('users.promoteTitle') : this.$t('users.demoteTitle');
      const body = promote
        ? this.$t('users.promoteBody', [row.name])
        : this.$t('users.demoteBody', [row.name]);
      this.$confirm(body, title, {
        confirmButtonText: promote ? this.$t('users.promote') : this.$t('users.demote'),
        cancelButtonText: this.$t('common.cancel'),
        type: promote ? "info" : "warning",
        closeOnClickModal: false,
      })
        .then(() =>
          this.$axios.patch("user/" + encodeURIComponent(row.name), { admin: promote })
        )
        .then((res) => {
          const body = res.data || {};
          if (body.status === "fail") throw new Error(body.msg || this.$t('users.roleError'));
          this.$Message.success(promote ? this.$t('users.promoted', [row.name]) : this.$t('users.demoted', [row.name]));
          this.getUsers();
        })
        .catch((error) => {
          if (error === "cancel" || error === "close") return;
          this.actionError = this.userActionError(error, this.$t('users.roleError'));
        });
    },
    userActionError(error, fallback) {
      const e = apiError(error);
      if (e.code === "cannot_demote_self") return this.$t('users.cannotDemoteSelf');
      if (e.code === "cannot_demote_last_admin") return this.$t('users.cannotDemoteLastAdmin');
      if (e.code === "weak_password" || e.code === "invalid_password") {
        return this.$t('users.weakPassword');
      }
      if (e.errors && e.errors.length) {
        const msg = e.errors.map((x) => x.msg).filter(Boolean).join(" ");
        if (msg) return msg;
      }
      return errorMessage(e, fallback);
    },
    removeUser(row) {
      this.actionError = "";
      this.$confirm(
        this.$t('users.deleteBody', [row.name]),
        this.$t('users.deleteTitle'),
        {
          confirmButtonText: this.$t('users.deleteBtn'),
          cancelButtonText: this.$t('common.cancel'),
          type: "warning",
          closeOnClickModal: false,
        }
      )
        .then(() => this.$axios.delete("user/" + encodeURIComponent(row.name)))
        .then((res) => {
          const body = res.data || {};
          if (body.status === "fail") throw new Error(body.msg || this.$t('users.deleteError'));
          this.$Message.success(this.$t('users.deleted'));
          this.getUsers();
        })
        .catch((error) => {
          if (error === "cancel" || error === "close") return;
          this.actionError = this.userActionError(error, this.$t('users.deleteError'));
        });
    },
  },
};
</script>

<style scoped>
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.page-title {
  margin: 0 0 4px 0;
}
.muted {
  color: var(--sf-text-secondary);
  font-size: 12px;
}
.small {
  font-size: 11px;
  line-height: 1.5;
  margin-top: 2px;
}
.mb {
  margin-bottom: 10px;
}
.row-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2px 4px;
}
.danger-link {
  color: #b91c1c;
}
.warn-link {
  color: #b45309;
}
.ok-link {
  color: var(--sf-accent-hover);
}
.self-hint {
  margin-left: 8px;
}
.empty-state {
  text-align: center;
  color: var(--sf-text-secondary);
  padding: 24px;
}
@media (max-width: 600px) {
  .users-page {
    max-width: 100% !important;
    margin-left: 0 !important;
    margin-right: 0 !important;
  }
}
</style>
