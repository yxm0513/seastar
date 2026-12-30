<template>
  <div class="md-container">
    <div class="page-head">
      <div>
        <h3 class="page-title">{{ $t('docs.title') }}</h3>
        <div class="muted">{{ $t('docs.subtitle') }}</div>
      </div>
      <el-button
        v-if="isAdmin"
        type="primary"
        size="small"
        @click="newDocument"
      >{{ $t('docs.newDocument') }}</el-button>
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
            <span v-if="item.created_user">{{ $t('docs.createdBy', [item.created_user]) }}</span>
            <span v-if="item.created_date"> · {{ item.created_date }}</span>
          </span>
        </div>
        <p class="doc-snippet">{{ keep300chars(item.content) }}</p>
      </el-card>
      <div v-if="!loading && !markdowns.length && !loadError" class="empty-state">
        {{ $t('docs.noDocuments') }}
        <span v-if="isAdmin">{{ $t('docs.createHint') }}</span>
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
          this.loadError = errorMessage(error, this.$t('docs.loadError'));
        })
        .then(() => {
          this.loading = false;
        });
    },
    newDocument() {
      this.$prompt(this.$t("docs.namePlaceholder"), this.$t("docs.newTitle"), {
        confirmButtonText: this.$t("docs.create"),
        cancelButtonText: this.$t("common.cancel"),
        inputLabel: this.$t("docs.nameLabel"),
        inputPlaceholder: this.$t("docs.namePlaceholder"),
        inputValidator: (value) => {
          const s = String(value || "").trim();
          if (s.length < 2) return this.$t("docs.nameRequired");
          if (/[\\/]/.test(s)) return this.$t("docs.nameNoSlash");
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
  color: var(--sf-text-secondary);
  font-size: 12px;
}
.mb {
  margin-bottom: 10px;
}
.doc-card {
  margin-bottom: 10px;
  border-radius: 10px;
}
.doc-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
}
.doc-link {
  font-weight: 500;
  color: #ffffff;
  text-decoration: none;
}
.doc-link:hover {
  color: var(--sf-lime);
}
.doc-link:hover {
  text-decoration: underline;
}
.doc-meta {
  font-size: 12px;
}
.doc-snippet {
  color: var(--sf-mist);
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
  color: var(--sf-text-secondary);
  padding: 24px;
}
</style>
