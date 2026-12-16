<template>
  <div class="md-container">
    <div class="page-head">
      <div>
        <h3 class="page-title">Users</h3>
        <div class="muted">Manage administrator and read-only accounts. Admin-only actions include settings, engine control, scans, deletes and markdown edits.</div>
      </div>
      <el-button type="primary" size="mini" icon="el-icon-plus" @click="openAdd">Add user</el-button>
    </div>

    <el-alert
      v-if="loadError"
      type="error"
      :title="loadError"
      :closable="false"
      show-icon
      class="mb"
    />
    <el-alert
      v-if="actionError"
      type="error"
      :title="actionError"
      :closable="false"
      show-icon
      class="mb"
    />

    <el-table :data="users" v-loading="loading" stripe>
      <el-table-column prop="id" label="ID" width="70" sortable></el-table-column>
      <el-table-column prop="name" label="Username" sortable></el-table-column>
      <el-table-column label="Role" width="110">
        <template slot-scope="{ row }">
          <el-tag :type="row.admin ? 'success' : 'info'" size="mini" effect="plain">
            {{ row.admin ? 'Admin' : 'User' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="Actions" width="200">
        <template slot-scope="{ row }">
          <el-button type="text" size="mini" @click="openPassword(row)">
            <i class="el-icon-edit"></i> Password
          </el-button>
          <el-button
            v-if="row.name !== currentUserName"
            type="text"
            size="mini"
            class="danger-link"
            @click="removeUser(row)"
          >
            <i class="el-icon-delete"></i> Delete
          </el-button>
          <span v-else class="muted self-hint">This is you</span>
        </template>
      </el-table-column>
    </el-table>

    <div v-if="!loading && !users.length && !loadError" class="empty-state">
      No users found.
    </div>

    <el-dialog
      title="Add user"
      :close-on-click-modal="false"
      :visible.sync="addVisible"
      width="440px"
    >
      <el-alert
        type="info"
        title="New accounts are read-only users: they can view and edit stream tags/comments and view scans/engines, but cannot change settings, start/stop engines or scans, delete videos or manage users."
        :closable="false"
        class="mb"
      />
      <el-form :model="addForm" :rules="addRules" ref="addForm" label-width="110px" size="mini">
        <el-form-item label="Username" prop="username">
          <el-input v-model="addForm.username" autocomplete="off" />
        </el-form-item>
        <el-form-item label="Password" prop="password">
          <el-input v-model="addForm.password" type="password" autocomplete="new-password" />
        </el-form-item>
        <el-form-item label="Confirm" prop="confirm">
          <el-input v-model="addForm.confirm" type="password" autocomplete="new-password" />
        </el-form-item>
      </el-form>
      <div slot="footer" class="dialog-footer">
        <el-button size="mini" @click="addVisible = false">Cancel</el-button>
        <el-button type="primary" size="mini" :loading="submitting" @click="submitAdd">Create user</el-button>
      </div>
    </el-dialog>

    <el-dialog
      title="Update password"
      :close-on-click-modal="false"
      :visible.sync="pwdVisible"
      width="440px"
    >
      <el-form :model="pwdForm" :rules="pwdRules" ref="pwdForm" label-width="110px" size="mini">
        <el-form-item label="User">
          <el-input :value="pwdForm.name" disabled />
        </el-form-item>
        <el-form-item label="New password" prop="password">
          <el-input v-model="pwdForm.password" type="password" autocomplete="new-password" />
        </el-form-item>
        <el-form-item label="Confirm" prop="confirm">
          <el-input v-model="pwdForm.confirm" type="password" autocomplete="new-password" />
        </el-form-item>
      </el-form>
      <div slot="footer" class="dialog-footer">
        <el-button size="mini" @click="pwdVisible = false">Cancel</el-button>
        <el-button type="primary" size="mini" :loading="submitting" @click="submitPassword">Update password</el-button>
      </div>
    </el-dialog>
  </div>
</template>

<script>
import { errorMessage } from "../../utils/api";

const minRule = (min, label) => ({
  validator: (rule, value, callback) => {
    if (value === undefined || value === null || String(value).length === 0) {
      callback(new Error(label + " is required."));
    } else if (String(value).length < min) {
      callback(new Error(label + " must be at least " + min + " characters."));
    } else {
      callback();
    }
  },
  trigger: "blur",
});

export default {
  name: "UserAdmin",
  data() {
    return {
      users: [],
      loading: true,
      loadError: "",
      actionError: "",
      addVisible: false,
      pwdVisible: false,
      submitting: false,
      addForm: { username: "", password: "", confirm: "" },
      pwdForm: { name: "", password: "", confirm: "" },
      addRules: {
        username: [minRule(3, "Username")],
        password: [minRule(6, "Password")],
        confirm: [minRule(6, "Confirmation")],
      },
      pwdRules: {
        password: [minRule(6, "Password")],
        confirm: [minRule(6, "Confirmation")],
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
          const body = res.data || {};
          const d = body.data !== undefined ? body.data : body;
          this.users = Array.isArray(d) ? d : [];
        })
        .catch((error) => {
          this.loadError = errorMessage(error, "Could not load users.");
        })
        .then(() => {
          this.loading = false;
        });
    },
    openAdd() {
      this.actionError = "";
      this.addForm = { username: "", password: "", confirm: "" };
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
      this.$refs.addForm.validate((valid) => {
        if (!valid) return;
        if (this.addForm.password !== this.addForm.confirm) {
          this.actionError = "Passwords do not match.";
          return;
        }
        this.submitting = true;
        this.actionError = "";
        this.$axios
          .post("user", {
            username: this.addForm.username.trim(),
            password: this.addForm.password,
          })
          .then((res) => {
            const body = res.data || {};
            if (body.status === "fail") {
              throw new Error(body.msg || "Could not create the user.");
            }
            this.$Message.success("User created.");
            this.addVisible = false;
            this.getUsers();
          })
          .catch((error) => {
            this.actionError = errorMessage(error, "Could not create the user.");
          })
          .then(() => {
            this.submitting = false;
          });
      });
    },
    submitPassword() {
      if (this.submitting) return;
      this.$refs.pwdForm.validate((valid) => {
        if (!valid) return;
        if (this.pwdForm.password !== this.pwdForm.confirm) {
          this.actionError = "Passwords do not match.";
          return;
        }
        this.submitting = true;
        this.actionError = "";
        this.$axios
          .post("user/" + encodeURIComponent(this.pwdForm.name), {
            password: this.pwdForm.password,
          })
          .then((res) => {
            const body = res.data || {};
            if (body.status === "fail") {
              throw new Error(body.msg || "Could not update the password.");
            }
            this.$Message.success("Password updated. Existing sessions for this user are now invalid.");
            this.pwdVisible = false;
            if (this.pwdForm.name === this.currentUserName) {
              // The current token may have been invalidated by the backend's
              // token_version bump; send the user to sign in again.
              this.$store.commit("del_token");
              this.$router.replace("/login").catch(() => {});
              return;
            }
            this.getUsers();
          })
          .catch((error) => {
            this.actionError = errorMessage(error, "Could not update the password.");
          })
          .then(() => {
            this.submitting = false;
          });
      });
    },
    removeUser(row) {
      this.actionError = "";
      this.$confirm(
        'Delete user "' + row.name + '"? Their active sessions will be invalidated.',
        "Delete user",
        {
          confirmButtonText: "Delete",
          cancelButtonText: "Cancel",
          type: "warning",
          closeOnClickModal: false,
        }
      )
        .then(() => {
          this.$axios
            .delete("user/" + encodeURIComponent(row.name))
            .then((res) => {
              const body = res.data || {};
              if (body.status === "fail") {
                throw new Error(body.msg || "Could not delete the user.");
              }
              this.$Message.success("User deleted.");
              this.getUsers();
            })
            .catch((error) => {
              this.actionError = errorMessage(error, "Could not delete the user.");
            });
        })
        .catch(() => {});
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
  margin-bottom: 12px;
}
.page-title {
  margin: 0 0 4px 0;
}
.muted {
  color: #909399;
  font-size: 12px;
}
.mb {
  margin-bottom: 10px;
}
.danger-link {
  color: #f56c6c;
}
.self-hint {
  margin-left: 8px;
}
.empty-state {
  text-align: center;
  color: #909399;
  padding: 24px;
}
</style>
