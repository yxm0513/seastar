<template>
    <div>
      <div>
        <el-steps :active="activeStep" finish-status="success"  align-center>
          <el-step title="管理员" ></el-step>
          <el-step title="FFserver" ></el-step>
          <el-step title="完成"></el-step>
        </el-steps>
      </div>
      <div class="content" style="margin-top: 30px;">
        <div v-if="activeStep === 0" class="el-card" style="padding-top: 20px">
          <el-row>
            <el-col :span="12">
              <div v-if="!isEmpty(admin)">
                已设置管理员：{{ admin.name }}
              </div>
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
          </el-row>
      </div>
        <div v-if="activeStep === 1">
        <el-col :span="6" :offset="6">
          <el-form :model="adduser" :rules="rules" ref="添加用户" label-width="80px" size="mini">
            <el-form-item
              label="设置本机IP"
              prop="ip_address"
            >
              <el-input
                v-model="sysinfo.ip_address"
                placeholder=""
                autocomplete="off"
                size="mini"
              ></el-input>
            </el-form-item>
            <el-form-item
              label="FFserver 开始端口"
              prop="ff_port"
            >
              <el-input
                v-model="sysinfo.ff_port"
                placeholder=""
                autocomplete="off"
                size="mini"
              ></el-input>
            </el-form-item>
            <el-form-item>
            <el-button
              type="primary"
              @click="submitSysInfo()"
              >确 定</el-button>
            </el-form-item>
          </el-form>
        </el-col>
      </div>
        <div v-if="activeStep === 2">
        <el-button @click="finish">完成</el-button>
      </div>
      </div>
    </div>
</template>

<script>
export default {
  data() {
    return {
      admin: {},
      loading: true,
      activeStep: 0,
      showPassword: false,
      adduser: {
        username: "",
        password: "",
        install: true
      },
      sysinfo: {
        ip_address: "",
        ff_port: ""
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
    isEmpty(obj) {
      return obj ? Object.keys(obj).length === 0 : true;
    },
    isInstalled(){
      this.$axios
        .get("installed")
        .then((res) => {
          if(res.installed){
            return true;
          }else{
            return false;
          }
        })
        .catch((error) => {
          return flase;
        });
    },
    getAdmin() {
      this.$axios
        .get("init_admin")
        .then((res) => {
          console.log(res)
          if(res.data.status === "ok"){
            this.admin = res.data.data;
            console.log(this.admin)
          }
          this.loading = false;
        })
        .catch((error) => {
          console.error(error);
        });
    },
    next() {
      if (this.activeStep < 2) {
        this.activeStep++;
      }
    },
    finish() {
      this.$message('初始化完成');
    },
    getInitAdmin() {
      this.$axios
        .get("init_admin")
        .then((res) => {
          this.init_admin = res.data.data;
          this.loading = false;
        })
        .catch((error) => {
          console.error(error);
        });
    },
    submitAddUser(name) {
      this.$refs[name].validate((valid) => {
        if (valid) {
          this.$axios
            .post("user", this.adduser)
            .then((res) => {
              this.$Message.success(` ${name} 成功.`);
              this.$forceUpdate();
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
    },
    submitSysInfo(name) {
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
  },
  mounted() {
    if(this.isInstalled()){
      this.$router.push('/');
    }else{
      this.getAdmin();
    }
  },
};
</script>

<style>

.content {
  width: 70%;
  height: 100%;
  margin-left: auto;
  margin-right: auto;
  padding: 20px;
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