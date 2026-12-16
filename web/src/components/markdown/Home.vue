<template>
  <div class="md-container">
    <div class="page-head">
      <div>
        <h3 class="page-title">Documents</h3>
        <div class="muted">Team notes stored by the app. Editing and creating require an administrator.</div>
      </div>
      <el-button
        v-if="isAdmin"
        type="primary"
        size="mini"
        icon="el-icon-document-add"
        @click="newDocument"
      >New document</el-button>
    </div>
    <el-alert
      v-if="loadError"
      type="error"
      :title="loadError"
      :closable="false"
      show-icon
      class="mb"
    />
    <div v-loading="loading">
      <el-card v-for="item in pageOfItems" :key="item.name" class="doc-card" shadow="never">
        <div class="doc-head">
          <router-link :to="'/docs/' + encodeURIComponent(item.name)" class="doc-link">{{ item.name }}</router-link>
          <span class="muted doc-meta">
            <span v-if="item.created_user">Created by {{ item.created_user }}</span>
            <span v-if="item.created_date"> · {{ item.created_date }}</span>
          </span>
        </div>
        <p class="doc-snippet">{{ keep300chars(item.content) }}</p>
      </el-card>
      <div v-if="!loading && !markdowns.length && !loadError" class="empty-state">
        No documents yet.
        <span v-if="isAdmin">Click "New document" to create one.</span>
      </div>
    </div>
    <div v-if="markdowns.length > pageSize" class="pagination-wrap">
      <el-pagination
        background
        layout="prev, pager, next"
        @current-change="handleCurrentChange"
        :page-size="pageSize"
        :current-page="page"
        :total="markdowns.length"
      ></el-pagination>
    </div>
  </div>
</template>

<script>
import { errorMessage } from "../../utils/api";

export default {
  name: "MarkdownHome",
  data() {
    return {
      markdowns: [],
      loading: true,
      loadError: "",
      pageSize: 20,
      page: 1,
    };
  },
  computed: {
    isAdmin() {
      return this.$store.getters.isAdmin;
    },
    pageOfItems() {
      const start = (this.page - 1) * this.pageSize;
      return this.markdowns.slice(start, start + this.pageSize);
    },
  },
  created() {
    this.getMarkdowns();
  },
  methods: {
    keep300chars(content) {
      const s = String(content || "");
      return s.length > 300 ? s.slice(0, 300) + " ..." : s;
    },
    handleCurrentChange(val) {
      this.page = val;
    },
    getMarkdowns() {
      this.loading = true;
      this.loadError = "";
      this.$axios
        .get("mds")
        .then((res) => {
          const body = res.data || {};
          const d = body.data !== undefined ? body.data : body;
          this.markdowns = Array.isArray(d) ? d : [];
        })
        .catch((error) => {
          this.loadError = errorMessage(error, "Could not load documents.");
        })
        .then(() => {
          this.loading = false;
        });
    },
    newDocument() {
      this.$prompt("Document name", "New document", {
        confirmButtonText: "Create",
        cancelButtonText: "Cancel",
        inputPlaceholder: "e.g. runbook",
        inputValidator: (value) => {
          const s = String(value || "").trim();
          if (s.length < 2) return "Name must be at least 2 characters.";
          if (/[\\/]/.test(s)) return "Name must not contain slashes.";
          return true;
        },
      })
        .then(({ value }) => {
          this.$router.push("/docs/" + encodeURIComponent(String(value).trim())).catch(() => {});
        })
        .catch(() => {});
    },
  },
};
</script>

<style scoped>
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 12px;
}
.page-title {
  margin: 0 0 4px 0;
}
.muted {
  color: #909399;
  font-size: 12px;
}
.mb {
  margin-bottom: 10px;
}
.doc-card {
  margin-bottom: 10px;
  border-radius: 8px;
}
.doc-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
}
.doc-link {
  font-weight: 600;
  color: #409eff;
  text-decoration: none;
}
.doc-link:hover {
  text-decoration: underline;
}
.doc-meta {
  font-size: 12px;
}
.doc-snippet {
  color: #606266;
  margin: 8px 0 0;
  white-space: pre-wrap;
}
.pagination-wrap {
  display: flex;
  justify-content: center;
  margin: 20px 0 30px;
}
.empty-state {
  text-align: center;
  color: #909399;
  padding: 24px;
}
</style>
