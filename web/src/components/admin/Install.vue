<template>
    <div>
      <div>
        <el-steps :active="activeStep" finish-status="success"  align-center>
          <el-step :title="$t('管理员')" ></el-step>
          <el-step title="FFserver" ></el-step>
          <el-step :title="$t('完成')"></el-step>
        </el-steps>
      </div>
      <div class="content" style="margin-top: 30px;">
        <div v-if="activeStep === 0" class="el-card" style="padding-top: 20px; padding-left: 20px">
          <el-row>
            <el-col :span="12">
              <div v-if="!isEmpty(admin)" style="margin: 10px 10px">{{$t('已设置管理员：{0}', [ admin.name ])}}</div>
              <el-form :model="adduser" :rules="rules" :ref="$t('添加用户')" label-width="80px" size="mini">
            <el-form-item
              :label="$t('名称')"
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
              @click="submitAddUser($t('添加用户'))"
              >{{$t('提交')}}</el-button>
              <el-button v-if="!isEmpty(admin)" @click="nextStep()">{{$t('下一步')}}</el-button>
            </el-form-item>
          </el-form>
            </el-col>
          </el-row>
      </div>
        <div v-if="activeStep === 1" class="el-card"  style="padding-top: 20px; padding-left: 20px">
          <el-row>
            <el-col :span="12">
              <el-form :model="sysinfo" :rules="rules" :ref="$t('设置ffserver')" label-width="80px" size="mini">
                <el-form-item
                  :label="$t('本机IP')"
                  prop="ip_address"
                >
                  <el-input
                    v-model="sysinfo.ip_address"
                    :placeholder="$t('输入生成rtsp地址的IP')"
                    autocomplete="on"
                    size="mini"
                  ></el-input>
                </el-form-item>
                <el-form-item
                  :label="$t('开始端口')"
                  prop="ff_port"
                >
                  <el-input
                    v-model.number="sysinfo.ff_port"
                    placeholder="9100"
                    autocomplete="on"
                    size="mini"
                  ></el-input>
                </el-form-item>
                <el-form-item>
                  <el-button @click="prevStep">{{$t('上一步')}}</el-button>
                  <el-button
                    type="primary"
                    @click="submitSysInfo($t('设置ffserver'))"
                    >{{$t('提交')}}</el-button>
                </el-form-item>
              </el-form>
            </el-col>
          </el-row>
      </div>
        <div v-if="activeStep === 2" class="el-card"  style="padding-top: 20px; padding-left: 20px">
          <el-row >
            <el-col :span="12">
            <el-form size="mini">
              <h4>{{$t('设置')}}<span style="color: green">{{$t('完成')}}</span>！</h4>
            </el-form>
            </el-col>
            </el-row>
        </div>
      </div>
    </div>
</template>

<script>
import i18n from '../../lang/index'

export default {
  data() {
    return {
      admin: {},
      loading: true,
      activeStep: 0,
      showPassword: false,
      adduser: {
        username: "admin",
        password: "",
        install: true
      },
      sysinfo: {
        ip_address: "192.168.1.1",
        ff_port: 9100
      },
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
        ip_address: [
          {
            required: true,
            message: i18n.t('需要用户名'),
            trigger: "blur",
          },
          { pattern: /\d{1,3}(\.\d{1,3}){3}$/, message: i18n.t('请输入有效的IP地址'), trigger: 'blur' }
        ],
        ff_port: [
          { required: true, message: i18n.t('端口是必须项'), trigger: "blur" },
          { type: 'number', message: i18n.t('端口必须是数字'), trigger: 'blur' },
          // { min: 1, max: 65535, message: '端口范围在1到65535之间', trigger: 'blur' }
        ],
      },
    };
  },
  methods: {
    isEmpty(obj) {
      return obj ? Object.keys(obj).length === 0 : true;
    },
    isInstalled(){
      return this.$axios
        .get("installed")
        .then((res) => {
          if(res.data.installed === true){
            return true;
          }else{
            return false;
          }
        })
        .catch((error) => {
          return false;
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
    getSysConfig() {
      this.$axios
        .get("sysinfo")
        .then((res) => {
          console.log(res)
          if(res.data.status === "ok"){
            this.sysinfo = res.data.config;
              if (this.sysinfo && this.sysinfo.ff_port) {
                this.sysinfo.ff_port = Number(this.sysinfo.ff_port);
              }
          }
          this.loading = false;
        })
        .catch((error) => {
          console.error(error);
        });
    },
    finishInit(){
      this.$axios
        .post("finish")
        .then((res) => {
          if(res.data.status === "ok"){
            localStorage.setItem("installed", true);
            this.$router.push('/');
          }
        })
        .catch((error) => {
          console.error(error);
        });
    },
    nextStep() {
      if (this.activeStep < 3) {
        this.activeStep++;
      }
      if (this.activeStep ===2 ){
        this.finish();
      }
    },
    prevStep() {
      if (this.activeStep > 0) {
        this.activeStep--;
      }
    },
    finish() {
      this.finishInit();
      this.$message.success(i18n.t('初始化完成'));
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
              this.$Message.success(i18n.t('{0} 成功.', [name]));
              this.nextStep();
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
            .post("sysinfo", this.sysinfo)
            .then((res) => {
              this.$Message.success(i18n.t('{0} 成功.', [name]));
              this.nextStep();
            })
            .catch((error) => {
              this.$Message.fail(i18n.t('{0} 失败.', [name]));
              console.error(error);
            });
        }
      });
    },
  },
  mounted() {
    this.isInstalled().then((isInstalled) => {
      if (isInstalled) {
        console.log("Installed");
        this.$message.info("system inited before.")
        this.$router.push('/');
      } else {
        console.log("Not installed");
        this.getAdmin();
        this.getSysConfig();
      }
    }).catch((error) => {
      console.error("Error:", error);
    });
  },
};
</script>

<style scoped>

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