import {defineConfig} from '@playwright/test';
import team from './playwright.team.config';

export default defineConfig({...team,testMatch:'pilot-studio.spec.ts',
  webServer:{...team.webServer,command:team.webServer.command+' --no-proxy-headers',
    env:{...team.webServer?.env,WPA_BUSINESS_PILOT:'1'}},
});
