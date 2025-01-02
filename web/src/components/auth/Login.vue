<template>
  <div class="login">
    <el-card class="login-card">
      <LanguageSelector class="language-select"></LanguageSelector>
      <h2>{{$t('登录')}}</h2>
      <el-form
        class="login-form"
        :model="model"
        :rules="rules"
        ref="form"
        @submit.native.prevent="handleSubmit('form')"
      >
        <el-form-item prop="username">
          <el-input
            v-model="model.username"
            :placeholder="$t('用户名')"
            prefix-icon="fas fa-user"
          ></el-input>
        </el-form-item>
        <el-form-item prop="password">
          <el-input
            v-model="model.password"
            :placeholder="$t('密码')"
            type="password"
            prefix-icon="fas fa-lock"
          ></el-input>
        </el-form-item>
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
    </el-card>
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
          // 用户名密码简单验证后添加到axios的auth中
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
                this.$router.push("/");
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
  flex: 1;
  display: flex;
  justify-content: center;
  align-items: center;
  margin-top: 100px;
}

.login-button {
  width: 100%;
  margin-top: 40px;
}
.login-form {
  width: 290px;
}
.forgot-password {
  margin-top: 10px;
}
</style>
<style lang="scss" scoped>
$teal: #67b168;
.login .el-button--primary {
  background: $teal;
  border-color: $teal;

  &:hover,
  &.active,
  &:focus {
    background: lighten($teal, 7);
    border-color: lighten($teal, 7);
  }
}
.login .el-input__inner:hover {
  border-color: $teal;
}
.login .el-input__prefix {
  background: rgb(238, 237, 234);
  left: 0;
  height: calc(100% - 2px);
  left: 1px;
  top: 1px;
  border-radius: 3px;
  .el-input__icon {
    width: 30px;
  }
}
.login .el-input input {
  padding-left: 35px;
}
.login .el-card {
  padding-top: 0;
  padding-bottom: 30px;
}
.login h2 {
  font-family: "Open Sans";
  letter-spacing: 1px;
  font-family: Roboto, sans-serif;
  padding-bottom: 20px;
}
.login a {
  color: $teal;
  text-decoration: none;
  &:hover,
  &:active,
  &:focus {
    color: lighten($teal, 7);
  }
}
.login .el-card {
  width: 340px;
  display: flex;
  justify-content: center;
  position: relative;
}

.login .language-select {
  position: absolute;
  right: 30px;
  top: 1px;
}

.login .language-select select {
  color: black;
}

</style>
