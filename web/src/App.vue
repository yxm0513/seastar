<template>
  <div class="main">
    <el-container>
      <el-header v-if="!$route.meta.plain" class="header">
        <NavMenu></NavMenu>
        <div class="language-select">
          <LanguageSelector></LanguageSelector>
        </div>
      </el-header>
      <el-container>
        <el-main class="app-main">
          <SystemBanner v-if="showBanner"></SystemBanner>
          <router-view :key="$route.path"></router-view>
        </el-main>
      </el-container>
    </el-container>
  </div>
</template>

<script>
import SystemBanner from "./components/app/SystemBanner.vue";
import NavMenu from "./components/NavMenu.vue";
import LanguageSelector from "./components/LangSelect.vue";

export default {
  components: {
    SystemBanner,
    NavMenu,
    LanguageSelector,
  },
  computed: {
    showBanner() {
      return (
        !!this.$store.state.token &&
        !(this.$route.meta && this.$route.meta.plain)
      );
    },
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
.main {
  width: 100%;
  height: 100%;
  padding: 0;
  margin: 0;
}
.header {
  background-color: #67b168;
  padding: 0px 10px;
  margin-bottom: 20px;
  height: unset !important;
  position: relative;
}
.header .language-select {
  position: absolute;
  right: 30px;
  top: 1px;
}
.header .language-select select {
  color: white;
}
.app-main {
  padding: 10px 20px 24px;
}
@media (max-width: 768px) {
  .header {
    padding: 0 10px 8px;
    margin-bottom: 10px;
  }
  .header .language-select {
    right: 8px;
    top: 8px;
  }
  .app-main {
    padding: 10px 10px 20px;
  }
}
</style>
