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
        <el-menu-item index="1">
          <a href="/vms" style="color: white">
          <i class="el-icon-s-home"></i>
          视 频
          </a>
        </el-menu-item>
        <el-menu-item index="2">
          <a href="/admin/user" style="color: white">
          <i class="el-icon-setting"></i>
          用 户
          </a>
        </el-menu-item>
        <el-menu-item index="3">
          <a href="/mds" style="color: white">
          <i class="el-icon-setting"></i>
          文 档
          </a>
        </el-menu-item>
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
