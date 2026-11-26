import {initMotion} from './app/motion'
import { createApp } from 'vue'

import App from './App.vue'
import './style.css'
import './app/shell.css'
import { initTheme } from './app/theme'
import { installSessionGuard } from './app/api'
import { initPwa } from './app/pwa'

initTheme()
initMotion()
installSessionGuard()
initPwa()
createApp(App).mount('#app')
