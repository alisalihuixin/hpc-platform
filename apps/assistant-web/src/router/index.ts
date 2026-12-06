import { createRouter, createWebHistory } from 'vue-router'
import ChatView from '@/views/ChatView.vue'
import SourceView from '@/views/SourceView.vue'
import AdminDocsView from '@/views/admin/AdminDocsView.vue'
import AdminTicketsView from '@/views/admin/AdminTicketsView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'chat', component: ChatView },
    { path: '/sources/:id', name: 'source', component: SourceView },
    { path: '/admin/docs', name: 'admin-docs', component: AdminDocsView },
    { path: '/admin/tickets', name: 'admin-tickets', component: AdminTicketsView },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

export default router
