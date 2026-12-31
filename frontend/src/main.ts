import { createApp } from 'vue'
import App from './App.vue'
import './design-tokens.css'
import './styles/tailwind.css'
import './styles.css'
import './themes.css'
import './styles/v2-workbench.css'
import './styles/v2-polish.css'
import './styles/button-feedback.css'
import './styles/atelier.css'
import { initializeTheme } from './services/theme'

initializeTheme()
createApp(App).mount('#app')
