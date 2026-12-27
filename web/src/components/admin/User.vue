<template>
  <Admin>
    <div>
      <div>
        <el-row :gutter="20">
          <el-col :span="2" :offset="22">
            <el-button type="primary" size="mini" @click="addUser">{{$t('新增')}}</el-button>
          </el-col>
        </el-row>
      </div>
      <el-table :data="users" ref="table" v-loading="loading" stripe>
        <el-table-column prop="id" label="ID" sortable> </el-table-column>
        <el-table-column prop="name" :label="$t('用户名')" sortable> </el-table-column>
        <el-table-column prop="premission" :label="$t('权限')"> </el-table-column>
        <el-table-column label="Actions" width="100px">
          <template v-slot="props">
            <span
              style="color: Dodgerblue; margin-right: 10px"
              @click="changePassword(props.row.name)"
              ><i class="fas fa-edit"></i
            ></span>
            <span
              style="color: Tomato"
              @click="deleteUser(props.row.name)"
              v-if="props.row.id !== 1"
              ><i class="fas fa-trash-alt"></i
            ></span>
          </template>
        </el-table-column>
      </el-table>
      <el-dialog
        :title="$t('更新密码')"
        :close-on-click-modal="false"
        v-model="editVisible"
      >
        <el-form :model="changepwd">
          <el-form-item :label="$t('密码')" :label-width="formLabelWidth">
            <el-input
              v-model="changepwd.password"
              placeholder=""
              autocomplete="off"
              size="mini"
            ></el-input>
          </el-form-item>
        </el-form>
        <template #footer><div class="dialog-footer">
          <el-button @click="editVisible = false" size="mini">{{$t('取 消')}}</el-button>
          <el-button
            type="primary"
            @click="changePasswordSubmit"
            size="mini"
            >{{$t('确 定')}}</el-button
          >
        </div></template>
      </el-dialog>
      <el-dialog
        :title="$t('新增用户')"
        :close-on-click-modal="false"
        v-model="addVisible"
      >
        <el-form :model="adduser" :rules="rules" :ref="$t('添加用户')">
          <el-form-item
            :label="$t('用户名')"
            :label-width="formLabelWidth"
            prop="username"
          >
            <el-input
              v-model="adduser.username"
              placeholder=""
              autocomplete="off"
              size="mini"
            ></el-input>
          </el-form-item>
          <el-form-item
            :label="$t('密码')"
            :label-width="formLabelWidth"
            prop="password"
          >
            <el-input
              v-model="adduser.password"
              placeholder=""
              autocomplete="off"
              size="mini"
            ></el-input>
          </el-form-item>
        </el-form>
        <template #footer><div class="dialog-footer">
          <el-button @click="addVisible = false" size="mini">{{$t('取 消')}}</el-button>
          <el-button
            type="primary"
            @click="submitAddUser($t('添加用户'))"
            size="mini"
            >{{$t('确 定')}}</el-button
          >
        </div></template>
      </el-dialog>
    </div>
  </Admin>
</template>

<script>
import i18n from '../../lang/index'

import Admin from "./Admin.vue";
export default {
  components: {
    Admin,
  },
  data() {
    return {
      editVisible: false,
      addVisible: false,
      users: [],
      changepwd: {
        username: "",
        password: "",
      },
      adduser: {
        username: "",
        password: "",
      },
      formLabelWidth: "80px",
      loading: true,
      last_action: "",
      options: [i18n.t('全部'), i18n.t('已删除')],
      value: [],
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
    getUsers() {
      this.$axios
        .get("user")
        .then((res) => {
          this.users = res.data.data;
          this.loading = false;
        })
        .catch((error) => {
          console.error(error);
        });
    },
    deleteUser(name) {
      this.$axios
        .delete("user/" + name)
        .then((res) => {
          this.$Message.success(i18n.t('删除用户成功'));
          const index = this.users.findIndex((user) => user.name === name);
          if (~index) this.users.splice(index, 1);
        })
        .catch((error) => {
          console.error(error);
        });
    },
    changePassword(name) {
      this.editVisible = true;
      this.changepwd.username = name;
    },
    changePasswordSubmit() {
      this.editVisible = false;
      this.$axios
        .post("user/" + this.changepwd.username, {
          password: this.changepwd.password,
        })
        .then((res) => {
          this.$Message.success(i18n.t('修改密码成功'));
        })
        .catch((error) => {
          console.error(error);
        });
    },
    addUser() {
      this.addVisible = true;
    },
    submitAddUser(name) {
      this.$refs[name].validate((valid) => {
        if (valid) {
          this.addVisible = false;
          this.$axios
            .post("user", this.adduser)
            .then((res) => {
              this.$Message.success(i18n.t('{0} 成功.', [name]));
              this.getUsers();
            })
            .catch((error) => {
              console.error(error);
            });
        }
      });
    },
  },
  created() {
    this.getUsers();
  },
};
</script>

<style scoped>
.active > .page-link {
  background-color: #eee;
}
button {
  border-radius: 0;
  border: 1px solid #ddd;
  padding: 5px 5px;
  margin: 4px 0;
  line-height: 1;
  cursor: pointer;
  font-family: inherit;
  font-size: 8px;
  font-weight: normal;
  text-align: center;
  letter-spacing: 0.5px;
}
</style>
