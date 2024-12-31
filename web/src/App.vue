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
        <el-main>
          <router-view :key="$route.path"></router-view>
        </el-main>
      </el-container>
    </el-container>
  </div>
</template>

<script>
import i18n from './lang/index'

import NavMenu from "./components/NavMenu.vue";
import LanguageSelector from "./components/LangSelect.vue";

export default {
  components: {
    NavMenu,
    LanguageSelector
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
.header .language-select option {
  color: white;
}
</style>
