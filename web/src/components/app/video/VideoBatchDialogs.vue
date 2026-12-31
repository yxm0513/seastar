<template>
  <div>
    <el-dialog
      :title="$t('video.batchEditTitle', [String(files.length)])"
      :close-on-click-modal="false"
      :close-on-press-escape="!saving"
      :show-close="!saving"
      v-model="updateProxy"
      class="video-batch-dialog"
    >
      <el-alert
        type="info"
        :title="$t('video.batchEditHint', [String(files.length)])"
        :closable="false"
        show-icon
        class="mb"
      />
      <el-form :model="formModel" label-position="top" @submit.prevent="submitUpdate">
        <el-form-item :label="$t('video.file')">
          <ul class="batch-files">
            <li v-for="(file, index) in files" :key="file + ':' + index" :title="file">{{ file }}</li>
          </ul>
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
            v-model="commentProxy"
            autocomplete="off"
            size="small"
            :placeholder="$t('video.commentsPlaceholder')"
          ></el-input>
        </el-form-item>
      </el-form>
      <template #footer><div class="dialog-footer">
        <el-button @click="updateProxy = false" size="small" :disabled="saving"
          >{{ $t('common.cancel') }}</el-button
        >
        <el-button type="primary" @click="submitUpdate" size="small" :loading="saving"
          >{{ $t('common.confirm') }}</el-button
        >
      </div></template>
    </el-dialog>
    <el-dialog
      :title="$t('video.batchDeleteTitle', [String(files.length)])"
      :close-on-click-modal="false"
      :close-on-press-escape="!saving"
      :show-close="!saving"
      v-model="deleteProxy"
      class="video-batch-dialog"
    >
      <el-alert
        type="warning"
        :title="$t('video.batchDeleteHint', [String(files.length)])"
        :closable="false"
        show-icon
        class="mb"
      />
      <ul class="batch-files">
        <li v-for="(file, index) in files" :key="file + ':' + index" :title="file">{{ file }}</li>
      </ul>
      <template #footer><div class="dialog-footer">
        <el-button @click="deleteProxy = false" size="small" :disabled="saving"
          >{{ $t('common.cancel') }}</el-button
        >
        <el-button type="danger" @click="submitDelete" size="small" :loading="saving"
          >{{ $t('common.delete') }}</el-button
        >
      </div></template>
    </el-dialog>
  </div>
</template>

<script>
import VueTagsInput from "@sipec/vue3-tags-input";

// Batch-update and batch-delete dialogs extracted from Video.vue. The parent
// keeps selection, form/tags state and the request handlers; this component
// renders the two dialogs and emits explicit prop/event updates.
export default {
  name: "VideoBatchDialogs",
  components: {
    VueTagsInput,
  },
  props: {
    updateVisible: { type: Boolean, default: false },
    deleteVisible: { type: Boolean, default: false },
    files: { type: Array, default: () => [] },
    tag: { type: String, default: "" },
    tags: { type: Array, default: () => [] },
    comments: { type: String, default: "" },
    saving: { type: Boolean, default: false },
    formLabelWidth: { type: String, default: "120px" },
  },
  computed: {
    formModel() {
      return { files: this.files, comments: this.comments };
    },
    updateProxy: {
      get() {
        return this.updateVisible;
      },
      set(value) {
        if (!value && this.saving) return;
        if (!value) this.$emit("hide-update");
      },
    },
    deleteProxy: {
      get() {
        return this.deleteVisible;
      },
      set(value) {
        if (!value && this.saving) return;
        if (!value) this.$emit("hide-delete");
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
    commentProxy: {
      get() {
        return this.comments;
      },
      set(value) {
        this.$emit("update:comments", value);
      },
    },
  },
  methods: {
    onTagsChanged(newTags) {
      this.$emit("update:tags", newTags);
    },
    submitUpdate() {
      if (this.saving) return;
      this.$emit("update-submit");
    },
    submitDelete() {
      if (this.saving) return;
      this.$emit("delete-submit");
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
.mb {
  margin-bottom: 12px;
}
.batch-files {
  list-style: none;
  margin: 0;
  padding: 6px 10px;
  width: 100%;
  max-height: 140px;
  overflow: auto;
  border: 1px solid var(--sf-border);
  border-radius: var(--sf-radius);
  background: var(--sf-surface-2);
  font-size: 12px;
  color: var(--sf-text);
}
.batch-files li {
  padding: 2px 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: var(--sf-font-mono);
}
</style>
