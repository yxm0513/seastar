<template>
  <div>
    <el-dialog
      :title="$t('批量更新')"
      :close-on-click-modal="false"
      v-model="updateProxy"
    >
      <el-form :model="formModel">
        <el-form-item :label="$t('文件名')" :label-width="formLabelWidth">
          <div class="flex-container">
            <span v-for="file in files" :key="file">
              {{ file }}
            </span>
          </div>
        </el-form-item>
        <el-form-item :label="$t('video.tags')" :label-width="formLabelWidth">
          <vue-tags-input
            v-model="tagProxy"
            :tags="tags"
            @tags-changed="onTagsChanged"
            class="tags-input"
          />
        </el-form-item>
        <el-form-item :label="$t('备注')" :label-width="formLabelWidth">
          <el-input
            v-model="commentProxy"
            autocomplete="off"
            size="small"
          ></el-input>
        </el-form-item>
      </el-form>
      <template #footer><div class="dialog-footer">
        <el-button @click="updateProxy = false" size="small"
          >{{ $t('取 消') }}</el-button
        >
        <el-button type="primary" @click="$emit('update-submit')" size="small"
          >{{ $t('确 定') }}</el-button
        >
      </div></template>
    </el-dialog>
    <el-dialog :title="deleteTitle" v-model="deleteProxy">
      <el-form :model="formModel">
        <el-form-item :label="$t('文件名')" :label-width="formLabelWidth">
          <span v-for="file in files" :key="file">
            {{ file }}
          </span>
        </el-form-item>
      </el-form>
      <template #footer><div class="dialog-footer">
        <el-button @click="deleteProxy = false" size="small"
          >{{ $t('取 消') }}</el-button
        >
        <el-button type="primary" @click="$emit('delete-submit')" size="small"
          >{{ $t('确 定') }}</el-button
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
        if (!value) this.$emit("hide-update");
      },
    },
    deleteProxy: {
      get() {
        return this.deleteVisible;
      },
      set(value) {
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
    deleteTitle() {
      if (this.files) {
        return this.$t('批量删除') + ':' + this.files.length + ' ' + this.$t('文件');
      }
      return "";
    },
  },
  methods: {
    onTagsChanged(newTags) {
      this.$emit("update:tags", newTags);
    },
  },
};
</script>
