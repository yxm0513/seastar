<template>
  <div>
    <el-col>
      <el-menu
        default-active="$router.path"
        class="el-menu-vertical-demo"
        @open="handleOpen"
        @close="handleClose"
        background-color="#3b7088"
        text-color="#fff"
        active-text-color="#ffd04b"
        router
      >
        <el-submenu index="1">
          <template slot="title">
            <i class="el-icon-s-home" style="margin-right: 20px"></i>
            <span>通用</span>
          </template>
          <el-menu-item-group>
            <el-menu-item index="/app">视频管理</el-menu-item>
            <el-menu-item index="/dev">设备管理</el-menu-item>
            <el-menu-item index="/acc">算法评测</el-menu-item>
            <el-menu-item index="/livelog">HTTP推送</el-menu-item>
          </el-menu-item-group>
        </el-submenu>
        <el-submenu index="2">
          <template slot="title">
            <i class="el-icon-s-goods" style="margin-right: 20px"></i>
            <span>AIS</span>
          </template>
          <el-menu-item-group>
            <el-menu-item index="/ais/test">测试管理</el-menu-item>
            <el-menu-item index="/ais/deploy">自动部署</el-menu-item>
          </el-menu-item-group>
        </el-submenu>
        <el-submenu index="3">
          <template slot="title">
            <i class="el-icon-star-on" style="margin-right: 20px"></i>
            <span>AIE</span>
          </template>
          <el-menu-item-group>
            <el-menu-item index="/push">推送演示</el-menu-item>
          </el-menu-item-group>
        </el-submenu>
        <el-submenu index="4">
          <template slot="title">
            <i class="el-icon-s-promotion" style="margin-right: 20px"></i>
            <span>AIC</span>
          </template>
          <el-menu-item-group>
            <el-menu-item index="/aix/1">选项1</el-menu-item>
            <el-menu-item index="/aix/2">选项2</el-menu-item>
          </el-menu-item-group>
        </el-submenu>
        <el-submenu index="5">
          <template slot="title">
            <i class="el-icon-s-finance" style="margin-right: 20px"></i>
            <span>AIX</span>
          </template>
          <el-menu-item-group>
            <el-menu-item index="/aix/1">选项1</el-menu-item>
          </el-menu-item-group>
        </el-submenu>
        <el-submenu index="6">
          <template slot="title">
            <i class="el-icon-setting" style="margin-right: 20px"></i>
            <span>管理</span>
          </template>
          <el-menu-item-group>
            <el-menu-item index="/admin/user">用 户</el-menu-item>
            <el-menu-item index="/mds">文 档</el-menu-item>
          </el-menu-item-group>
        </el-submenu>
      </el-menu>
    </el-col>
  </div>
</template>

<script>
export default {
  data() {
    return {};
  },
  methods: {
    handleOpen(key, keyPath) {
      console.log(key, keyPath);
    },
    handleClose(key, keyPath) {
      console.log(key, keyPath);
    },
  },
};
</script>

<style>
.el-menu {
  border-right: 0;
}
.el-submenu__title {
  font-size: 15px;
}
.el-menu-item {
  text-align: center;
}
</style>
