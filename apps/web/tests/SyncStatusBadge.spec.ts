import { nextTick } from 'vue'
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import SyncStatusBadge from '@/components/common/SyncStatusBadge.vue'
import { setLocale } from '@/i18n'

describe('SyncStatusBadge', () => {
  it('renders explicit localized text for offline and conflict states', async () => {
    setLocale('zh-CN')
    const offline = mount(SyncStatusBadge, { props: { state: 'offline' } })
    expect(offline.text()).toContain('离线模式')

    const conflict = mount(SyncStatusBadge, { props: { state: 'conflict', count: 3 } })
    expect(conflict.text()).toContain('存在 3 项冲突待处理')

    setLocale('en-US')
    await nextTick()
    expect(offline.text()).toContain('Offline')
    expect(conflict.text()).toContain('3 Conflicts')
    setLocale('zh-CN')
  })

  it('emits action event when clicked', async () => {
    const wrapper = mount(SyncStatusBadge, { props: { state: 'pending', count: 2 } })
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('action')).toHaveLength(1)
  })
})
