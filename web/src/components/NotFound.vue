<template>
  <div>
    <div class="not-found-card">
      <h3>{{ $t('notFound.title') }}</h3>
      <p>{{ $t('notFound.desc') }}</p>
      <router-link to="/" class="not-found-link">{{ $t('notFound.home') }}</router-link>
    </div>
  </div>
</template>

<script>
</script>

<style scoped>
.not-found-card {
  max-width: 520px;
  margin: 72px auto;
  padding: 32px 28px;
  text-align: center;
  background: var(--sf-surface);
  border: 1px solid var(--sf-border);
  border-radius: var(--sf-radius-lg);
  box-shadow: var(--sf-shadow-sm);
}
.not-found-card h3 { margin: 0 0 10px; color: var(--sf-text); }
.not-found-card p { margin: 0 0 18px; color: var(--sf-text-secondary); }
.not-found-link { color: var(--sf-brand); text-decoration: none; font-weight: 600; }
.not-found-link:hover { color: var(--sf-brand-hover); text-decoration: underline; }
</style>
