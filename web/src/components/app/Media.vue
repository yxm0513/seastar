<template>
  <div class="media-page">
    <div class="sf-page-header">
      <div>
        <h1 class="sf-page-title">{{ $t('nav.items.media') }}</h1>
        <p class="sf-page-subtitle">{{ $t('media.subtitle') }}</p>
      </div>
      <div class="media-actions">
        <el-button size="small" @click="reload">{{ $t('common.refresh') }}</el-button>
        <el-button v-if="isAdmin" type="primary" size="small" @click="$router.push('/upload')">
          {{ $t('nav.items.upload') }}
        </el-button>
      </div>
    </div>
    <Video ref="video" />
  </div>
</template>

<script>
import Video from 'components/app/Video.vue';

export default {
  components: { Video },
  computed: {
    isAdmin() {
      return this.$store.getters.isAdmin;
    },
  },
  methods: {
    reload() {
      if (this.$refs.video && typeof this.$refs.video.refreshCurrent === 'function') {
        this.$refs.video.refreshCurrent();
      }
    },
  },
};
</script>

<style scoped>
.media-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
</style>
