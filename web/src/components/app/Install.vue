<template>
    <div class="center">
      <el-steps :active="activeStep" finish-status="success" style="max-width: 600px" align-center>
      <el-step title="设置管理员名称和密码" >
      </el-step>
      <el-step title="完成"></el-step>
      </el-steps>

    <div v-if="activeStep === 0">
      <div style="background-color: black; height: 100px; width: 500px"></div>
      <el-dialog
        title="管理员"
      >
        <el-form :model="adduser" :rules="rules" ref="添加用户">
          <el-form-item
            label="名称"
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
            label="密码"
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
        <div slot="footer" class="dialog-footer">
          <el-button size="mini">取 消</el-button>
          <el-button
            type="primary"
            @click="submitAddUser('添加用户')"
            size="mini"
            >确 定</el-button
          >
        </div>
      </el-dialog>
      <el-button @click="next">下一步</el-button>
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
      formLabelWidth: "120px",
      loading: true,
      activeStep: 0,
      adduser: {
        username: "",
        password: "",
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
  },
};
</script>

<style>
.center {
  width: 80%;
  margin-left: auto;
  margin-right: auto;
}
</style>