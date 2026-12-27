<template>
  <el-dialog
    :title="$t('更新')"
    :close-on-click-modal="false"
    v-model="visibleProxy"
    @close="$emit('close')"
  >
    <el-form :model="form" label-position="left">
      <el-form-item :label="$t('文件名')" :label-width="formLabelWidth">
        <el-input
          v-model="form.file"
          placeholder=""
          autocomplete="off"
          disabled
          size="small"
        ></el-input>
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
          v-model="form.comments"
          autocomplete="off"
          size="small"
        ></el-input>
      </el-form-item>
    </el-form>
    <template #footer><div class="dialog-footer">
      <el-button @click="visibleProxy = false" size="small">{{ $t('取 消') }}</el-button>
      <el-button type="primary" @click="$emit('submit')" size="small"
        >{{ $t('确 定') }}</el-button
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
    formLabelWidth: { type: String, default: "120px" },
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
  },
};
</script>
