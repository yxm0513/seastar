<template>
  <el-dialog
    :title="$t('video.editTitle')"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    v-model="visibleProxy"
    class="video-edit-dialog"
    @close="$emit('close')"
  >
    <el-form :model="form" label-position="top" @submit.prevent="submit">
      <el-form-item :label="$t('video.file')">
        <el-input
          v-model="form.file"
          autocomplete="off"
          disabled
          size="small"
          :title="form.file"
        ></el-input>
      </el-form-item>
      <el-form-item :label="$t('video.tags')">
        <vue-tags-input
          v-model="tagProxy"
          :tags="tags"
          @tags-changed="onTagsChanged"
          class="tags-input"
        />
      </el-form-item>
      <el-form-item :label="$t('video.comments')">
        <el-input
          v-model="form.comments"
          autocomplete="off"
          size="small"
          :placeholder="$t('video.commentsPlaceholder')"
        ></el-input>
      </el-form-item>
    </el-form>
    <template #footer><div class="dialog-footer">
      <el-button @click="visibleProxy = false" size="small" :disabled="saving">{{ $t('common.cancel') }}</el-button>
      <el-button type="primary" @click="submit" size="small" :loading="saving"
        >{{ $t('common.confirm') }}</el-button
      >
    </div></template>
  </el-dialog>
</template>

<script>
import VueTagsInput from "@sipec/vue3-tags-input";

// Edit dialog extracted from Video.vue. The parent owns the form/tags state,
// save request and close cleanup; this component renders the dialog and emits
// explicit prop/event updates (the parent keeps the existing .sync bindings).
export default {
  name: "VideoEditDialog",
  components: {
    VueTagsInput,
  },
  props: {
    visible: { type: Boolean, default: false },
    form: { type: Object, required: true },
    tag: { type: String, default: "" },
    tags: { type: Array, default: () => [] },
    saving: { type: Boolean, default: false },
    formLabelWidth: { type: String, default: "120px" },
  },
  computed: {
    visibleProxy: {
      get() {
        return this.visible;
      },
      set(value) {
        if (!value && this.saving) return;
        this.$emit("update:visible", value);
      },
    },
    tagProxy: {
      get() {
        return this.tag;
      },
      set(value) {
        this.$emit("update:tag", value);
      },
    },
  },
  methods: {
    onTagsChanged(newTags) {
      this.$emit("update:tags", newTags);
    },
    submit() {
      if (this.saving) return;
      this.$emit("submit");
    },
  },
};
</script>

<style scoped>
.dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
