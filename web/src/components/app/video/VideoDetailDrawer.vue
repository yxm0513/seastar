<template>
  <el-drawer :visible.sync="visibleProxy" :with-header="false">
    <span
      ><H2 style="text-align: center"> {{ $t('video.info') }} </H2>
      <pre class="details">{{ detail }} </pre>
    </span>
  </el-drawer>
</template>

<script>
// Detail drawer extracted from Video.vue. The parent keeps the open/detail state
// and the rtsp/<id> fetch; this component only renders the drawer.
export default {
  name: "VideoDetailDrawer",
  props: {
    visible: { type: Boolean, default: false },
    detail: { type: String, default: "" },
  },
  computed: {
    visibleProxy: {
      get() {
        return this.visible;
      },
      set(value) {
        this.$emit("update:visible", value);
      },
    },
  },
};
</script>
