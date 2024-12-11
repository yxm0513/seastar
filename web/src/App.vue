<template>
  <div id="main">
    <el-container>
      <el-header v-if="!$route.meta.plain">
        <NavMenu>
        </NavMenu>
      </el-header>
      <el-container>
        <el-main><router-view :key="$route.path"></router-view></el-main>
      </el-container>
    </el-container>
  </div>
</template>

<script>
import NavMenu from "./components/NavMenu.vue";

export default {
  components: {
    NavMenu,
  },
  data() {
    return {};
  },
};
</script>
<style>
body {
  width: 100%;
  height: 100%;
  padding: 0;
  margin: 0;
}
#main {
  width: 100%;
  height: 100%;
  padding: 0;
  margin: 0;
}
.el-container {
  padding: 0;
  margin: 0;
  width: 100%;
}
.el-main {
  margin: 0;
  padding: 0;
}
</style>
