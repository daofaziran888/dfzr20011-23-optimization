import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import PatrolView from '@/views/PatrolView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/patrol', name: 'patrol', component: PatrolView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
