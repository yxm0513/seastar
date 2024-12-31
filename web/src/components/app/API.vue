<template>
  <app>
    <div>
      <a href="/API.pdf" download="api.pdf">pdf</a> |
      <a href="/docs">api doc</a>
      <API></API>
    </div>
  </app>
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
