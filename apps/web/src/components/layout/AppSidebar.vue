<script setup lang="ts">
import type { Component } from 'vue'
import { Expand, Fold } from '@element-plus/icons-vue'
import { useI18n } from '@/i18n'

const { t } = useI18n()

export interface SidebarNavItem {
  path: string
  label: string
  icon: Component
}

export interface SidebarNavGroup {
  title: string
  items: SidebarNavItem[]
}

defineProps<{
  groups: SidebarNavGroup[]
  collapsed: boolean
  mobileOpen: boolean
  isMobile: boolean
}>()

const emit = defineEmits<{
  (e: 'toggle-collapse'): void
  (e: 'close-mobile'): void
}>()
</script>

<template>
  <div v-if="isMobile && mobileOpen" class="mobile-backdrop" @click="emit('close-mobile')" />

  <aside
    class="sidebar"
    :class="{ collapsed: !isMobile && collapsed, open: isMobile && mobileOpen, mobile: isMobile }"
    :aria-label="t('ux.primaryNavigation')"
  >
    <div class="brand" :class="{ collapsed: !isMobile && collapsed }">
      <img src="/logo.png" alt="TeacherCopilot" class="brand-logo" />
      <div v-if="!collapsed || isMobile" class="brand-meta">
        <span class="brand-name">{{ t('brand.name') }}</span>
        <span class="brand-sub">{{ t('brand.subtitle') }}</span>
      </div>
    </div>

    <nav class="nav-scroll">
      <div v-for="group in groups" :key="group.title" class="nav-group">
        <div v-if="!collapsed || isMobile" class="group-title">{{ group.title }}</div>
        <div v-else class="group-divider" />

        <div class="nav-list">
          <el-tooltip
            v-for="item in group.items"
            :key="item.path"
            :content="item.label"
            placement="right"
            :disabled="!collapsed || isMobile"
          >
            <router-link
              :to="item.path"
              class="nav-item"
              :class="{ 'icon-only': !isMobile && collapsed }"
              @click="emit('close-mobile')"
            >
              <el-icon class="nav-icon"><component :is="item.icon" /></el-icon>
              <span v-if="!collapsed || isMobile" class="nav-label">{{ item.label }}</span>
            </router-link>
          </el-tooltip>
        </div>
      </div>
    </nav>

    <footer v-if="!isMobile" class="sidebar-footer">
      <button
        type="button"
        class="collapse-btn"
        :aria-label="collapsed ? t('nav.expand') : t('nav.collapse')"
        @click="emit('toggle-collapse')"
      >
        <el-icon><Expand v-if="collapsed" /><Fold v-else /></el-icon>
        <span v-if="!collapsed">{{ t('nav.collapse') }}</span>
      </button>
    </footer>
  </aside>
</template>

<style scoped>
.sidebar {
  width: 240px;
  background: var(--tc-surface-bg);
  border-right: 1px solid var(--tc-border-default);
  display: flex;
  flex-direction: column;
  flex-shrink: 0;
  transition: width 0.2s ease, transform 0.2s ease;
  height: 100vh;
  height: 100dvh;
  padding-bottom: env(safe-area-inset-bottom, 0px);
  position: sticky;
  top: 0;
}
.sidebar.collapsed {
  width: 72px;
}
.brand {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: 10px;
  padding: 16px 14px;
  border-bottom: 1px solid var(--tc-border-default);
  min-height: 68px;
}
.brand.collapsed {
  justify-content: center;
}
.brand-logo {
  width: 34px;
  height: 34px;
  border-radius: 8px;
  object-fit: contain;
  flex-shrink: 0;
}
.brand-meta {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
}
.brand-name {
  font-weight: 700;
  font-size: 16px;
  color: var(--tc-text-primary);
  line-height: 1.2;
}
.brand-sub {
  font-size: 11px;
  color: var(--tc-text-muted);
  margin-top: 3px;
  letter-spacing: 0.04em;
}
.nav-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 14px 10px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.group-title {
  padding: 0 10px 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--tc-text-muted);
}
.group-divider {
  height: 1px;
  margin: 4px 10px 8px;
  background: var(--tc-border-default);
}
.nav-list {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 7px 10px;
  border-radius: 6px;
  color: var(--tc-text-primary);
  text-decoration: none;
  font-size: 13px;
  font-weight: 500;
  transition: background-color 0.12s ease, color 0.12s ease;
}
.nav-item.icon-only {
  justify-content: center;
  padding: 9px;
}
.nav-item:hover {
  background: var(--tc-surface-subtle);
  color: var(--tc-text-primary);
}
.nav-item.router-link-active {
  background: var(--tc-brand-primary-container, var(--tc-brand-soft));
  color: var(--tc-brand-on-primary-container, var(--tc-brand-primary));
  font-weight: 600;
}
html.dark .nav-item.router-link-active {
  background: var(--tc-brand-soft);
  color: var(--tc-brand-primary);
}
.nav-icon {
  font-size: 17px;
  flex-shrink: 0;
}
.nav-label {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sidebar-footer {
  padding: 10px;
  border-top: 1px solid var(--tc-border-default);
}
.collapse-btn {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: var(--tc-radius-md);
  border: 1px solid var(--tc-border-default);
  background: var(--tc-surface-subtle);
  color: var(--tc-text-secondary);
  font-size: 13px;
  cursor: pointer;
}
.collapse-btn:hover {
  color: var(--tc-text-primary);
  background: var(--tc-brand-soft);
}
.sidebar.mobile {
  position: fixed;
  inset: 0 auto 0 0;
  z-index: 45;
  width: 248px;
  transform: translateX(-100%);
  box-shadow: var(--tc-shadow-md);
}
.sidebar.mobile.open {
  transform: translateX(0);
}
.mobile-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.45);
  z-index: 40;
}
@media print {
  .sidebar,
  .mobile-backdrop {
    display: none !important;
  }
}
</style>
