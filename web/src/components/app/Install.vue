<template>
    <div>
      <div class="center">
        <el-steps :active="activeStep" finish-status="success" style="max-width: 600px">
        <el-step title="设置管理员名称和密码" ></el-step>
        <el-step title="完成"></el-step>
        </el-steps>
      </div>

      <div v-if="activeStep === 0">
         <el-col :span="6" :offset="6">
          <el-form :model="adduser" :rules="rules" ref="添加用户" label-width="80px" size="mini">
            <el-form-item
              label="名称"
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
              label="密码"
              prop="password"
              class="password-input-container"
            >
              <el-input
                v-model="adduser.password"
                :type="showPassword ? 'text' : 'password'"
                @input="handlePasswordInput"
                placeholder=""
                autocomplete="off"
                size="mini"
              ></el-input>
              <div class="icon">
                <i class="fas fa-eye" v-if="showPassword" @click="togglePasswordVisibility"></i>
                <i class="fas fa-eye-slash" v-else @click="togglePasswordVisibility"></i>
              </div>
            </el-form-item>
            <el-form-item>
            <el-button
              type="primary"
              @click="submitAddUser('添加用户')"
              >确 定</el-button>
            </el-form-item>
          </el-form>
        </el-col>
      </div>
      <div v-if="activeStep === 2">
        <el-button @click="finish">完成</el-button>
      </div>
    </div>
</template>

<script>
export default {
  data() {
    return {
      loading: true,
      activeStep: 0,
      showPassword: false,
      adduser: {
        username: "",
        password: "",
        install: true
      },
      rules: {
        username: [
          {
            required: true,
            message: "需要用户名",
            trigger: "blur",
          },
          {
            min: 4,
            message: "用户名需要大于 4 字符",
            trigger: "blur",
          },
        ],
        password: [
          { required: true, message: "密码是必须项", trigger: "blur" },
          {
            min: 4,
            message: "密码需要大于 4 字符",
            trigger: "blur",
          },
        ],
      },
    };
  },
  methods: {
    next() {
      if (this.activeStep < 2) {
        this.activeStep++;
      }
    },
    finish() {
      // 完成操作
      this.$message('初始化完成');
    },
    submitAddUser(name) {
      this.$refs[name].validate((valid) => {
        if (valid) {
          this.$axios
            .post("user", this.adduser)
            .then((res) => {
              this.$Message.success(` ${name} 成功.`);
            })
            .catch((error) => {
              console.error(error);
            });
        }
      });
    },
    handlePasswordInput(event) {
      if (this.showPassword) {
        this.adduser.password = event.target.value;
      }
    },
    togglePasswordVisibility() {
      this.showPassword = !this.showPassword;
    }
  },
};
</script>

<style>
.center {
  width: 60%;
  margin-left: auto;
  margin-right: auto;
  padding: 20px;
  background-color: #fff;
}

.password-input-container {
  position: relative;
}

.icon {
  cursor: pointer;
  position: absolute;
  right: -25px; /* Adjust according to your layout */
  top: 50%;
  transform: translateY(-50%);
}
</style>