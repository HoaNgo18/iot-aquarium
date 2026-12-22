import {initMotion} from './app/motion'
import { createApp } from 'vue'

import App from './App.vue'
import './app/fonts.css'
import './style.css'
import './app/shell.css'
import './app/buttons.css'
import { initTheme } from './app/theme'
import { installSessionGuard } from './app/api'
import { initPwa } from './app/pwa'
import { initTooltip } from './app/tooltip'

initTheme()
initMotion()
installSessionGuard()
initPwa()
initTooltip()
createApp(App).mount('#app')
