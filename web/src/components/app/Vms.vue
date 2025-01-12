<template>
  <div>
    <Stat></Stat>
    <component :is="currentComponent"></component>
  </div>
</template>

<script>
import {EventBus} from "components/app/event-bus";
import Stat from "components/app/Stat.vue";
import Video from "components/app/Video.vue";
import Tags from "components/app/Tags.vue";
import FFserver from "components/app/FFserver.vue";


export default {
  components: {
    Stat,
    Video,
    Tags,
    FFserver
  },
  data (){
    return {
      active : 0,
      components : ['Video', 'FFserver', 'Tags']
    }
  },
  computed: {
    currentComponent() {
      return this.components[this.active];
    }
  },
  created() {
    EventBus.$on('change-component', (index) => {
      this.active = index;
    });
  },
  beforeDestroy() {
    EventBus.$off('change-component');
  }
}
</script>