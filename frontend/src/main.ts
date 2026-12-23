import { createApp } from 'vue'
import App from './App.vue'
import './design-tokens.css'
import './styles.css'
import './themes.css'
import './styles/v2-workbench.css'
import './styles/v2-polish.css'
import { initializeTheme } from './services/theme'

initializeTheme()
createApp(App).mount('#app')
