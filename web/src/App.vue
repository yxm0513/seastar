<template>
  <div id="main">
    <el-container>
      <el-aside
        v-if="!$route.meta.plain"
        v-bind:style="{ width: isCollapse ? '0px' : '130px' }"
        >
        <NavMenu>
        </NavMenu>
      </el-aside>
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
    return {
      isCollapse: false,
    };
  },
  mounted: function () {
    this.$root.$on("CollapseSide", (isCollapse) => {
      this.isCollapse = isCollapse;
    });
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
.el-aside {
  background-color: #3b7088;
  min-height: 100vh;
}
.el-main {
  margin: 0;
  padding: 0;
}
</style>
