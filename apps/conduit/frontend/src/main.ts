import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import registerGlobalComponents from './plugins/global-components'
import setAuthorizationToken from './plugins/set-authorization-token'
import { isBug, loadQaBug } from './qa-bug'
import { router } from './router'
import { userStorage } from './store/user'

await loadQaBug()
if (isBug('logout-on-refresh'))
  userStorage.remove()

const app = createApp(App)

app.use(createPinia())
app.use(router)

setAuthorizationToken()
registerGlobalComponents(app)

app.mount('#app')
