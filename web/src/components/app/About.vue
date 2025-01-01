<template>
  <app>
    <div class="md-container">
      <AboutMd></AboutMd>
    </div>
  </app>
</template>

<script>
import i18n from '../../lang/index'

import AboutMd from "./About.md";
export default {
  components: {
    AboutMd,
  },
};
</script>

<style>
.md-container {
  max-width: 85%;
  margin-left: auto;
  margin-right: auto;

  margin-top: 20px;
  margin-bottom: 20px;
}
</style>

