<template>
  <div class="md-container">
    <a href="/API.pdf" download="api.pdf">pdf</a>
    <API></API>
  </div>
</template>

<script>
import i18n from '../../lang/index'

import API from "./API.md";
export default {
  components: {
    API,
  },
};
</script>
